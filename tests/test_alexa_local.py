import asyncio
import functools
import json
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config as config_module
from app import main
from app.alexa import AlexaService
from app.config import Settings
from app.home import HomeService, Registry
from app.home.registry import Device
from app.local_hue import (
    HUE_USERNAME,
    LocalHueBridge,
    build_ssdp_response,
    device_is_dimmable,
    eligible_home_device,
    is_local_client,
)


class StubAdapter:
    def __init__(self):
        self.calls = []
        self.states = {}

    async def status(self, device):
        return {"online": True, **self.states.get(device.id, {})}

    async def execute(self, device, action, value=None):
        self.calls.append((device.id, action, value))
        state = dict(self.states.get(device.id, {"on": False}))
        if action == "on":
            state["on"] = True
        elif action == "off":
            state["on"] = False
        elif action == "brightness":
            state["on"] = True
            state["brightness"] = int(value or 0)
        self.states[device.id] = state


class LoopThread:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def run(self, coro, timeout=10):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def close(self):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)
        self.loop.close()


def _home_fixture(tmp_path):
    settings = Settings()
    settings.home.enabled = True
    registry = Registry(tmp_path / "home.db")
    adapter = StubAdapter()
    home = HomeService(settings, registry=registry, adapter=adapter)
    lamp = registry.add_device(
        name="Luz da Sala",
        room="Sala",
        kind="light",
        adapter="fake",
        address="http://127.0.0.1:9",
        capabilities=["on_off", "brightness"],
        config={},
        aliases=["luz da sala"],
    )
    plug = registry.add_device(
        name="Tomada Café",
        room="Cozinha",
        kind="plug",
        adapter="fake",
        address="http://127.0.0.1:9",
        capabilities=["on_off"],
        config={},
        aliases=["tomada cafe"],
    )
    lock = registry.add_device(
        name="Fechadura",
        room="Entrada",
        kind="lock",
        adapter="fake",
        address="http://127.0.0.1:9",
        capabilities=["lock"],
        config={},
        aliases=["fechadura"],
    )
    sensor = registry.add_device(
        name="Sensor",
        room="Sala",
        kind="sensor",
        adapter="ble",
        address="AA:BB:CC:DD:EE:FF",
        capabilities=["status"],
        config={},
        aliases=["sensor"],
    )
    return settings, registry, adapter, home, lamp, plug, lock, sensor


def test_local_client_and_device_eligibility():
    assert is_local_client("127.0.0.1") is True
    assert is_local_client("192.168.0.10") is True
    assert is_local_client("::1") is True
    assert is_local_client("::ffff:10.0.0.5") is True
    assert is_local_client("8.8.8.8") is False
    assert is_local_client("") is False
    assert is_local_client("nao-ip") is False

    light = Device(id="1", name="Luz", kind="light")
    dimmer = Device(
        id="2", name="Dimmer", kind="light", capabilities=["on_off", "brightness"]
    )
    lock = Device(id="3", name="Porta", kind="lock", capabilities=["lock"])
    sensor = Device(id="4", name="Sensor", kind="sensor")
    generic = Device(id="5", name="Genérico", kind="generic", capabilities=["on_off"])
    assert eligible_home_device(light) is True
    assert eligible_home_device(dimmer) is True
    assert eligible_home_device(generic) is True
    assert eligible_home_device(lock) is False
    assert eligible_home_device(sensor) is False
    assert device_is_dimmable(dimmer) is True
    assert device_is_dimmable(light) is False


def test_ssdp_response_formats():
    serial = "001788FFFE123456"
    root = build_ssdp_response(
        "M-SEARCH * HTTP/1.1\r\nST: upnp:rootdevice\r\n", "192.168.0.10", 80, serial
    )
    assert root is not None
    assert b"LOCATION: http://192.168.0.10:80/description.xml" in root
    assert b"ST: upnp:rootdevice" in root
    expected_uuid = f"2f402f80-da50-11e1-9b23-{serial[-12:].lower()}"
    assert f"USN: uuid:{expected_uuid}::upnp:rootdevice".encode() in root
    assert b"hue-bridgeid: " + serial.encode() in root
    assert root.endswith(b"\r\n\r\n")

    basic = build_ssdp_response(
        "M-SEARCH * HTTP/1.1\r\nST: urn:schemas-upnp-org:device:Basic:1\r\n",
        "192.168.0.10",
        80,
        serial,
    )
    assert basic is not None
    assert b"ST: urn:schemas-upnp-org:device:Basic:1" in basic
    assert b"::upnp:rootdevice" not in basic
    assert build_ssdp_response("NOTIFY * HTTP/1.1", "192.168.0.10", 80, serial) is None


def test_local_bridge_start_error_is_reported(tmp_path):
    bridge = LocalHueBridge(
        data_dir=tmp_path,
        host="192.0.2.123",
        port=80,
        enable_ssdp=False,
        expose_ids=[],
    )
    assert asyncio.run(bridge.start()) is False
    status = bridge.status()
    assert status["running"] is False
    assert "porta" in status["error"]
    assert status["exposed"] == []


