import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config as config_module
from app import main
from app.config import Settings
from app.learning import Learning
from app.memory import Memory
from app.usage import Usage
from app.vision import Caption, Vision, VisionError, VisionResult

IMAGE = "data:image/jpeg;base64,AAAA"


def _settings(provider="local"):
    settings = Settings()
    settings.vision.provider = provider
    settings.vision.local_model = "moondream"
    return settings


def test_plan_priority():
    vision = Vision(_settings("auto"))
    assert vision.plan(cloud_blocked=False, offline=False) == "cloud"
    assert vision.plan(cloud_blocked=True, offline=False) == "local"
    assert vision.plan(cloud_blocked=False, offline=True) == "local"

    forced = Vision(_settings("local"))
    assert forced.plan(cloud_blocked=False, offline=False) == "local"

    cloud = Vision(_settings("cloud"))
    assert cloud.plan(cloud_blocked=True, offline=True) == "cloud"


def test_similarity_and_threshold():
    vision = Vision(_settings("local"))
    a = "A person in a blue shirt smiling at the camera."
    b = "A person in a blue shirt is smiling."
    c = "A dog sleeping on a sofa."
    assert vision.similarity(a, b) > 0.5
    assert vision.similarity(a, c) < 0.2
    assert vision.is_similar(a, b) is True
    assert vision.is_similar(a, c) is False
    assert vision.is_similar(None, a) is False


def test_caption_uses_short_prompt_and_reports_usage(monkeypatch):
    vision = Vision(_settings("local"))
    captured = {}

    async def fake_status(force=False):
        return {
            "running": True,
            "installed": True,
            "models": ["moondream:latest"],
            "url": "http://127.0.0.1:11434",
            "error": None,
        }

    async def fake_post(payload):
        captured.update(payload)
        return {
            "message": {"content": "A person in a blue shirt."},
            "prompt_eval_count": 30,
            "eval_count": 10,
        }

    monkeypatch.setattr(vision, "local_status", fake_status)
    monkeypatch.setattr(vision, "_post_chat", fake_post)

    caption = asyncio.run(vision.caption(IMAGE))
    assert caption.text == "A person in a blue shirt."
    assert caption.engine == "local"
    assert caption.usage["prompt"] == 30
    assert caption.usage["completion"] == 10
    assert captured["model"] == "moondream"
    assert captured["messages"][0]["images"] == ["AAAA"]
    assert captured["options"]["num_predict"] == 160
    assert captured["messages"][0]["content"] == "Describe this image."
    assert "persona" not in captured["messages"][0]["content"].lower()


def test_caption_qwen_disables_thinking_and_uses_pt_prompt(monkeypatch):
    settings = Settings()
    settings.vision.provider = "local"
    settings.vision.local_model = "qwen3.5:4b"
    vision = Vision(settings)
    captured = {}

    async def fake_status(force=False):
        return {
            "running": True,
            "installed": True,
            "models": ["qwen3.5:4b"],
            "url": "http://127.0.0.1:11434",
            "error": None,
        }

    async def fake_post(payload):
        captured.update(payload)
        return {
            "message": {"content": "Um documento com texto e formas coloridas."},
            "prompt_eval_count": 80,
            "eval_count": 20,
        }

    monkeypatch.setattr(vision, "local_status", fake_status)
    monkeypatch.setattr(vision, "_post_chat", fake_post)

    caption = asyncio.run(vision.caption(IMAGE))
    assert caption.text == "Um documento com texto e formas coloridas."
    assert caption.model == "qwen3.5:4b"
    assert captured["model"] == "qwen3.5:4b"
    assert captured["think"] is False
    assert captured["options"]["num_ctx"] == 4096
    assert captured["options"]["num_predict"] == 320
    assert "português" in captured["messages"][0]["content"].lower()


