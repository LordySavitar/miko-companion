from types import SimpleNamespace

import pytest

from app.brain import Brain
from app.config import Settings
from app.llm import LLMError


class StubLLM:
    def __init__(self, pieces=None, error=None, clone_pieces=None):
        self.pieces = list(pieces or [])
        self.error = error
        self.clone_pieces = list(clone_pieces if clone_pieces is not None else self.pieces)
        self.calls = 0
        self.cfg = SimpleNamespace(model="stub")

    async def stream(self, messages, usage=None, model=None):
        self.calls += 1
        if self.error:
            raise LLMError(self.error)
        for piece in self.pieces:
            yield piece
        if usage is not None:
            usage.update(
                {"prompt": 1, "completion": 1, "cost": None, "estimated": True}
            )

    def with_config(self, **changes):
        clone = StubLLM(self.clone_pieces)
        clone.cfg = SimpleNamespace(model=changes.get("model", "stub"))
        return clone


def _health(running=True, models=None):
    async def fake(force=False):
        return {
            "url": "http://127.0.0.1:11434",
            "running": running,
            "models": list(models or []),
            "error": None,
        }

    return fake


@pytest.fixture()
def settings(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    cfg = Settings()
    cfg.llm.provider = "openrouter"
    cfg.llm.api_key_env = "OPENROUTER_API_KEY"
    cfg.offline.chain = ["cloud", "ollama", "local"]
    cfg.offline.fallback = True
    cfg.offline.cloud_cooldown = 60
    cfg.local.chat_model = "qwen2.5:3b"
    return cfg


async def _collect(stream) -> str:
    return "".join([piece async for piece in stream])


def test_cloud_is_used_when_available(settings, monkeypatch):
    brain = Brain(settings)
    monkeypatch.setattr(brain, "ollama_health", _health(True, ["qwen2.5:3b"]))
    cloud = StubLLM(["Oi", "!"])
    assert asyncio_run(_collect(brain.stream([], cloud))) == "Oi!"
    assert brain.last_used == "cloud"
    assert cloud.calls == 1


def test_failover_to_ollama_keeps_streaming(settings, monkeypatch):
    brain = Brain(settings)
    monkeypatch.setattr(brain, "ollama_health", _health(True, ["qwen2.5:3b"]))
    cloud = StubLLM(error="sem internet", clone_pieces=["resposta local"])
    text = asyncio_run(_collect(brain.stream([], cloud)))
    assert text == "resposta local"
    assert brain.last_used == "ollama"
    assert brain.cooldowns()["cloud"] > 0


def test_cooldown_skips_cloud_on_next_turn(settings, monkeypatch):
    brain = Brain(settings)
    monkeypatch.setattr(brain, "ollama_health", _health(True, ["qwen2.5:3b"]))
    cloud = StubLLM(error="caiu", clone_pieces=["ok"])
    asyncio_run(_collect(brain.stream([], cloud)))
    cloud.calls = 0

    second = StubLLM(["nuvem"], clone_pieces=["ok"])
    text = asyncio_run(_collect(brain.stream([], second)))
    assert text == "ok"
    assert second.calls == 0


def test_everything_down_raises_for_local_fallback(settings, monkeypatch):
    brain = Brain(settings)
    monkeypatch.setattr(brain, "ollama_health", _health(False))
    cloud = StubLLM(error="sem internet")
    with pytest.raises(LLMError):
        asyncio_run(_collect(brain.stream([], cloud)))
    assert brain.last_used == "local"


def test_missing_key_never_calls_cloud(settings, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    brain = Brain(settings)
    monkeypatch.setattr(brain, "ollama_health", _health(False))
    cloud = StubLLM(["não deveria"])
    with pytest.raises(LLMError):
        asyncio_run(_collect(brain.stream([], cloud)))
    assert cloud.calls == 0


def test_image_goes_directly_to_cloud(settings, monkeypatch):
    brain = Brain(settings)
    monkeypatch.setattr(brain, "ollama_health", _health(False))
    cloud = StubLLM(["Que corte bonito!"])
    text = asyncio_run(_collect(brain.stream([], cloud, image=True)))
    assert text == "Que corte bonito!"
    assert brain.last_used == "cloud"


def test_planned_reports_local_without_anything(settings, monkeypatch):
    brain = Brain(settings)
    monkeypatch.setattr(brain, "ollama_health", _health(False))
    assert asyncio_run(brain.planned()) == "cloud"  # nuvem ainda não falhou
    brain._cloud_down_until = 10**12
    assert asyncio_run(brain.planned()) == "local"


def asyncio_run(coro):
    import asyncio

    return asyncio.run(coro)
