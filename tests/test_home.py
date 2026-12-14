import asyncio
import importlib.util
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings
from app.home import AdapterError, HomeService, HttpAdapter, Registry
from app.home.intents import parse
from app.home.registry import Device, normalize
from app.memory import Memory
from app.usage import Usage


class MemoryAdapter:
    def __init__(self) -> None:
        self.states: dict[str, dict] = {}

    async def status(self, device: Device) -> dict:
        return dict(self.states.get(device.id, {}))

    async def execute(self, device: Device, action: str, value: int | None = None) -> None:
        state = self.states.setdefault(device.id, {"online": True})
        if action == "on":
            state["on"] = True
        elif action == "off":
            state["on"] = False
        elif action == "toggle":
            state["on"] = not state.get("on", False)
        elif action == "brightness":
            state["on"] = True
            state["brightness"] = int(value or 0)
        elif action == "lock":
            state["locked"] = True
        elif action == "unlock":
            state["locked"] = False
        elif action == "open":
            state["open"] = True
        elif action == "close":
            state["open"] = False


def _registry(tmp_path: Path) -> Registry:
    return Registry(tmp_path / "home.db")


def _service(tmp_path: Path) -> tuple[HomeService, MemoryAdapter]:
    registry = _registry(tmp_path)
    adapter = MemoryAdapter()
    return HomeService(Settings(), registry=registry, adapter=adapter), adapter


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


def test_normalize_and_registry_resolution(tmp_path):
    registry = _registry(tmp_path)
    light = registry.add_device(name="Luz da sala", room="Sala", kind="light")
    plug = registry.add_device(
        name="Tomada do café", room="Cozinha", kind="plug", aliases=["café"]
    )
    assert normalize("  Luz   da SALA! ") == "luz da sala"
    assert [device.id for device in registry.resolve("luz da sala")] == [light.id]
    assert [device.id for device in registry.resolve("tomada do café")] == [plug.id]
    assert [device.id for device in registry.resolve("café")] == [plug.id]
    assert [device.id for device in registry.resolve("luz")] == [light.id]


def test_parse_portuguese_commands(tmp_path):
    registry = _registry(tmp_path)
    light = registry.add_device(name="Luz da sala", room="Sala", kind="light")
    plug = registry.add_device(name="Tomada do café", room="Cozinha", kind="plug")
    lock = registry.add_device(name="Porta da frente", room="Entrada", kind="lock")

    intent = parse("acenda a luz da sala", registry)
    assert intent.kind == "command"
    assert intent.action == "on"
    assert [device.id for device in intent.devices] == [light.id]

    intent = parse("deixa a luz da sala em 30%", registry)
    assert intent.action == "brightness"
    assert intent.value == 30

    intent = parse("a tomada do café está ligada?", registry)
    assert intent.kind == "status"
    assert [device.id for device in intent.devices] == [plug.id]

    intent = parse("apague tudo", registry)
    assert intent.kind == "all"
    assert intent.action == "off"

    intent = parse("boa noite", registry)
    assert intent.kind == "scene"

    intent = parse("destranque a porta da frente", registry)
    assert intent.action == "unlock"
    assert [device.id for device in intent.devices] == [lock.id]

    assert parse("sim", registry).kind == "confirm"
    assert parse("sim, por favor", registry).kind == "confirm"
    assert parse("não", registry).kind == "cancel"
    assert parse("não acenda a luz", registry).kind == "unknown"
    assert parse("qual a capital da França?", registry).kind == "unknown"
    assert parse("desliga a música", registry).kind == "unknown"
    assert parse("acenda a luz do banheiro", registry).kind == "clarify"


def test_service_command_status_and_audit(tmp_path):
    service, adapter = _service(tmp_path)
    plug = service.registry.add_device(
        name="Tomada do café", room="Cozinha", kind="plug", adapter="fake"
    )
    result = asyncio.run(service.handle("acenda a tomada do café"))
    assert result is not None
    assert result.kind == "action"
    assert "liguei" in result.reply
    assert adapter.states[plug.id]["on"] is True

    result = asyncio.run(service.handle("a tomada do café está ligada?"))
    assert result is not None
    assert result.kind == "status"
    assert "ligada" in result.reply
    assert service.audit(5)[0]["ok"] is True


def test_service_relative_brightness(tmp_path):
    service, adapter = _service(tmp_path)
    light = service.registry.add_device(
        name="Luz da sala", room="Sala", kind="light", adapter="fake"
    )
    adapter.states[light.id] = {"on": True, "brightness": 50}
    result = asyncio.run(service.handle("aumenta a luz da sala em 20"))
    assert result is not None
    assert adapter.states[light.id]["brightness"] == 70
    assert "70%" in result.reply


def test_service_confirm_without_pending_is_left_to_chat(tmp_path):
    service, _ = _service(tmp_path)
    assert asyncio.run(service.handle("sim")) is None
    assert asyncio.run(service.handle("não")) is None


