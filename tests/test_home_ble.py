import asyncio
import json
import struct
import sys
from types import SimpleNamespace

import pytest

from app import config as config_module
from app.config import Settings
from app.home import AdapterError, BleAdapter, HomeService, Registry, discovery
from app.home.adapters.ble import (
    encode_ble_command,
    normalize_allowlist,
    normalize_uuid,
    parse_ble_state,
)
from app.home.registry import Device

SERVICE_UUID = "0000181a-0000-1000-8000-00805f9b34fb"
STATE_CHAR = "00002a6e-0000-1000-8000-00805f9b34fb"
COMMAND_CHAR = "00002a6f-0000-1000-8000-00805f9b34fb"


class FakeBleClient:
    def __init__(self, data=b""):
        self.data = data
        self.calls = []
        self.entered = False
        self.exited = False

    async def __aenter__(self):
        self.entered = True
        return self

    async def __aexit__(self, *args):
        self.exited = True
        return False

    async def read_gatt_char(self, char_uuid):
        self.calls.append(("read", char_uuid))
        if isinstance(self.data, Exception):
            raise self.data
        return bytearray(self.data)

    async def write_gatt_char(self, char_uuid, data, response=None):
        self.calls.append(("write", char_uuid, bytes(data), response))


def _device(**overrides):
    base = {
        "id": "ble1",
        "name": "Sensor Sala",
        "room": "Sala",
        "kind": "sensor",
        "adapter": "ble",
        "address": "AA:BB:CC:DD:EE:FF",
        "capabilities": ["status"],
        "config": {
            "service_uuid": "181a",
            "state_char_uuid": "2a6e",
            "value_type": "int16le",
            "scale": 0.01,
            "state_key": "temperature",
        },
    }
    base.update(overrides)
    return Device(**base)


def test_uuid_helpers_and_values():
    assert normalize_uuid("181A") == SERVICE_UUID
    assert normalize_uuid("00002a6e") == STATE_CHAR
    assert normalize_allowlist(["181a", SERVICE_UUID]) == [SERVICE_UUID]
    with pytest.raises(ValueError):
        normalize_uuid("não-é-uuid")


def test_parse_ble_state_formats():
    config = {"value_type": "bool", "state_key": "on"}
    assert parse_ble_state(config, b"\x01") == {"on": True}
    assert parse_ble_state(config, b"\x00") == {"on": False}

    assert parse_ble_state({"value_type": "text", "state_key": "value"}, b" oi ") == {
        "value": "oi"
    }
    state = parse_ble_state(
        {
            "value_type": "int16le",
            "scale": 0.01,
            "state_key": "temperature",
        },
        struct.pack("<h", 2250),
    )
    assert state == {"temperature": 22.5}
    state = parse_ble_state(
        {"value_type": "uint16le", "scale": 0.01, "state_key": "temperature"},
        struct.pack("<H", 2300),
    )
    assert state == {"temperature": 23}
    state = parse_ble_state(
        {"value_type": "uint8", "state_key": "brightness"}, b"\x2a"
    )
    assert state == {"brightness": 42}
    state = parse_ble_state(
        {
            "value_type": "json",
            "state_map": {"temperature": "temp.c", "humidity": "hum"},
        },
        b'{"temp":{"c":21.5},"hum":55}',
    )
    assert state == {"temperature": 21.5, "humidity": 55.0}
    with pytest.raises(AdapterError):
        parse_ble_state({"value_type": "uint16le"}, b"\x01")


def test_encode_ble_commands():
    config = {
        "command_payloads": {
            "on": "01",
            "off": "00",
            "brightness": "{value:02x}",
        }
    }
    assert encode_ble_command(config, "on") == b"\x01"
    assert encode_ble_command(config, "off") == b"\x00"
    assert encode_ble_command(config, "brightness", 42) == b"\x2a"
    with pytest.raises(AdapterError):
        encode_ble_command(config, "toggle")

    assert encode_ble_command(
        {"command_encoding": "uint8", "command_payloads": {"brightness": "{value}"}},
        "brightness",
        55,
    ) == b"\x37"
    assert encode_ble_command(
        {"command_encoding": "text", "command_payloads": {"on": "ON"}}, "on"
    ) == b"ON"
    assert json.loads(
        encode_ble_command(
            {"command_encoding": "json", "command_payloads": {"brightness": {"value": "{value}"}}},
            "brightness",
            30,
        ).decode()
    ) == {"value": "30"}


