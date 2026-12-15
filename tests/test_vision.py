import base64
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import main
from app.memory import Memory
from app.usage import Usage

IMAGE = "data:image/jpeg;base64," + base64.b64encode(b"fake-jpeg-bytes").decode("ascii")


class VisionLLM:
    provider = "fake"
    cfg = SimpleNamespace(
        model="fake-chat",
        api_key="x",
        api_key_env="FAKE_KEY",
        max_tokens=400,
        temperature=0.8,
        num_ctx=8192,
    )
    vision_model = "fake-vision"

    def __init__(self, answer):
        self.answer = answer
        self.seen = []

    def describe(self):
        return {
            "provider": self.provider,
            "model": self.cfg.model,
            "vision_model": self.vision_model,
            "vision": True,
        }

    async def stream(self, messages, usage=None, model=None):
        self.seen.append((messages, model))
        for piece in [self.answer]:
            yield piece
        if usage is not None:
            usage.update(
                {"prompt": 900, "completion": 5, "cost": None, "estimated": False}
            )

    async def complete(self, messages, usage=None, model=None):
        return "[]"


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


def _prepare(monkeypatch, tmp_path, fake):
    monkeypatch.setattr(main, "llm", fake)
    monkeypatch.setattr(main, "memory", Memory(tmp_path / "memory.db"))
    monkeypatch.setattr(main, "usage_log", Usage(tmp_path / "usage.db"))
    monkeypatch.setattr(main, "tts", _no_tts())


def _receive_until(ws, done_types):
    events = []
    while True:
        event = ws.receive_json()
        events.append(event)
        if event["type"] in done_types:
            return events


def test_clean_image_accepts_and_normalizes():
    assert main._clean_image(IMAGE) == IMAGE
    assert main._clean_image("data:image/jpg;base64,AAAA") == "data:image/jpeg;base64,AAAA"
    assert main._clean_image("data:image/png;base64,AAAA") == "data:image/png;base64,AAAA"
    assert main._clean_image("data:image/webp;base64,AAAA") == "data:image/webp;base64,AAAA"


def test_clean_image_rejects_bad_payloads(monkeypatch):
    assert main._clean_image(None) is None
    assert main._clean_image("https://exemplo.com/foto.jpg") is None
    assert main._clean_image("data:image/svg+xml;base64,AAAA") is None
    assert main._clean_image("data:image/jpeg;base64,not base64!!") is None
    monkeypatch.setattr(main, "MAX_IMAGE_CHARS", 32)
    assert main._clean_image("data:image/jpeg;base64," + "A" * 40) is None


def test_with_image_attaches_to_last_user_turn():
    messages = [
        {"role": "system", "content": "persona"},
        {"role": "user", "content": "olha meu cabelo"},
        {"role": "assistant", "content": "ficou bom!"},
        {"role": "user", "content": "e agora?"},
    ]
    out = main._with_image(messages, IMAGE, proactive=False)
    last = out[-1]
    assert last["role"] == "user"
    assert isinstance(last["content"], list)
    assert last["content"][0]["text"].startswith("e agora?")
    assert last["content"][1]["image_url"]["url"] == IMAGE
    assert out[0] == {"role": "system", "content": "persona"}
    assert isinstance(out[1]["content"], str)


def test_with_image_proactive_creates_user_turn():
    out = main._with_image([{"role": "system", "content": "persona"}], IMAGE, proactive=True)
    last = out[-1]
    assert last["role"] == "user"
    assert last["content"][0]["text"] == main.PROACTIVE_PROMPT
    assert last["content"][1]["image_url"]["url"] == IMAGE


def test_is_silent():
    assert main._is_silent("[silêncio]")
    assert main._is_silent(" silencio. ")
    assert main._is_silent("")
    assert not main._is_silent("Que corte lindo!")


