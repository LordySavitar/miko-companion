import asyncio

from fastapi.testclient import TestClient

from app import main
from app.config import Settings
from app.memory import Memory, Turn


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)


def _fill_turns(memory: Memory, start: int, end: int, session: str = "s") -> None:
    for index in range(start, end + 1):
        role = "user" if index % 2 else "assistant"
        memory.add_turn(session, role, f"fala {index}")


def test_summary_candidates_crud_and_wipe(tmp_path):
    memory = Memory(tmp_path / "memory.db")
    _fill_turns(memory, 1, 10)
    candidates = memory.summary_candidates("s", keep_turns=6, after_id=0)
    assert [turn.id for turn in candidates] == [1, 2, 3, 4]

    saved = memory.save_summary(
        "s", "Assuntos: café", last_turn_id=4, turns_covered=4
    )
    assert saved["last_turn_id"] == 4
    assert saved["turns_covered"] == 4
    assert memory.get_summary("s")["content"] == "Assuntos: café"
    assert memory.get_summary("outra") is None

    _fill_turns(memory, 11, 14)
    later = memory.summary_candidates("s", keep_turns=6, after_id=4)
    assert [turn.id for turn in later] == [5, 6, 7, 8]

    assert memory.clear_summary("s") is True
    assert memory.clear_summary("s") is False
    memory.save_summary("s", "Resumo", last_turn_id=8, turns_covered=8)
    memory.wipe()
    assert memory.get_summary("s") is None


def test_local_summary_fallback_and_cleanup():
    turns = [
        Turn(1, "user", "preciso lembrar da reunião de sexta"),
        Turn(2, "assistant", "combinado, te lembro"),
    ]
    text = main._local_summary_text("Resumo anterior: café", turns, 400)
    assert "Resumo anterior: café" in text
    assert "Ele: preciso lembrar da reunião de sexta" in text
    assert "Você: combinado, te lembro" in text

    clipped = main._local_summary_text("x" * 500, turns, 120)
    assert len(clipped) <= 120
    assert main._clean_summary_response("```texto\nAssuntos: x\n```") == "Assuntos: x"


def test_summary_context_window_covers_gap(monkeypatch, tmp_path):
    memory = Memory(tmp_path / "memory.db")
    settings = Settings()
    settings.memory.rolling_summary = True
    settings.memory.summary_keep_turns = 6
    settings.memory.summary_trigger_turns = 4
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setattr(main, "settings", settings)

    _fill_turns(memory, 1, 8)
    summary, recent_limit = main._summary_context("s", base_recent_limit=6)
    assert summary is None
    assert recent_limit == 8  # ainda sem resumo: inclui o que existe

    memory.save_summary("s", "Assuntos: início", last_turn_id=2, turns_covered=2)
    summary, recent_limit = main._summary_context("s", base_recent_limit=6)
    assert summary is not None and summary["last_turn_id"] == 2
    assert recent_limit == 6
    _fill_turns(memory, 9, 10)
    summary, recent_limit = main._summary_context("s", base_recent_limit=6)
    assert recent_limit == 8  # cobre as 8 falas depois do resumo

    settings.memory.rolling_summary = False
    assert main._summary_context("s", base_recent_limit=6) == (None, 6)


def test_maybe_summarize_uses_llm_and_falls_back(monkeypatch, tmp_path):
    memory = Memory(tmp_path / "memory.db")
    settings = Settings()
    settings.memory.rolling_summary = True
    settings.memory.summary_keep_turns = 6
    settings.memory.summary_trigger_turns = 4
    settings.memory.summary_max_chars = 400
    settings.offline.force_local = False
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setattr(main, "settings", settings)

    prompts: list[str] = []
    replies = ["Assuntos: café\nPendências: reunião"]

    async def fake_complete(prompt, usage=None):
        prompts.append(prompt[-1]["content"])
        return replies.pop(0)

    monkeypatch.setattr(main.llm, "complete", fake_complete)
    conn = main.Connection(_FakeWS(), "s")
    _fill_turns(memory, 1, 10)

    asyncio.run(conn._maybe_summarize())
    saved = memory.get_summary("s")
    assert saved is not None
    assert "Assuntos: café" in saved["content"]
    assert saved["last_turn_id"] == 4
    assert saved["turns_covered"] == 4
    assert "Resumo anterior:" in prompts[0]
    assert "(vazio)" in prompts[0]
    assert "fala 1" in prompts[0]

    _fill_turns(memory, 11, 14)
    replies.append("Assuntos: café, reunião")
    asyncio.run(conn._maybe_summarize())
    saved = memory.get_summary("s")
    assert saved["last_turn_id"] == 8
    assert saved["turns_covered"] == 8
    assert "Assuntos: café" in prompts[1]

    # fallback local quando a LLM falha
    async def boom(prompt, usage=None):
        raise RuntimeError("sem internet")

    monkeypatch.setattr(main.llm, "complete", boom)
    _fill_turns(memory, 15, 18)
    asyncio.run(conn._maybe_summarize())
    saved = memory.get_summary("s")
    assert saved["last_turn_id"] == 12
    assert "Conversa recente" in saved["content"]
    assert "Ele: fala 9" in saved["content"] or "Você: fala 10" in saved["content"]

    # modo local forçado não chama LLM
    calls = {"n": 0}

    async def counting(prompt, usage=None):
        calls["n"] += 1
        return "não deveria chamar"

    monkeypatch.setattr(main.llm, "complete", counting)
    settings.offline.force_local = True
    _fill_turns(memory, 19, 22)
    asyncio.run(conn._maybe_summarize())
    assert calls["n"] == 0
    assert "Conversa recente" in memory.get_summary("s")["content"]


def test_summary_api_toggle_and_wipe(monkeypatch, tmp_path):
    memory = Memory(tmp_path / "memory.db")
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setattr(main.settings.memory, "rolling_summary", True)
    saved = {}

    def fake_save(*, rolling_summary=None):
        saved["enabled"] = rolling_summary
        main.settings.memory.rolling_summary = bool(rolling_summary)

    monkeypatch.setattr(main.settings, "save_memory", fake_save)
    memory.add_turn("meu", "user", "oi")
    memory.save_summary("meu", "Assuntos: oi", last_turn_id=1, turns_covered=1)

    with TestClient(main.app) as client:
        got = client.get("/api/memory/summary?session=meu")
        assert got.status_code == 200
        body = got.json()
        assert body["enabled"] is True
        assert body["summary"]["content"] == "Assuntos: oi"

        toggled = client.post("/api/memory/rolling", json={"enabled": False})
        assert toggled.status_code == 200
        assert toggled.json()["enabled"] is False
        assert saved["enabled"] is False

        cleared = client.delete("/api/memory/summary?session=meu")
        assert cleared.status_code == 200
        assert cleared.json()["removed"] is True
        assert client.get("/api/memory/summary?session=meu").json()["summary"] is None

        memory.save_summary("meu", "Assuntos: oi", last_turn_id=1, turns_covered=1)
        wiped = client.post("/api/memory/wipe")
        assert wiped.status_code == 200
        assert client.get("/api/memory/summary?session=meu").json()["summary"] is None
