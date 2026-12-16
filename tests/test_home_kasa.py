import asyncio
import sys
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.home import AdapterError, HomeService, KasaAdapter, Registry, discovery
from app.home.registry import Device


class FakeKasaClient:
    def __init__(self):
        self.calls = []
        self.state = {"on": False, "brightness": 80}

    async def status(self, device, host, username, password):
        self.calls.append(("status", device.id, host, username, password))
        return {"online": True, **self.state}

    async def execute(
        self, device, host, username, password, action, value=None
    ):
        self.calls.append(("execute", device.id, host, username, password, action, value))
        if action == "on":
            self.state["on"] = True
        elif action == "off":
            self.state["on"] = False
        elif action == "toggle":
            self.state["on"] = not self.state["on"]
        elif action == "brightness":
            self.state["brightness"] = int(value or 0)
            self.state["on"] = True


@pytest.mark.parametrize(
    "address",
    [
        "8.8.8.8",
        "kasa.local",
        "http://192.168.0.50",
        "192.168.0.50:80",
    ],
)
def test_kasa_adapter_blocks_public_domain_and_urls(address):
    adapter = KasaAdapter(timeout=1, client_factory=FakeKasaClient)
    device = Device(
        id="k1",
        name="Luz",
        kind="light",
        adapter="kasa",
        address=address,
        capabilities=["on_off"],
    )
    with pytest.raises(AdapterError):
        asyncio.run(adapter.status(device))


def test_kasa_adapter_allows_allowlist_when_private_disabled():
    fake = FakeKasaClient()
    adapter = KasaAdapter(
        timeout=1,
        allow_private=False,
        allowlist=["192.168.0.0/24"],
        client_factory=lambda: fake,
    )
    device = Device(
        id="k1",
        name="Luz",
        kind="light",
        adapter="kasa",
        address="192.168.0.50",
        capabilities=["on_off"],
    )
    state = asyncio.run(adapter.status(device))
    assert state["online"] is True


def test_kasa_adapter_status_actions_and_credentials(monkeypatch):
    fake = FakeKasaClient()
    monkeypatch.setenv("TEST_KASA_PW", "segredo")
    adapter = KasaAdapter(timeout=2, client_factory=lambda: fake)
    device = Device(
        id="k1",
        name="Luz Kasa",
        kind="light",
        adapter="kasa",
        address="kasa://192.168.0.60",
        capabilities=["on_off", "brightness"],
        config={"username": "user@example.com", "password_env": "TEST_KASA_PW"},
    )

    assert adapter.available() is True
    state = asyncio.run(adapter.status(device))
    assert state == {"online": True, "on": False, "brightness": 80}
    assert fake.calls[-1] == (
        "status",
        "k1",
        "192.168.0.60",
        "user@example.com",
        "segredo",
    )

    asyncio.run(adapter.execute(device, "on"))
    assert fake.state["on"] is True
    asyncio.run(adapter.execute(device, "brightness", 35))
    assert fake.state["brightness"] == 35
    asyncio.run(adapter.execute(device, "toggle"))
    assert fake.state["on"] is False
    with pytest.raises(AdapterError):
        asyncio.run(adapter.execute(device, "lock"))


def test_kasa_adapter_uses_environment_credentials(monkeypatch):
    fake = FakeKasaClient()
    monkeypatch.setenv("MIKO_KASA_USERNAME", "env@example.com")
    monkeypatch.setenv("MIKO_KASA_PASSWORD", "envpass")
    adapter = KasaAdapter(timeout=1, client_factory=lambda: fake)
    device = Device(
        id="k2",
        name="Tomada",
        kind="plug",
        adapter="tapo",
        address="192.168.0.61",
        capabilities=["on_off"],
    )
    asyncio.run(adapter.status(device))
    _, _, host, username, password = fake.calls[-1]
    assert host == "192.168.0.61"
    assert username == "env@example.com"
    assert password == "envpass"