def test_ws_look_uses_vision_model_and_counts_tokens(tmp_path, monkeypatch):
    fake = VisionLLM("Que corte bonito!")
    _prepare(monkeypatch, tmp_path, fake)

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=visao") as ws:
            ws.send_json({"type": "look", "image": IMAGE})
            events = _receive_until(ws, ("done", "error"))
            usage = ws.receive_json()

    kinds = [event["type"] for event in events]
    assert kinds[0] == "start"
    assert "Que corte bonito!" in "".join(
        e.get("text", "") for e in events if e["type"] == "token"
    )

    messages, model = fake.seen[0]
    assert model == "fake-vision"
    last = messages[-1]
    assert isinstance(last["content"], list)
    assert last["content"][1]["type"] == "image_url"
    assert usage["type"] == "usage"
    assert usage["data"]["today"]["prompt"] == 900
    assert usage["data"]["today"]["total"] == 905


def test_ws_look_proactive_can_stay_silent(tmp_path, monkeypatch):
    fake = VisionLLM("[silêncio]")
    _prepare(monkeypatch, tmp_path, fake)

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=tempo-real") as ws:
            ws.send_json({"type": "look", "image": IMAGE, "proactive": True})
            events = [ws.receive_json(), ws.receive_json(), ws.receive_json()]

    kinds = [event["type"] for event in events]
    skip = next(event for event in events if event["type"] == "vision_skip")
    usage = next(event for event in events if event["type"] == "usage")
    assert kinds[0] == "vision_engine"
    assert kinds[1] == "vision_skip"
    assert skip["type"] == "vision_skip"
    assert usage["data"]["today"]["requests"] == 1
    messages, model = fake.seen[0]
    assert model == "fake-vision"
    assert messages[-1]["content"][0]["text"] == main.PROACTIVE_PROMPT
    # nada de "start"/fala quando ela decide ficar em silêncio
    assert all(event["type"] != "start" for event in events)


def test_ws_look_with_text_keeps_the_question(tmp_path, monkeypatch):
    fake = VisionLLM("Ficou ótimo!")
    _prepare(monkeypatch, tmp_path, fake)

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=cabelo") as ws:
            ws.send_json(
                {"type": "look", "image": IMAGE, "text": "como ficou meu cabelo?"}
            )
            _receive_until(ws, ("done", "error"))

    messages, _ = fake.seen[0]
    last = messages[-1]
    assert isinstance(last["content"], list)
    assert last["content"][0]["text"].startswith("como ficou meu cabelo?")
    assert last["content"][1]["image_url"]["url"] == IMAGE


def test_ws_rejects_vision_when_disabled(tmp_path, monkeypatch):
    fake = VisionLLM("não deveria rodar")
    _prepare(monkeypatch, tmp_path, fake)
    monkeypatch.setattr(main.settings.vision, "enabled", False)

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=sem-visao") as ws:
            ws.send_json({"type": "look", "image": IMAGE})
            event = ws.receive_json()

    assert event["type"] == "error"
    assert "desativada" in event["message"]
    assert fake.seen == []


def test_ws_rejects_invalid_image(tmp_path, monkeypatch):
    fake = VisionLLM("não deveria rodar")
    _prepare(monkeypatch, tmp_path, fake)

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=invalida") as ws:
            ws.send_json({"type": "look", "image": "http://exemplo.com/foto.jpg"})
            event = ws.receive_json()

    assert event["type"] == "error"
    assert fake.seen == []


def test_config_exposes_vision(tmp_path, monkeypatch):
    fake = VisionLLM("oi")
    _prepare(monkeypatch, tmp_path, fake)

    with TestClient(main.app) as client:
        data = client.get("/api/config").json()

    assert data["vision"]["enabled"] == main.settings.vision.enabled
    assert data["vision"]["model"] == "fake-vision"
    assert data["vision"]["local_model"] == main.settings.vision.local_model
    assert data["vision"]["interval"] == main.settings.vision.interval
    assert data["vision"]["min_gap"] == main.settings.vision.min_gap
