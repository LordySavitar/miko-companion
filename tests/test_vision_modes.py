import asyncio
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import main, ocr
from app.config import Settings
from app.learning import Learning
from app.memory import Memory
from app.usage import Usage
from app.vision import Caption, Vision, VisionResult

IMAGE = "data:image/jpeg;base64,AAAA"


class ModeLLM:
    provider = "openrouter"
    cfg = SimpleNamespace(model="fake-chat", api_key="x", api_key_env="FAKE_KEY")

    def __init__(self):
        self.seen = []
        self.called = 0

    def describe(self):
        return {"provider": self.provider, "model": self.cfg.model}

    def with_config(self, **changes):
        return self

    async def stream(self, messages, usage=None, model=None):
        self.called += 1
        self.seen.append((messages, model))
        yield "Ok."
        if usage is not None:
            usage.update(
                {"prompt": 10, "completion": 2, "cost": None, "estimated": True}
            )

    async def complete(self, messages, usage=None, model=None):
        return "[]"


class ModeVision:
    cfg = SimpleNamespace(
        enabled=True,
        provider="cloud",
        local_model="moondream",
        local_interval=30,
        similarity=0.82,
    )

    def __init__(self, result):
        self.result = result
        self.calls = []
        self.similar = False

    def plan(self, **kwargs):
        return "cloud"

    async def analyze(self, image, mode=None):
        self.calls.append((mode, image))
        return self.result

    async def caption(self, image):
        return Caption(text="descrição", engine="local", model="moondream")

    def context_block(self, caption="", text="", objects=None):
        parts = [caption, text, ", ".join(objects or [])]
        return "CONTEXT " + " | ".join(part for part in parts if part)

    def user_note(self, caption="", text="", objects=None):
        return "\n\nNOTE " + " | ".join(
            part for part in [caption, text, ", ".join(objects or [])] if part
        )

    def proactive_message(self, previous, caption="", text="", objects=None):
        return "PROACTIVE " + (caption or text or ", ".join(objects or []))

    def is_similar(self, previous, current):
        return self.similar

    async def status(self):
        return {"provider": "cloud", "installed": True, "running": True}


def _prepare(tmp_path, monkeypatch, vision):
    monkeypatch.setattr(main, "llm", ModeLLM())
    monkeypatch.setattr(main, "vision", vision)
    monkeypatch.setattr(main, "memory", Memory(tmp_path / "memory.db"))
    monkeypatch.setattr(main, "learning", Learning(tmp_path / "learning.db"))
    monkeypatch.setattr(main, "usage_log", Usage(tmp_path / "usage.db"))
    monkeypatch.setattr(
        main,
        "tts",
        SimpleNamespace(
            backend="none",
            cfg=SimpleNamespace(max_sentences=12, voice="none"),
        ),
    )
    monkeypatch.setattr(main.settings.offline, "force_local", False)
    monkeypatch.setattr(main.settings.offline, "fallback", True)

    async def planned():
        return "cloud"

    monkeypatch.setattr(main.brain, "planned", planned)


def _until(ws, types):
    events = []
    while True:
        event = ws.receive_json()
        events.append(event)
        if event["type"] in types:
            return events


def _drain_until(ws, wanted, limit=12):
    events = []
    for _ in range(limit):
        event = ws.receive_json()
        events.append(event)
        if event["type"] == wanted:
            return events
    return events


def test_ws_read_mode_sends_text_without_image(tmp_path, monkeypatch):
    vision = ModeVision(VisionResult(text="Saída de teste", engine="ocr", mode="read"))
    _prepare(tmp_path, monkeypatch, vision)
    llm = main.llm

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=leitura") as ws:
            ws.send_json(
                {"type": "look", "image": IMAGE, "text": "leia isso", "mode": "read"}
            )
            events = _until(ws, ("done", "error"))
            extra = _drain_until(ws, "engine")

    kinds = [event["type"] for event in events]
    assert "error" not in kinds
    text_event = next(event for event in events if event["type"] == "vision_text")
    assert text_event["text"] == "Saída de teste"
    assert not any(event["type"] == "vision_objects" for event in events)
    joined = str(llm.seen[0][0])
    assert "Saída de teste" in joined
    assert "image_url" not in joined
    assert "AAAA" not in joined
    assert any(event["type"] == "vision_engine" for event in extra)


