import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings
from app.learning import Learning
from app.local_mode import local_reply
from app.memory import Memory
from app.style import Style
from app.tts import shift_rate


@pytest.fixture()
def style(tmp_path):
    return Style(Settings(), tmp_path / "style.json")


def test_defaults_and_persistence(style):
    profile = style.profile
    assert profile.tone == "calmo"
    assert profile.verbosity == "media"
    assert profile.emojis == "poucos"
    assert profile.updated == 0

    changed = style.update({"tone": "animado", "emojis": "nenhum"}, source="ui")
    assert set(changed) == {"tone", "emojis"}
    assert style.profile.updated > 0

    reloaded = Style(style.settings, style.path)
    assert reloaded.profile.tone == "animado"
    assert reloaded.profile.emojis == "nenhum"
    assert reloaded.profile.sources["tone"] == "ui"


def test_update_ignores_invalid_values(style):
    changed = style.update({"tone": "inexistente", "humor": 9, "emojis": "talvez"})
    assert changed == ["humor"]
    assert style.profile.tone == "calmo"
    assert style.profile.emojis == "poucos"
    assert style.profile.humor == 2


def test_chat_commands(style):
    reply, changed = style.handle("fale mais devagar")
    assert "devagar" in reply.lower()
    assert style.profile.pace == "devagar"
    assert "pace" in changed

    style.handle("seja mais breve")
    assert style.profile.verbosity == "curta"

    style.handle("pode se alongar mais")
    assert style.profile.verbosity == "longa"

    style.handle("sem emojis")
    assert style.profile.emojis == "nenhum"

    style.handle("me chama de Mi")
    assert style.profile.nickname == "Mi"

    style.handle("mais formal")
    assert style.profile.formality == "formal"

    style.handle("mais engraçada")
    assert style.profile.tone == "brincalhao"
    assert style.profile.humor == 2

    style.handle("sem brincadeiras, por favor")
    assert style.profile.tone == "direto"
    assert style.profile.humor == 0

    style.handle("não fale sobre futebol")
    assert "futebol" in style.profile.avoid

    reply, changed = style.handle("volte ao seu jeito normal")
    assert changed == ["reset"]
    assert style.profile.tone == "calmo"
    assert style.profile.avoid == []


def test_handle_returns_none_for_normal_chat(style):
    assert style.handle("qual é a capital da França?") is None
    assert style.handle("me conta uma história") is None


def test_absorb_learnings(style, tmp_path):
    learning = Learning(tmp_path / "learning.db")
    learning.add("Prefere ser chamado de Mel", kind="name")
    learning.add("Prefere que eu fale mais devagar", kind="style")
    learning.add("Prefere respostas curtas", kind="style")
    learning.add("Não gosta de emojis", kind="dislike")

    changed = style.import_learnings(learning)
    assert style.profile.nickname == "Mel"
    assert style.profile.pace == "devagar"
    assert style.profile.verbosity == "curta"
    assert style.profile.emojis == "nenhum"
    assert set(changed) >= {"nickname", "pace", "verbosity", "emojis"}
    assert style.profile.sources["nickname"] == "aprendizado"


def test_prompt_block_has_precedence_and_budget(style):
    style.update({"verbosity": "curta", "nickname": "Mi", "avoid": ["política"]})
    block = style.prompt_block()
    assert "# Estilo atual" in block
    assert "prevalece sobre a persona" in block
    assert "1 a 2 frases" in block
    assert "Mi" in block
    assert "política" in block
    assert "Evite repetir aberturas" in block
    assert len(block.splitlines()) <= 12


def test_limits_and_rates(style):
    style.update({"verbosity": "curta", "pace": "devagar"})
    assert style.max_tokens(400) == 140
    assert style.rate_delta() == -15
    style.update({"verbosity": "longa", "pace": "rapido"})
    assert style.max_tokens(400) == 400
    assert style.max_tokens(300) == 300
    assert style.rate_delta() == 12


def test_preview_reflects_draft(style):
    base = style.preview({})
    assert "greeting" in base["samples"]
    preview = style.preview(
        {"tone": "animado", "emojis": "nenhum", "nickname": "Mi", "verbosity": "curta"}
    )
    greeting = preview["samples"]["greeting"]
    assert "Mi" in greeting
    assert "🙂" not in greeting
    assert "!" in greeting
    assert "1 a 2 frases" not in preview["summary"]


def test_shift_rate():
    assert shift_rate("+8%", -15) == "-7%"
    assert shift_rate("+8%", 12) == "+20%"
    assert shift_rate("-10%", -15) == "-25%"
    assert shift_rate("+8%", 0) == "+8%"
    assert shift_rate("estranho", -15) == "estranho"


def test_local_reply_obeys_profile(tmp_path):
    settings = Settings()
    memory = Memory(tmp_path / "memory.db")
    learning = Learning(tmp_path / "learning.db")
    short = Style(settings, tmp_path / "short.json")
    short.update({"verbosity": "curta", "emojis": "nenhum", "nickname": "Mi"})

    reply = local_reply(settings, memory, learning, "me conta uma piada", short)
    assert "modo local" in reply.lower()
    assert "🙂" not in reply

    thanks = local_reply(settings, memory, learning, "obrigado", short)
    assert "Mi" in thanks

    long_style = Style(settings, tmp_path / "long.json")
    long_style.update({"verbosity": "longa"})
    long_reply = local_reply(settings, memory, learning, "me conta uma piada", long_style)
    assert len(long_reply) > len(reply)


def test_style_api(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "style", Style(main.settings, tmp_path / "api-style.json"))
    with TestClient(main.app) as client:
        initial = client.get("/api/style")
        assert initial.status_code == 200
        payload = initial.json()
        assert payload["profile"]["tone"] == "calmo"
        assert payload["enums"]["tone"]

        updated = client.put("/api/style", json={"tone": "brincalhao", "humor": 2})
        assert updated.status_code == 200
        assert updated.json()["profile"]["tone"] == "brincalhao"

        preview = client.post("/api/style/preview", json={"emojis": "nenhum"})
        assert preview.status_code == 200
        assert "🙂" not in preview.json()["samples"]["greeting"]

        reset = client.post("/api/style/reset")
        assert reset.status_code == 200
        assert reset.json()["profile"]["tone"] == "calmo"