def test_ble_adapter_requires_allowlisted_service():
    fake = FakeBleClient(struct.pack("<h", 2250))
    adapter = BleAdapter(timeout=2, allowlist=["181a"], client_factory=lambda addr: fake)
    device = _device()
    state = asyncio.run(adapter.status(device))
    assert state == {"online": True, "temperature": 22.5}
    assert fake.entered is True
    assert fake.exited is True
    assert fake.calls == [("read", STATE_CHAR)]
    assert adapter.available() is True
    assert adapter.status_info() == {"available": True, "allowlist": [SERVICE_UUID]}

    other = _device(config={"service_uuid": "ffe0", "state_char_uuid": "2a6e"})
    with pytest.raises(AdapterError, match="allowlist"):
        asyncio.run(adapter.status(other))

    empty = BleAdapter(timeout=2, client_factory=lambda addr: fake)
    with pytest.raises(AdapterError, match="allowlist"):
        asyncio.run(empty.status(_device()))

    missing_service = _device(config={"state_char_uuid": "2a6e"})
    with pytest.raises(AdapterError, match="service_uuid"):
        asyncio.run(adapter.status(missing_service))

    missing_char = _device(config={"service_uuid": "181a"})
    with pytest.raises(AdapterError, match="state_char_uuid"):
        asyncio.run(adapter.status(missing_char))


def test_ble_adapter_execute_commands_and_errors():
    fake = FakeBleClient()
    adapter = BleAdapter(timeout=2, allowlist=["181a"], client_factory=lambda addr: fake)
    device = _device(
        kind="plug",
        capabilities=["on_off", "brightness"],
        config={
            "service_uuid": "181a",
            "state_char_uuid": "2a6e",
            "command_char_uuid": "2a6f",
            "command_payloads": {
                "on": "01",
                "off": "00",
                "brightness": "{value:02x}",
            },
        },
    )
    asyncio.run(adapter.execute(device, "on"))
    assert fake.calls[-1] == ("write", COMMAND_CHAR, b"\x01", True)
    asyncio.run(adapter.execute(device, "brightness", 42))
    assert fake.calls[-1] == ("write", COMMAND_CHAR, b"\x2a", True)

    device.config["write_response"] = False
    asyncio.run(adapter.execute(device, "off"))
    assert fake.calls[-1] == ("write", COMMAND_CHAR, b"\x00", False)

    with pytest.raises(AdapterError, match="command_payloads"):
        asyncio.run(adapter.execute(device, "toggle"))
    no_char = _device(config={"service_uuid": "181a", "state_char_uuid": "2a6e"})
    with pytest.raises(AdapterError, match="command_char_uuid"):
        asyncio.run(adapter.execute(no_char, "on"))


def test_ble_adapter_reports_backend_error():
    fake = FakeBleClient(data=RuntimeError("sem conexão"))
    adapter = BleAdapter(timeout=2, allowlist=["181a"], client_factory=lambda addr: fake)
    with pytest.raises(AdapterError, match="não consegui ler o BLE"):
        asyncio.run(adapter.status(_device()))


