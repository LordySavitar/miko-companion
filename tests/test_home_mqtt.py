import asyncio
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.config import Settings
from app.home import AdapterError, HomeService, MqttAdapter, Registry, discovery
from app.home.adapters.mqtt import parse_mqtt_state, topic_matches
from app.home.registry import Device


class FakePublishInfo:
    rc = 0

    def wait_for_publish(self, timeout=None):
        return True


class FakeMqttClient:
    def __init__(self, retained=None):
        self.retained = dict(retained or {})
        self.connected = False
        self.on_connect = None
        self.on_message = None
        self.on_disconnect = None
        self.published = []
        self.subscribed = []
        self.host = ""
        self.port = 0

    def connect(self, host, port, keepalive=30):
        self.host = host
        self.port = port
        self.connected = True
        if self.on_connect is not None:
            self.on_connect(0)

    def loop_start(self):
        return None

    def loop_stop(self):
        return None

    def disconnect(self):
        self.connected = False

    def is_connected(self):
        return self.connected

    def subscribe(self, topic, qos=0):
        self.subscribed.append((topic, qos))
        if topic in self.retained and self.on_message is not None:
            self.on_message(topic, self.retained[topic])
        return 0, len(self.subscribed)

    def publish(self, topic, payload, qos=0):
        self.published.append((topic, payload, qos))
        return FakePublishInfo()


def _device(**overrides):
    base = {
        "id": "mqtt1",
        "name": "Tomada MQTT",
        "room": "Cozinha",
        "kind": "plug",
        "adapter": "mqtt",
        "address": "mqtt://127.0.0.1:1883",
        "capabilities": ["on_off", "brightness"],
        "config": {
            "state_topic": "miko/demo/state",
            "command_topic": "miko/demo/set",
            "brightness_topic": "miko/demo/brightness",
        },
    }
    base.update(overrides)
    return Device(**base)


def _service(tmp_path, adapter):
    registry = Registry(tmp_path / "home.db")
    return HomeService(
        Settings(),
        registry=registry,
        mqtt_adapter=adapter,
    )


def test_mqtt_state_parser_and_topic_matching():
    device = _device(
        config={
            "state_topic": "miko/demo/state",
            "state_on": "LIGADO",
            "state_off": "DESLIGADO",
        }
    )
    assert parse_mqtt_state(device, "LIGADO") == {"on": True}
    assert parse_mqtt_state(device, "DESLIGADO") == {"on": False}
    assert parse_mqtt_state(device, "") == {}
    assert parse_mqtt_state(
        device, '{"state":"ON","brightness":73,"temperature":23.5}'
    ) == {"on": True, "brightness": 73, "temperature": 23.5}

    mapped = _device(
        config={
            "state_topic": "x",
            "state_map": {
                "on": "power",
                "brightness": "dimmer",
                "temperature": "temp",
            },
        }
    )
    assert parse_mqtt_state(
        mapped, '{"power":"ON","dimmer":40,"temp":23.5}'
    ) == {"on": True, "brightness": 40, "temperature": 23.5}

    assert topic_matches("miko/+/state", "miko/sala/state") is True
    assert topic_matches("miko/#", "miko/sala/state") is True
    assert topic_matches("miko/+/state", "miko/sala/extra") is False


def test_mqtt_adapter_blocks_non_local_and_credentials_in_url():
    adapter = MqttAdapter(timeout=1, client_factory=lambda client_id: FakeMqttClient())
    public = _device(address="mqtt://8.8.8.8:1883")
    with pytest.raises(AdapterError):
        asyncio.run(adapter.status(public))
    domain = _device(address="mqtt://broker.local:1883")
    with pytest.raises(AdapterError):
        asyncio.run(adapter.status(domain))
    credentials = _device(address="mqtt://user:pass@127.0.0.1:1883")
    with pytest.raises(AdapterError):
        asyncio.run(adapter.status(credentials))