def test_caption_falls_back_to_short_prompts(monkeypatch):
    vision = Vision(_settings("local"))
    prompts = []

    async def fake_status(force=False):
        return {
            "running": True,
            "installed": True,
            "models": ["moondream:latest"],
            "url": "http://127.0.0.1:11434",
            "error": None,
        }

    async def fake_post(payload):
        prompt = payload["messages"][0]["content"]
        prompts.append(prompt)
        if len(prompts) == 1:
            return {"message": {"content": ""}, "eval_count": 1}
        return {"message": {"content": "A person at a desk."}, "eval_count": 10}

    monkeypatch.setattr(vision, "local_status", fake_status)
    monkeypatch.setattr(vision, "_post_chat", fake_post)

    caption = asyncio.run(vision.caption(IMAGE))
    assert caption.text == "A person at a desk."
    assert prompts == ["Describe this image.", "What do you see in this image?"]


def test_objects_from_caption_translates_known_words():
    vision = Vision(_settings("local"))
    objects = vision._objects_from_caption(
        "A person in a blue shirt at a table with a laptop and a cup of coffee."
    )
    assert objects == ["pessoa", "camisa", "mesa", "notebook", "xícara de café"]
    assert vision._objects_from_caption("") == []


def test_caption_unavailable(monkeypatch):
    vision = Vision(_settings("local"))

    async def not_running(force=False):
        return {"running": False, "installed": False, "models": [], "url": "", "error": "off"}

    monkeypatch.setattr(vision, "local_status", not_running)
    with pytest.raises(VisionError):
        asyncio.run(vision.caption(IMAGE))


def test_local_status_matches_model_tags(monkeypatch):
    class FakeResponse:
        status_code = 200

        def json(self):
            return {"models": [{"name": "qwen3.5:9b"}]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url):
            return FakeResponse()

    monkeypatch.setattr("app.vision.httpx.AsyncClient", FakeClient)
    settings = Settings()
    settings.vision.local_model = "qwen3.5:4b"
    info = asyncio.run(Vision(settings).local_status(force=True))
    assert info["installed"] is False

    settings.vision.local_model = "moondream"
    info = asyncio.run(Vision(settings).local_status(force=True))
    assert info["installed"] is False


def test_vision_config_api_sets_local_model(monkeypatch):
    saved = {}
    monkeypatch.setattr(
        main.settings, "save_vision", lambda **kwargs: saved.update(kwargs)
    )

    async def fake_status():
        return {
            "provider": "local",
            "model": "qwen3.5:4b",
            "mode": "auto",
            "ocr_lang": "pt",
        }

    monkeypatch.setattr(main.vision, "status", fake_status)

    with TestClient(main.app) as client:
        good = client.post(
            "/api/vision/config", json={"local_model": "qwen3.5:4b"}
        )
        assert good.status_code == 200
        assert saved["local_model"] == "qwen3.5:4b"
        assert good.json()["model"] == "qwen3.5:4b"

        bad = client.post(
            "/api/vision/config", json={"local_model": "modelo-inexistente"}
        )
        assert bad.status_code == 400


def test_save_vision_persists_local_model(monkeypatch, tmp_path):
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(config_module, "SETTINGS_FILE", settings_file)
    settings = Settings()
    settings.save_vision(local_model="qwen3.5:4b")
    data = json.loads(settings_file.read_text(encoding="utf-8"))
    assert data["vision"]["local_model"] == "qwen3.5:4b"
    assert settings.vision.local_model == "qwen3.5:4b"


def test_context_and_proactive_messages():
    vision = Vision(_settings("local"))
    block = vision.context_block("A person in a blue shirt.")
    assert "A person in a blue shirt." in block
    assert "não invente" in block.lower()

    proactive = vision.proactive_message("Antes", "Agora")
    assert "Antes" in proactive and "Agora" in proactive
    assert "[silêncio]" in proactive


