from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import main
from app.memory import Memory
from app.usage import Usage


class FakeLLM:
    provider = "fake"
    cfg = SimpleNamespace(model="fake-model", api_key="x", api_key_env="FAKE_KEY")

    def describe(self):
        return {"provider": self.provider, "model": self.cfg.model}

    async def stream(self, messages, usage=None, model=None):
        for piece in ["Oi! ", "Tudo bem?"]:
            yield piece
        if usage is not None:
            usage.update(
                {"prompt": 12, "completion": 7, "cost": 0.0001, "estimated": False}
            )

    async def complete(self, messages, usage=None, model=None):
        return "[]"


def test_ws_turn_reports_and_records_usage(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "llm", FakeLLM())
    monkeypatch.setattr(main, "memory", Memory(tmp_path / "memory.db"))
    monkeypatch.setattr(main, "usage_log", Usage(tmp_path / "usage.db"))
    monkeypatch.setattr(
        main,
        "tts",
        SimpleNamespace(
            backend="none",
            cfg=SimpleNamespace(max_sentences=12, voice="none"),
        ),
    )

    with TestClient(main.app) as client:
        with client.websocket_connect("/ws?session=teste") as ws:
            ws.send_json({"type": "user_text", "text": "oi miko"})
            events = []
            while True:
                event = ws.receive_json()
                events.append(event)
                if event["type"] in ("done", "error"):
                    break
            usage = ws.receive_json()

    kinds = [event["type"] for event in events]
    assert kinds[0] == "start"
    assert "token" in kinds
    assert "Oi! " in "".join(e.get("text", "") for e in events if e["type"] == "token")
    assert usage["type"] == "usage"
    assert usage["data"]["today"]["requests"] == 1
    assert usage["data"]["today"]["prompt"] == 12
    assert usage["data"]["today"]["completion"] == 7
    assert usage["data"]["today"]["total"] == 19