def test_mqtt_adapter_status_commands_and_templates():
    clients = []

    def factory(client_id):
        client = FakeMqttClient(
            retained={"miko/demo/state": b'{"state":"OFF","brightness":100}'}
        )
        clients.append(client)
        return client

    adapter = MqttAdapter(
        timeout=1.5, client_factory=factory, state_wait=0.05
    )
    device = _device()
    state = asyncio.run(adapter.status(device))
    assert state == {"online": True, "on": False, "brightness": 100}
    assert clients[0].subscribed == [("miko/demo/state", 0)]
    assert adapter.latest_state(device.id) == {"on": False, "brightness": 100}

    asyncio.run(adapter.execute(device, "on"))
    assert clients[0].published[-1] == ("miko/demo/set", "ON", 0)
    asyncio.run(adapter.execute(device, "off"))
    assert clients[0].published[-1] == ("miko/demo/set", "OFF", 0)
    asyncio.run(adapter.execute(device, "brightness", 42))
    assert clients[0].published[-1] == ("miko/demo/brightness", "42", 0)

    custom = _device(
        config={
            "state_topic": "miko/demo/state",
            "command_topic": "miko/demo/set",
            "brightness_topic": "miko/demo/brightness",
            "brightness_payload": {"state": "ON", "brightness": "{value}"},
        }
    )
    asyncio.run(adapter.execute(custom, "brightness", 55))
    topic, payload, _qos = clients[0].published[-1]
    assert topic == "miko/demo/brightness"
    assert json.loads(payload) == {"state": "ON", "brightness": "55"}

    info = adapter.status_info()
    assert info["available"] is True
    assert info["brokers"][0]["connected"] is True
    assert info["brokers"][0]["devices"] == 1
    adapter.close()
    assert clients[0].connected is False


def test_home_service_mqtt_action_optimistic_and_cached_snapshot(tmp_path):
    client = FakeMqttClient()

    def factory(client_id):
        return client

    adapter = MqttAdapter(timeout=1.0, client_factory=factory, state_wait=0.01)
    service = _service(tmp_path, adapter)
    device = service.registry.add_device(
        name="Tomada MQTT",
        room="Cozinha",
        kind="plug",
        adapter="mqtt",
        address="mqtt://127.0.0.1:1883",
        capabilities=["on_off", "brightness"],
        config={
            "state_topic": "miko/demo/state",
            "command_topic": "miko/demo/set",
        },
    )

    result = asyncio.run(service.handle("acenda a tomada mqtt"))
    assert result is not None
    assert "liguei" in result.reply
    assert client.published[-1] == ("miko/demo/set", "ON", 0)
    stored = service.registry.get_device(device.id)
    assert stored is not None
    assert stored.state.get("on") is True
    audit = service.audit(5)
    assert audit[0]["ok"] is True
    assert audit[0]["action"] == "on"

    client.on_message("miko/demo/state", b'{"state":"ON","brightness":73}')
    snapshot = service.snapshot()
    item = next(entry for entry in snapshot["devices"] if entry["id"] == device.id)
    assert item["state"]["on"] is True
    assert item["state"]["brightness"] == 73
    assert snapshot["mqtt"]["available"] is True
    assert snapshot["mqtt"]["brokers"][0]["connected"] is True
    service.close()