def test_home_service_kasa_action_and_status(tmp_path):
    fake = FakeKasaClient()
    adapter = KasaAdapter(timeout=1.5, client_factory=lambda: fake)
    service = HomeService(
        Settings(),
        registry=Registry(tmp_path / "home.db"),
        kasa_adapter=adapter,
    )
    device = service.registry.add_device(
        name="Luz Kasa",
        room="Sala",
        kind="light",
        adapter="kasa",
        address="192.168.0.70",
        capabilities=["on_off", "brightness"],
    )

    result = asyncio.run(service.handle("acenda a luz kasa"))
    assert result is not None
    assert "acendi" in result.reply
    stored = service.registry.get_device(device.id)
    assert stored is not None
    assert stored.state["on"] is True
    assert service.snapshot()["kasa"]["available"] is True
    assert service.describe()["kasa"]["available"] is True
    assert service.audit(5)[0]["ok"] is True


def test_kasa_candidate_maps_types_and_rejects_public_ip():
    bulb = SimpleNamespace(
        alias="Luz do Quarto",
        model="L530E",
        device_type=SimpleNamespace(value="bulb", name="Bulb"),
        modules={"Light": object()},
        config=SimpleNamespace(
            connection_type=SimpleNamespace(
                device_family=SimpleNamespace(value="SMART.TAPOBULB")
            )
        ),
    )
    candidate = discovery._kasa_candidate("192.168.0.71", bulb)
    assert candidate is not None
    assert candidate["name"] == "Luz do Quarto"
    assert candidate["adapter"] == "kasa"
    assert candidate["kind"] == "light"
    assert candidate["capabilities"] == ["on_off", "brightness"]
    assert candidate["description"].startswith("Tapo")
    assert discovery._kasa_candidate("8.8.8.8", bulb) is None

    plug = SimpleNamespace(
        alias="",
        model="P110",
        device_type=SimpleNamespace(value="plug", name="Plug"),
        modules={},
        config=SimpleNamespace(
            connection_type=SimpleNamespace(
                device_family=SimpleNamespace(value="SMART.TAPOPLUG")
            )
        ),
    )
    candidate = discovery._kasa_candidate("192.168.0.72", plug)
    assert candidate is not None
    assert candidate["name"] == "Tapo P110 (192.168.0.72)"
    assert candidate["kind"] == "plug"
    assert candidate["capabilities"] == ["on_off"]


def test_discover_kasa_uses_env_credentials(monkeypatch):
    monkeypatch.setenv("MIKO_KASA_USERNAME", "user@example.com")
    monkeypatch.setenv("MIKO_KASA_PASSWORD", "pw")
    seen = {}

    class FakeDiscover:
        @staticmethod
        async def discover(**kwargs):
            seen.update(kwargs)
            return {
                "192.168.0.73": SimpleNamespace(
                    alias="Tomada",
                    model="P110",
                    device_type=SimpleNamespace(value="plug", name="Plug"),
                    modules={},
                    config=None,
                )
            }

    monkeypatch.setitem(sys.modules, "kasa", SimpleNamespace(Discover=FakeDiscover))
    devices, warnings = discovery.discover_kasa(timeout=1.2)
    assert warnings == []
    assert len(devices) == 1
    assert devices[0]["adapter"] == "kasa"
    assert devices[0]["kind"] == "plug"
    assert devices[0]["address"] == "192.168.0.73"
    assert seen["username"] == "user@example.com"
    assert seen["password"] == "pw"
    assert seen["discovery_timeout"] >= 1


def test_discover_merges_ssdp_mdns_and_kasa_sources(monkeypatch):
    monkeypatch.setattr(
        discovery,
        "discover_ssdp",
        lambda **kwargs: [
            {
                "name": "UPnP",
                "address": "http://192.168.0.80",
                "supported": True,
                "source": "ssdp",
            }
        ],
    )
    monkeypatch.setattr(
        discovery,
        "discover_mdns_brokers",
        lambda **kwargs: (
            [
                {
                    "name": "Broker",
                    "address": "mqtt://192.168.0.10:1883",
                    "source": "mdns",
                }
            ],
            [],
        ),
    )
    monkeypatch.setattr(
        discovery,
        "discover_kasa",
        lambda **kwargs: (
            [
                {
                    "name": "Luz Kasa",
                    "address": "192.168.0.81",
                    "supported": True,
                    "source": "kasa",
                }
            ],
            [],
        ),
    )
    result = discovery.discover(timeout=0.2)
    names = [item["name"] for item in result["devices"]]
    assert names == ["UPnP", "Luz Kasa"]
    assert result["brokers"][0]["name"] == "Broker"
    assert result["warnings"] == []
    assert result["message"].startswith("Encontrei 2 aparelho(s) e 1 broker(s)")