def test_service_critical_action_needs_confirmation(tmp_path):
    service, adapter = _service(tmp_path)
    lock = service.registry.add_device(
        name="Porta da frente", room="Entrada", kind="lock", adapter="fake"
    )
    adapter.states[lock.id] = {"locked": True}

    result = asyncio.run(service.handle("destranque a porta da frente"))
    assert result is not None
    assert result.needs_confirmation is True
    assert "Confirma" in result.reply
    assert adapter.states[lock.id]["locked"] is True

    result = asyncio.run(service.handle("sim"))
    assert result is not None
    assert "destranquei" in result.reply
    assert adapter.states[lock.id]["locked"] is False
    assert service.audit(5)[0]["action"] == "unlock"


def test_service_scene_turns_everything_off(tmp_path):
    service, adapter = _service(tmp_path)
    plug = service.registry.add_device(
        name="Tomada do café", room="Cozinha", kind="plug", adapter="fake"
    )
    adapter.states[plug.id] = {"on": True}
    result = asyncio.run(service.handle("boa noite"))
    assert result is not None
    assert "Cena" in result.reply
    assert adapter.states[plug.id]["on"] is False


def test_service_unknown_is_left_to_llm(tmp_path):
    service, _ = _service(tmp_path)
    assert asyncio.run(service.handle("qual a capital da França?")) is None


def test_validate_local_url_blocks_public_ip():
    adapter = HttpAdapter(timeout=1)
    with pytest.raises(AdapterError):
        asyncio.run(adapter.status(Device(id="x", name="x", adapter="fake", address="http://8.8.8.8")))
    with pytest.raises(AdapterError):
        asyncio.run(
            adapter.status(
                Device(id="x", name="x", adapter="fake", address="http://exemplo.local")
            )
        )


def _load_fake_device():
    path = Path(__file__).resolve().parents[1] / "scripts" / "fake_device.py"
    spec = importlib.util.spec_from_file_location("miko_fake_device", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def fake_server():
    module = _load_fake_device()
    module.Handler.state = module.DeviceState("Luz da sala", "light")
    server = ThreadingHTTPServer(("127.0.0.1", 0), module.Handler)
    server.quiet = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


def test_http_adapter_fake_shelly_and_tasmota(fake_server):
    adapter = HttpAdapter(timeout=2)
    fake = Device(id="fake", name="Tomada", kind="plug", adapter="fake", address=fake_server)
    asyncio.run(adapter.execute(fake, "on"))
    assert asyncio.run(adapter.status(fake))["on"] is True

    shelly = Device(
        id="shelly", name="Luz", kind="light", adapter="shelly", address=fake_server
    )
    asyncio.run(adapter.execute(shelly, "brightness", 40))
    state = asyncio.run(adapter.status(shelly))
    assert state["on"] is True
    assert state["brightness"] == 40

    tasmota = Device(
        id="tasmota", name="Tomada", kind="plug", adapter="tasmota", address=fake_server
    )
    asyncio.run(adapter.execute(tasmota, "off"))
    assert asyncio.run(adapter.status(tasmota))["on"] is False


def test_generic_http_adapter(fake_server):
    adapter = HttpAdapter(timeout=2)
    device = Device(
        id="generic",
        name="Tomada",
        kind="plug",
        adapter="http",
        address=fake_server,
        config={
            "status_path": "/state",
            "state_map": {"on": "on"},
            "command_path": "/action",
            "command_method": "POST",
            "command_body": {"action": "{action}", "value": "{value}"},
        },
    )
    asyncio.run(adapter.execute(device, "on"))
    assert asyncio.run(adapter.status(device))["on"] is True


def test_home_api_and_websocket(monkeypatch, tmp_path):
    service, adapter = _service(tmp_path)
    plug = service.registry.add_device(
        name="Tomada do café", room="Cozinha", kind="plug", adapter="fake"
    )
    lock = service.registry.add_device(
        name="Porta da frente", room="Entrada", kind="lock", adapter="fake"
    )
    adapter.states[lock.id] = {"locked": True}
    monkeypatch.setattr(main, "home", service)
    monkeypatch.setattr(main, "memory", Memory(tmp_path / "memory.db"))
    monkeypatch.setattr(main, "usage_log", Usage(tmp_path / "usage.db"))
    monkeypatch.setattr(main, "tts", _no_tts())

    with TestClient(main.app) as client:
        snapshot = client.get("/api/home").json()
        assert snapshot["devices"][0]["id"] == plug.id

        response = client.post(
            f"/api/home/devices/{plug.id}/action", json={"action": "on"}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is True
        assert adapter.states[plug.id]["on"] is True

        audit = client.get("/api/home/audit").json()["audit"]
        assert audit and audit[0]["action"] == "on"

        response = client.post(
            f"/api/home/devices/{lock.id}/action", json={"action": "unlock"}
        )
        assert response.json()["needs_confirmation"] is True
        assert adapter.states[lock.id]["locked"] is True
        response = client.post("/api/home/confirm", json={"accept": True})
        assert response.json()["ok"] is True
        assert adapter.states[lock.id]["locked"] is False

        with client.websocket_connect("/ws?session=home") as ws:
            ws.send_json({"type": "user_text", "text": "acenda a tomada do café"})
            events = []
            while True:
                event = ws.receive_json()
                events.append(event)
                if event["type"] in ("done", "error"):
                    break
            types = [event["type"] for event in events]
            assert "home" in types
            text = "".join(
                event.get("text", "") for event in events if event["type"] == "token"
            )
            assert "liguei" in text
