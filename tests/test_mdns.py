import sys
from types import SimpleNamespace

from app.mdns import MdnsAdvertiser


class FakeZeroconf:
    def __init__(self):
        self.registered = []
        self.closed = False

    def register_service(self, info, **kwargs):
        self.registered.append(info)

    def unregister_service(self, info):
        self.registered.remove(info)

    def close(self):
        self.closed = True


class FakeServiceInfo:
    def __init__(self, type_, name, addresses=None, port=None, properties=None, server=None):
        self.type = type_
        self.name = name
        self.addresses = addresses
        self.port = port
        self.server = server


def test_mdns_registers_and_stops(monkeypatch):
    fake = FakeZeroconf()
    module = SimpleNamespace(
        Zeroconf=lambda **kwargs: fake, ServiceInfo=FakeServiceInfo
    )
    monkeypatch.setitem(sys.modules, "zeroconf", module)

    advertiser = MdnsAdvertiser(
        "miko.local", 8780, lambda: "192.168.0.50", interval=999
    )
    assert advertiser.start() is True
    assert advertiser.active is True
    assert advertiser.ip == "192.168.0.50"
    assert fake.registered[0].server == "miko.local."
    assert fake.registered[0].port == 8780

    advertiser.stop()
    assert advertiser.active is False
    assert fake.closed is True


def test_mdns_reports_missing_dependency(monkeypatch):
    monkeypatch.setitem(sys.modules, "zeroconf", None)
    advertiser = MdnsAdvertiser("miko.local", 8780, lambda: "192.168.0.50")
    assert advertiser.start() is False
    assert advertiser.active is False
    assert advertiser.error
