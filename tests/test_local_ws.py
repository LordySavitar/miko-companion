from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import main
from app.config import Settings
from app.learning import Learning
from app.llm import LLMError
from app.memory import Memory
from app.usage import Usage


def _no_tts():
    return SimpleNamespace(
        backend="none",
        cfg=SimpleNamespace(max_sentences=12, voice="none"),
        describe=lambda: {
            "enabled": False,
            "backend": "none",
            "voice": "none",
            "profiles": [],
            "profile": None,
        },
    )


class ExplodingLLM:
    provider = "openrouter"
    cfg = SimpleNamespace(model="fake-model", api_key="x", api_key_env="FAKE_KEY")

    def __init__(self):
        self.called = 0

    def describe(self):
        return {"provider": self.provider, "model": self.cfg.model}

    def with_config(self, **changes):
        return self

    async def stream(self, messages, usage=None, model=None):
        self.called += 1
        raise LLMError("sem internet")
        yield ""  # pragma: no cover

    async def complete(self, messages, usage=None, model=None):
        return "[]"


class ShouldNotRunLLM(ExplodingLLM):
    async def stream(self, messages, usage=None, model=None):
        self.called += 1
        raise AssertionError("a LLM não deveria ser chamada no modo local")
        yield ""  # pragma: no cover


def _prepare(tmp_path, monkeypatch, fake, *, force_local=False, fallback=True):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "nota.txt").write_text("conteúdo de teste", encoding="utf-8")
    monkeypatch.setattr(main, "llm", fake)
    monkeypatch.setattr(main, "memory", Memory(tmp_path / "memory.db"))
    monkeypatch.setattr(main, "learning", Learning(tmp_path / "learning.db"))
    monkeypatch.setattr(main, "usage_log", Usage(tmp_path / "usage.db"))
    monkeypatch.setattr(main, "tts", _no_tts())
    monkeypatch.setattr(main.settings, "offline", Settings().offline)
    monkeypatch.setattr(main.settings.offline, "force_local", force_local)
    monkeypatch.setattr(main.settings.offline, "fallback", fallback)
    monkeypatch.setattr(main.settings.offline, "chain", ["cloud", "ollama", "local"])
    monkeypatch.setattr(main.settings.files, "roots", [str(workspace)])

    async def no_ollama(force=False):
        return {"url": "http://127.0.0.1:11434", "running": False, "models": [], "error": "off"}

    monkeypatch.setattr(main.brain, "ollama_health", no_ollama)
    main.brain.reset_cooldowns()
    main.brain.last_used = None
    return workspace


def _until(ws, done_types):
    events = []
    while True:
        event = ws.receive_json()
        events.append(event)
        if event["type"] in done_types:
            return events


def _until_type(ws, wanted, limit=60):
    events = []
    for _ in range(limit):
        event = ws.receive_json()
        events.append(event)
        if event["type"] == wanted:
            return events
    return events


def test_ws_force_local_skips_vision_without_llm(tmp_path, monkeypatch):
    fake = ShouldNotRunLLM()
    _prepare(tmp_path, monkeypatch, fake, force_local=True)

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=local-visao") as ws:
            ws.send_json(
                {"type": "look", "image": "data:image/jpeg;base64,AAAA", "proactive": True}
            )
            first = ws.receive_json()
            second = ws.receive_json()

    assert first["type"] == "vision_skip"
    assert second["type"] == "usage"
    assert fake.called == 0


def test_ws_force_local_lists_files_without_llm(tmp_path, monkeypatch):
    fake = ShouldNotRunLLM()
    _prepare(tmp_path, monkeypatch, fake, force_local=True)

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=local") as ws:
            ws.send_json({"type": "user_text", "text": "liste os arquivos"})
            events = _until(ws, ("done", "error"))
            extra = _until_type(ws, "usage")

    text = "".join(event.get("text", "") for event in events if event["type"] == "token")
    assert "nota.txt" in text
    assert fake.called == 0
    assert any(event["type"] == "engine" for event in extra)


def test_ws_falls_back_locally_when_llm_fails(tmp_path, monkeypatch):
    fake = ExplodingLLM()
    _prepare(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(main.settings.learning, "auto_learn", False)

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=queda") as ws:
            ws.send_json({"type": "user_text", "text": "oi miko"})
            events = _until(ws, ("done", "error"))
            extra = _until_type(ws, "notice")

    kinds = [event["type"] for event in events]
    text = "".join(event.get("text", "") for event in events if event["type"] == "token")
    assert "error" not in kinds
    assert "Oi" in text or "modo local" in text
    assert fake.called == 1
    assert any(event["type"] == "usage" for event in extra)
    assert any(event["type"] == "engine" for event in extra)
    assert extra[-1]["type"] == "notice"


def test_ws_learns_preference_and_sends_event(tmp_path, monkeypatch):
    class SilentLLM(ExplodingLLM):
        async def stream(self, messages, usage=None, model=None):
            self.called += 1
            yield "Que bom!"
            if usage is not None:
                usage.update({"prompt": 1, "completion": 1, "cost": None, "estimated": True})

    fake = SilentLLM()
    _prepare(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(main.settings.learning, "auto_learn", True)

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=aprende") as ws:
            ws.send_json({"type": "user_text", "text": "eu gosto muito de café"})
            events = _until(ws, ("done", "error"))
            ws.receive_json()

    learned = [event for event in events if event["type"] == "learned"]
    assert learned
    assert any("café" in item["content"] for item in learned[0]["items"])
    assert main.learning.stats()["total"] == 1