class FakeVision:
    cfg = SimpleNamespace(
        enabled=True,
        provider="local",
        local_model="moondream",
        local_interval=30,
        similarity=0.82,
    )

    def __init__(self, similar=False, fail=False):
        self.similar = similar
        self.fail = fail
        self.calls = 0

    def plan(self, **kwargs):
        return "local"

    async def caption(self, image):
        self.calls += 1
        if self.fail:
            raise VisionError("modelo fora do ar")
        return Caption(
            text="A person in a blue shirt.",
            engine="local",
            model="moondream",
            usage={"prompt": 30, "completion": 10, "cost": None, "estimated": False},
        )

    async def analyze(self, image, mode=None):
        caption = await self.caption(image)
        return VisionResult(
            caption=caption.text,
            engine=caption.engine,
            model=caption.model,
            usage=caption.usage,
            mode=mode or "describe",
        )

    def is_similar(self, previous, current):
        return self.similar

    def context_block(self, caption="", text="", objects=None):
        return "CAPTION: " + caption

    def user_note(self, caption="", text="", objects=None):
        return "\n\n[Visão local] " + caption

    def proactive_message(self, previous, caption="", text="", objects=None):
        return "PROACTIVE " + caption

    async def status(self):
        return {"provider": "local", "installed": True, "running": True}


class FakeLLM:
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
        yield "Vi você de azul."
        if usage is not None:
            usage.update(
                {"prompt": 10, "completion": 4, "cost": None, "estimated": True}
            )


def _prepare(tmp_path, monkeypatch, fake_vision):
    monkeypatch.setattr(main, "llm", FakeLLM())
    monkeypatch.setattr(main, "vision", fake_vision)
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
    monkeypatch.setattr(main.settings, "offline", Settings().offline)
    monkeypatch.setattr(main.settings.offline, "force_local", False)
    monkeypatch.setattr(main.settings.offline, "fallback", True)
    monkeypatch.setattr(main.settings.vision, "provider", "local")


def _until(ws, types):
    events = []
    while True:
        event = ws.receive_json()
        events.append(event)
        if event["type"] in types:
            return events


def test_ws_local_vision_sends_caption_without_image(tmp_path, monkeypatch):
    fake = FakeVision()
    _prepare(tmp_path, monkeypatch, fake)
    llm = main.llm

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=visao-local") as ws:
            ws.send_json(
                {"type": "look", "image": IMAGE, "text": "como estou hoje?"}
            )
            events = _until(ws, ("done", "error"))
            assert events[-1]["type"] == "done", events[-1]
            extra = []
            for _ in range(4):
                event = ws.receive_json()
                extra.append(event)
                if event["type"] == "engine":
                    break

    kinds = [event["type"] for event in events]
    assert "error" not in kinds
    assert any(event["type"] == "vision_engine" for event in extra)
    assert any(event["type"] == "usage" for event in extra)
    assert fake.calls == 1
    assert llm.called == 1
    messages, _model = llm.seen[0]
    joined = str(messages)
    assert "CAPTION: A person in a blue shirt." in joined
    assert "image_url" not in joined
    assert "AAAA" not in joined


def test_ws_local_vision_skips_similar_proactive_frame(tmp_path, monkeypatch):
    fake = FakeVision(similar=True)
    _prepare(tmp_path, monkeypatch, fake)
    llm = main.llm

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=visao-igual") as ws:
            ws.send_json({"type": "look", "image": IMAGE, "proactive": True})
            events = [ws.receive_json(), ws.receive_json(), ws.receive_json()]

    kinds = [event["type"] for event in events]
    assert kinds == ["vision_engine", "vision_skip", "usage"]
    assert llm.called == 0


def test_ws_local_vision_failure_returns_message(tmp_path, monkeypatch):
    fake = FakeVision(fail=True)
    _prepare(tmp_path, monkeypatch, fake)

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=visao-falha") as ws:
            ws.send_json({"type": "look", "image": IMAGE, "text": "o que é isso?"})
            events = _until(ws, ("done", "error"))
            usage = ws.receive_json()
            while usage["type"] != "usage":
                usage = ws.receive_json()

    text = "".join(event.get("text", "") for event in events if event["type"] == "token")
    assert "visão local" in text.lower()
    assert usage["type"] == "usage"