def test_local_bridge_controls_exposed_devices_and_audits(tmp_path):
    settings, _registry, adapter, home, lamp, plug, lock, _sensor = _home_fixture(tmp_path)
    settings.alexa.enabled = True
    settings.alexa.provider = "local"
    settings.alexa.local_port = 0
    settings.alexa.local_expose = [lamp.id, plug.id, lock.id]
    service = AlexaService(
        settings,
        data_dir=tmp_path / "alexa",
        home=home,
        sync_settings=False,
        bridge_factory=functools.partial(LocalHueBridge, enable_ssdp=False),
    )
    loop = LoopThread().start()
    base = ""
    try:
        loop.run(service.sync_local_bridge())
        snapshot = service.snapshot()
        bridge = snapshot["local_bridge"]
        assert bridge["running"] is True
        assert bridge["error"] == ""
        assert [item["id"] for item in bridge["exposed"]] == [lamp.id, plug.id]
        assert [item["light_id"] for item in bridge["exposed"]] == ["1", "2"]
        assert snapshot["local_ready"] is True
        assert {item["id"] for item in bridge["candidates"]} == {lamp.id, plug.id}
        assert "Ponte local ativa" in snapshot["message"]
        port = bridge["port"]
        assert port > 0
        base = f"http://127.0.0.1:{port}"

        with httpx.Client(base_url=base, timeout=5, trust_env=False) as client:
            description = client.get("/description.xml")
            assert description.status_code == 200
            assert "text/xml" in description.headers["content-type"]
            assert "Miko Casa" in description.text
            assert bridge["bridge_id"] in description.text

            unauthorized = client.get("/api/outro")
            assert unauthorized.status_code == 200
            assert unauthorized.json()[0]["error"]["type"] == 1
            assert client.get("/api").json()[0]["error"]["type"] == 1

            created = client.post("/api", json={"devicetype": "alexa#echo"})
            assert created.status_code == 200
            assert created.json() == [{"success": {"username": HUE_USERNAME}}]
            bad_create = client.post("/api", json={})
            assert bad_create.status_code == 400

            lights = client.get(f"/api/{HUE_USERNAME}/lights").json()
            assert set(lights) == {"1", "2"}
            assert lights["1"]["name"] == "Luz da Sala"
            assert lights["1"]["type"] == "Dimmable light"
            assert lights["1"]["state"]["on"] is False
            assert lights["1"]["state"]["bri"] == 0
            assert lights["2"]["name"] == "Tomada Café"
            assert lights["2"]["type"] == "On/Off light"
            assert "bri" not in lights["2"]["state"]

            full = client.get(f"/api/{HUE_USERNAME}").json()
            assert full["config"]["bridgeid"] == bridge["bridge_id"]
            assert full["config"]["name"] == "Miko Casa"
            assert set(full["lights"]) == {"1", "2"}
            config = client.get(f"/api/{HUE_USERNAME}/config").json()
            assert config["apiversion"] == "1.16.0"
            assert client.get(f"/api/{HUE_USERNAME}/groups").json() == {}

            on_response = client.put(
                f"/api/{HUE_USERNAME}/lights/1/state", json={"on": True}
            )
            assert on_response.status_code == 200
            assert on_response.json() == [
                {"success": {"/lights/1/state/on": True}}
            ]
            assert adapter.calls[-1] == (lamp.id, "on", None)
            assert home.registry.get_device(lamp.id).state["on"] is True
            lights = client.get(f"/api/{HUE_USERNAME}/lights").json()
            assert lights["1"]["state"]["on"] is True
            assert lights["1"]["state"]["bri"] == 254

            bri_response = client.put(
                f"/api/{HUE_USERNAME}/lights/1/state", json={"bri": 127}
            )
            assert bri_response.status_code == 200
            assert adapter.calls[-1] == (lamp.id, "brightness", 50)
            lights = client.get(f"/api/{HUE_USERNAME}/lights").json()
            assert lights["1"]["state"]["bri"] == 127
            assert home.registry.get_device(lamp.id).state["brightness"] == 50

            off_response = client.put(
                f"/api/{HUE_USERNAME}/lights/1/state", json={"bri": 0}
            )
            assert off_response.status_code == 200
            assert adapter.calls[-1] == (lamp.id, "off", None)
            assert home.registry.get_device(lamp.id).state["on"] is False

            plug_off = client.put(
                f"/api/{HUE_USERNAME}/lights/2/state", json={"on": False}
            )
            assert plug_off.status_code == 200
            assert adapter.calls[-1] == (plug.id, "off", None)

            invalid = client.put(
                f"/api/{HUE_USERNAME}/lights/1/state", json={"on": "sim"}
            )
            assert invalid.status_code == 400
            assert "error" in invalid.json()[0]
            invalid = client.put(
                f"/api/{HUE_USERNAME}/lights/1/state", json={"bri": "x"}
            )
            assert invalid.status_code == 400
            assert client.get(f"/api/{HUE_USERNAME}/lights/3").status_code == 404
            assert (
                client.put(
                    f"/api/{HUE_USERNAME}/lights/3/state", json={"on": True}
                ).status_code
                == 404
            )
            assert not any(call[0] == lock.id for call in adapter.calls)

        audit = service.snapshot()["audit"]
        assert any(item["action"] == "bridge" and item["ok"] for item in audit)
        home_audit = home.audit()
        assert any(item["action"] == "on" and item["device_id"] == lamp.id for item in home_audit)

        loop.run(service.close())
        assert service.snapshot()["local_bridge"]["running"] is False
        with pytest.raises(httpx.HTTPError):
            httpx.get(base + "/description.xml", timeout=2, trust_env=False)
    finally:
        loop.run(service.close())
        loop.close()