def test_ws_objects_mode_sends_objects_without_image(tmp_path, monkeypatch):
    vision = ModeVision(
        VisionResult(
            caption="Uma mesa com um copo.",
            objects=["copo", "notebook"],
            engine="local",
            mode="objects",
        )
    )
    _prepare(tmp_path, monkeypatch, vision)
    llm = main.llm

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=objetos") as ws:
            ws.send_json(
                {"type": "look", "image": IMAGE, "text": "o que é isso?", "mode": "objects"}
            )
            events = _until(ws, ("done", "error"))

    objects = next(event for event in events if event["type"] == "vision_objects")
    assert objects["objects"] == ["copo", "notebook"]
    joined = str(llm.seen[0][0])
    assert "copo, notebook" in joined
    assert "image_url" not in joined


def test_ws_read_mode_without_text_does_not_call_llm(tmp_path, monkeypatch):
    vision = ModeVision(VisionResult(text="", engine="ocr", mode="read"))
    _prepare(tmp_path, monkeypatch, vision)
    llm = main.llm

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=sem-texto") as ws:
            ws.send_json(
                {"type": "look", "image": IMAGE, "text": "leia isso", "mode": "read"}
            )
            events = _until(ws, ("done", "error"))

    answer = "".join(event.get("text", "") for event in events if event["type"] == "token")
    assert "Não encontrei texto" in answer
    assert llm.called == 0


def test_vision_auto_prefers_ocr(monkeypatch):
    vision = Vision(Settings())
    vision.cfg.mode = "auto"

    async def fake_read(image):
        return ocr.OcrResult(text="texto lido")

    async def should_not_run(image):
        raise AssertionError("Moondream não deveria rodar quando há texto")

    monkeypatch.setattr(vision, "read_text", fake_read)
    monkeypatch.setattr(vision, "caption_objects", should_not_run)
    result = asyncio.run(vision.analyze(IMAGE, mode="auto"))
    assert result.text == "texto lido"
    assert result.engine == "ocr"


def test_vision_auto_falls_back_to_objects(monkeypatch):
    vision = Vision(Settings())

    async def fake_read(image):
        return ocr.OcrResult(text="")

    async def fake_objects(image):
        return (
            Caption(text="Uma mesa.", engine="local", model="moondream"),
            ["copo"],
        )

    monkeypatch.setattr(vision, "read_text", fake_read)
    monkeypatch.setattr(vision, "caption_objects", fake_objects)
    result = asyncio.run(vision.analyze(IMAGE, mode="auto"))
    assert result.caption == "Uma mesa."
    assert result.objects == ["copo"]


def test_objects_from_text_parses_json_and_translates():
    vision = Vision(Settings())
    caption, objects = vision._objects_from_text(
        '{"caption":"Uma mesa.","objects":["cup","saucer","spoon","cup"]}'
    )
    assert caption == "Uma mesa."
    assert objects == ["xícara", "pires", "colher"]

    sentence, listed = vision._objects_from_text("urn of coffee, spoon, table")
    assert sentence == ""
    assert listed == ["xícara de café", "colher", "mesa"]


def test_caption_objects_runs_caption_and_objects(monkeypatch):
    vision = Vision(Settings())

    async def fake_status(force=False):
        return {
            "running": True,
            "installed": True,
            "models": ["moondream:latest"],
            "url": "http://127.0.0.1:11434",
            "error": None,
        }

    async def fake_caption(image):
        return Caption(
            text="Uma mesa.",
            engine="local",
            model="moondream",
            usage={"prompt": 10, "completion": 4, "cost": None, "estimated": False},
        )

    async def fake_objects(image):
        return ["copo"], {"prompt": 5, "completion": 2, "cost": None, "estimated": False}

    monkeypatch.setattr(vision, "local_status", fake_status)
    monkeypatch.setattr(vision, "caption", fake_caption)
    monkeypatch.setattr(vision, "_list_objects", fake_objects)

    caption, objects = asyncio.run(vision.caption_objects(IMAGE))
    assert caption.text == "Uma mesa."
    assert objects == ["copo"]
    assert caption.usage["prompt"] == 15
    assert caption.usage["completion"] == 6