def test_home_service_ble_sensor_status(tmp_path):
    fake = FakeBleClient(struct.pack("<h", 2250))
    adapter = BleAdapter(timeout=2, allowlist=["181a"], client_factory=lambda addr: fake)
    settings = Settings()
    service = HomeService(
        settings,
        registry=Registry(tmp_path / "home.db"),
        ble_adapter=adapter,
    )
    assert service.set_ble_allowlist(["181a"]) == [SERVICE_UUID]
    assert settings.home.ble_allowlist == [SERVICE_UUID]
    device = service.registry.add_device(
        name="Sensor Sala",
        room="Sala",
        kind="sensor",
        adapter="ble",
        address="AA:BB:CC:DD:EE:FF",
        capabilities=["status"],
        config={
            "service_uuid": "181a",
            "state_char_uuid": "2a6e",
            "value_type": "int16le",
            "scale": 0.01,
            "state_key": "temperature",
        },
        aliases=["sensor da sala", "temperatura da sala"],
    )
    result = asyncio.run(service.handle("como está o sensor da sala?"))
    assert result is not None
    assert "22.5" in result.reply
    stored = service.registry.get_device(device.id)
    assert stored is not None
    assert stored.state["temperature"] == 22.5
    snapshot = service.snapshot()
    assert snapshot["ble"]["allowlist"] == [SERVICE_UUID]
    assert snapshot["ble"]["available"] is True
    with pytest.raises(ValueError):
        service.set_ble_allowlist(["uuid-invalido"])


def test_save_home_ble_allowlist(monkeypatch, tmp_path):
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(
        json.dumps({"home": {"enabled": True}, "llm": {"model": "teste"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config_module, "SETTINGS_FILE", settings_file)
    settings = Settings()
    cleaned = settings.save_home_ble_allowlist([SERVICE_UUID])
    data = json.loads(settings_file.read_text(encoding="utf-8"))
    assert cleaned == [SERVICE_UUID]
    assert data["home"]["ble_allowlist"] == [SERVICE_UUID]
    assert data["home"]["enabled"] is True
    assert data["llm"]["model"] == "teste"
    assert settings.home.ble_allowlist == [SERVICE_UUID]


def test_discover_ble_filters_allowlist_and_uses_bleak(monkeypatch):
    seen = {}

    class FakeScanner:
        @staticmethod
        async def discover(timeout=5.0, *, return_adv=False, service_uuids=None):
            seen.update(
                timeout=timeout,
                return_adv=return_adv,
                service_uuids=list(service_uuids or []),
            )
            return {
                "AA:BB:CC:DD:EE:FF": (
                    SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name="Sensor BLE"),
                    SimpleNamespace(
                        service_uuids=[SERVICE_UUID, "0000ffe0-0000-1000-8000-00805f9b34fb"],
                        local_name="Sensor BLE",
                        rssi=-55,
                    ),
                ),
                "11:22:33:44:55:66": (
                    SimpleNamespace(address="11:22:33:44:55:66", name="Outro"),
                    SimpleNamespace(
                        service_uuids=["0000ffe0-0000-1000-8000-00805f9b34fb"],
                        local_name="Outro",
                        rssi=-70,
                    ),
                ),
            }

    monkeypatch.setitem(sys.modules, "bleak", SimpleNamespace(BleakScanner=FakeScanner))
    devices, warnings = discovery.discover_ble(timeout=1.5, allowlist=["181a"])
    assert warnings == []
    assert len(devices) == 1
    found = devices[0]
    assert found["type"] == "ble"
    assert found["adapter"] == "ble"
    assert found["name"] == "Sensor BLE"
    assert found["address"] == "AA:BB:CC:DD:EE:FF"
    assert found["config"] == {"service_uuid": SERVICE_UUID}
    assert found["allowed_uuids"] == [SERVICE_UUID]
    assert found["requires_config"] is True
    assert seen["return_adv"] is True
    assert seen["service_uuids"] == [SERVICE_UUID]
    assert seen["timeout"] == 1.5

    without, empty_warnings = discovery.discover_ble(timeout=1.5, allowlist=[])
    assert without == []
    assert empty_warnings == []


def test_discover_ble_warns_when_bleak_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "bleak", None)
    devices, warnings = discovery.discover_ble(timeout=1.0, allowlist=["181a"])
    assert devices == []
    assert warnings and "requirements-ble.txt" in warnings[0]