def test_local_provider_disabled_and_changes_stop_bridge(tmp_path):
    settings, _registry, _adapter, home, lamp, _plug, _lock, _sensor = _home_fixture(tmp_path)
    settings.alexa.enabled = True
    settings.alexa.provider = "local"
    settings.alexa.local_port = 0
    settings.alexa.local_expose = [lamp.id]
    service = AlexaService(
        settings,
        data_dir=tmp_path / "alexa",
        home=home,
        sync_settings=False,
        bridge_factory=functools.partial(LocalHueBridge, enable_ssdp=False),
    )
    loop = LoopThread().start()
    try:
        loop.run(service.sync_local_bridge())
        first = service.snapshot()["local_bridge"]
        assert first["running"] is True
        assert first["port"] > 0
        loop.run(service.sync_local_bridge())
        assert service.snapshot()["local_bridge"]["port"] == first["port"]
        settings.alexa.provider = "alexapy"
        loop.run(service.sync_local_bridge())
        assert service.snapshot()["local_bridge"]["running"] is False
        settings.alexa.provider = "local"
        settings.alexa.local_expose = []
        loop.run(service.sync_local_bridge())
        snapshot = service.snapshot()
        assert snapshot["local_bridge"]["running"] is True
        assert snapshot["local_bridge"]["exposed"] == []
        assert "nenhum aparelho exposto" in snapshot["message"]
        assert snapshot["local_ready"] is False
    finally:
        loop.run(service.close())
        loop.close()


def test_save_alexa_local_fields_and_validation(monkeypatch, tmp_path):
    target = tmp_path / "settings.json"
    target.write_text(json.dumps({"host": "127.0.0.1"}), encoding="utf-8")
    monkeypatch.setattr(config_module, "SETTINGS_FILE", target)
    settings = Settings()
    settings.save_alexa(
        enabled=True,
        provider="local",
        local_port=8080,
        local_ip="192.168.0.20",
        local_expose=["a", "b", "a", " "],
    )
    raw = json.loads(target.read_text(encoding="utf-8"))
    assert raw["alexa"]["local_port"] == 8080
    assert raw["alexa"]["local_ip"] == "192.168.0.20"
    assert raw["alexa"]["local_expose"] == ["a", "b"]
    assert settings.alexa.local_port == 8080
    assert settings.alexa.local_ip == "192.168.0.20"
    assert settings.alexa.local_expose == ["a", "b"]
    with pytest.raises(ValueError):
        settings.save_alexa(local_port=0)
    with pytest.raises(ValueError):
        settings.save_alexa(local_ip="8.8.8.8")
    with pytest.raises(ValueError):
        settings.save_alexa(local_ip="nao-ip")
    with pytest.raises(ValueError):
        settings.save_alexa(local_expose=[str(index) for index in range(65)])


def test_api_alexa_config_passes_local_fields(monkeypatch):
    captured = {}

    class FakeService:
        def snapshot(self):
            return {"provider": "local"}

        async def sync_local_bridge(self):
            captured["synced"] = True

    monkeypatch.setattr(main, "alexa_service", FakeService())

    def fake_save(**kwargs):
        captured["save"] = kwargs

    monkeypatch.setattr(main.settings, "save_alexa", fake_save)
    client = TestClient(main.app)
    response = client.post(
        "/api/alexa/config",
        json={
            "enabled": True,
            "provider": "local",
            "local_port": 80,
            "local_ip": "192.168.0.2",
            "local_expose": ["d1"],
        },
    )
    assert response.status_code == 200
    assert captured["synced"] is True
    assert captured["save"]["local_port"] == 80
    assert captured["save"]["local_ip"] == "192.168.0.2"
    assert captured["save"]["local_expose"] == ["d1"]

    def bad_save(**kwargs):
        raise ValueError("Porta da ponte local inválida (use 1 a 65535).")

    monkeypatch.setattr(main.settings, "save_alexa", bad_save)
    response = client.post(
        "/api/alexa/config", json={"provider": "local", "local_port": 0}
    )
    assert response.status_code == 400