def test_home_discover_marks_known_and_keeps_brokers(monkeypatch, tmp_path):
    adapter = MqttAdapter(timeout=1, client_factory=lambda client_id: FakeMqttClient())
    service = _service(tmp_path, adapter)
    service.registry.add_device(
        name="Luz da sala",
        room="Sala",
        kind="light",
        adapter="shelly",
        address="http://192.168.0.50",
    )

    def fake_discover(timeout, **kwargs):
        assert timeout > 0
        return {
            "supported": True,
            "devices": [
                {
                    "name": "Luz da sala",
                    "address": "http://192.168.0.50",
                    "adapter": "shelly",
                    "kind": "light",
                    "supported": True,
                },
                {
                    "name": "Shelly Novo",
                    "address": "http://192.168.0.51",
                    "adapter": "shelly",
                    "kind": "plug",
                    "supported": True,
                },
            ],
            "brokers": [
                {
                    "name": "mqtt-demo",
                    "address": "mqtt://192.168.0.10:1883",
                    "host": "192.168.0.10",
                    "port": 1883,
                    "source": "mdns",
                    "supported": True,
                }
            ],
            "warnings": ["aviso de teste"],
            "message": "Encontrei 2 dispositivo(s) UPnP e 1 broker(s) MQTT.",
        }

    monkeypatch.setattr(discovery, "discover", fake_discover)
    result = asyncio.run(service.discover())
    assert result["devices"][0]["already_known"] is True
    assert result["devices"][1]["already_known"] is False
    assert result["brokers"][0]["already_known"] is False
    assert result["warnings"] == ["aviso de teste"]
    assert isinstance(result["mqtt_available"], bool)
    service.close()


def test_discover_ssdp_parses_upnp_and_fetches_local_description():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            xml = (
                b'<?xml version="1.0"?>'
                b'<root xmlns="urn:schemas-upnp-org:device-1-0"><device>'
                b"<friendlyName>Shelly Luz Sala</friendlyName>"
                b"<manufacturer>Shelly</manufacturer>"
                b"<modelName>Shelly Dimmer</modelName>"
                b"<deviceType>urn:schemas-upnp-org:device:Basic:1</deviceType>"
                b"</device></root>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/xml")
            self.send_header("Content-Length", str(len(xml)))
            self.end_headers()
            self.wfile.write(xml)

        def log_message(self, *args):
            return None

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    http_port = httpd.server_port
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.bind(("127.0.0.1", 0))
    udp.settimeout(1.0)
    udp_port = udp.getsockname()[1]

    def reply_once():
        try:
            _data, address = udp.recvfrom(65535)
        except OSError:
            return
        location = f"http://127.0.0.1:{http_port}/description.xml"
        response = (
            "HTTP/1.1 200 OK\r\n"
            "CACHE-CONTROL: max-age=60\r\n"
            "ST: urn:schemas-upnp-org:device:Basic:1\r\n"
            "USN: uuid:test::urn:schemas-upnp-org:device:Basic:1\r\n"
            f"LOCATION: {location}\r\n"
            "SERVER: Shelly/1.0 UPnP/1.1\r\n\r\n"
        ).encode()
        udp.sendto(response, address)

    responder = threading.Thread(target=reply_once, daemon=True)
    responder.start()
    try:
        devices = discovery.discover_ssdp(
            timeout=0.6, target=("127.0.0.1", udp_port)
        )
    finally:
        udp.close()
        responder.join(timeout=1)
        httpd.shutdown()
        httpd.server_close()

    assert len(devices) == 1
    found = devices[0]
    assert found["name"] == "Shelly Luz Sala"
    assert found["adapter"] == "shelly"
    assert found["kind"] == "light"
    assert "brightness" in found["capabilities"]
    assert found["supported"] is True
    assert found["address"] == f"http://127.0.0.1:{http_port}"
    assert found["source"] == "ssdp"


def test_parse_ssdp_response_rejects_bad_and_reads_headers():
    assert discovery.parse_ssdp_response("not http") is None
    headers = discovery.parse_ssdp_response(
        "HTTP/1.1 200 OK\r\nLOCATION: http://192.168.0.2/desc.xml\r\n"
        "ST: ssdp:all\r\nSERVER: Test/1.0\r\n\r\n"
    )
    assert headers is not None
    assert headers["location"] == "http://192.168.0.2/desc.xml"
    assert headers["server"] == "Test/1.0"


def test_mdns_broker_candidate_fields():
    broker = discovery._mdns_broker("miko-demo._mqtt._tcp.local.", "127.0.0.1", 1883)
    assert broker["address"] == "mqtt://127.0.0.1:1883"
    assert broker["adapter"] == "mqtt"
    assert broker["source"] == "mdns"
    assert broker["supported"] is True
