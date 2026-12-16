r"""Broker MQTT local mínimo para testar a casa inteligente sem aparelho.

Implementa o básico do MQTT 3.1.1 (CONNECT/PUBLISH/SUBSCRIBE/PING/DISCONNECT)
com retenção simples e um aparelho simulado opcional em:

    miko/demo/set          -> ON, OFF, TOGGLE
    miko/demo/brightness   -> 0..100
    miko/demo/state        -> JSON {"state":"ON","brightness":80,"online":true}

Uso:
    python scripts/fake_mqtt_broker.py
    python scripts/fake_mqtt_broker.py --mdns   # anuncia _mqtt._tcp.local.
    python scripts/fake_mqtt_broker.py --no-simulate

Depois cadastre na Miko um aparelho com adaptador mqtt, endereço
``mqtt://127.0.0.1:1883`` e config ``{"state_topic":"miko/demo/state",
"command_topic":"miko/demo/set"}``. Requer paho-mqtt só no cliente da Miko;
este script usa apenas a biblioteca padrão.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import signal
import socket
import struct
import sys
import threading
from typing import Any

DEFAULT_TOPIC = "miko/demo/state"
DEFAULT_COMMAND_TOPIC = "miko/demo/set"
DEFAULT_BRIGHTNESS_TOPIC = "miko/demo/brightness"


def encode_remaining_length(length: int) -> bytes:
    out = bytearray()
    while True:
        byte = length % 128
        length //= 128
        if length:
            byte |= 0x80
        out.append(byte)
        if not length:
            return bytes(out)


def read_exact(sock: socket.socket, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("conexão encerrada")
        data.extend(chunk)
    return bytes(data)


def read_packet(sock: socket.socket) -> tuple[int, int, bytes]:
    first = read_exact(sock, 1)[0]
    multiplier = 1
    length = 0
    while True:
        byte = read_exact(sock, 1)[0]
        length += (byte & 0x7F) * multiplier
        if not byte & 0x80:
            break
        multiplier *= 128
        if multiplier > 128**3:
            raise ValueError("remaining length inválido")
    body = read_exact(sock, length) if length else b""
    return first >> 4, first & 0x0F, body


def topic_matches(pattern: str, topic: str) -> bool:
    if pattern == topic:
        return True
    p_parts = pattern.split("/")
    t_parts = topic.split("/")
    for index, part in enumerate(p_parts):
        if part == "#":
            return True
        if index >= len(t_parts) or (part != "+" and part != t_parts[index]):
            return False
    return len(p_parts) == len(t_parts)


class Client:
    def __init__(self, sock: socket.socket, address: tuple[str, int]) -> None:
        self.sock = sock
        self.address = address
        self.send_lock = threading.Lock()
        self.filters: dict[str, int] = {}

    def send(self, data: bytes) -> None:
        with self.send_lock:
            self.sock.sendall(data)


class FakeMqttBroker:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 1883,
        *,
        simulate: bool = True,
        quiet: bool = False,
    ) -> None:
        self.host = host
        self.port = port
        self.simulate = simulate
        self.quiet = quiet
        self.lock = threading.RLock()
        self.clients: set[Client] = set()
        self.retained: dict[str, bytes] = {}
        self.running = False
        self.server: socket.socket | None = None
        self.state = {"state": "OFF", "brightness": 100, "online": True}
        self._threads: list[threading.Thread] = []

    def log(self, message: str) -> None:
        if not self.quiet:
            print(f"[mqtt] {message}", flush=True)

    def start(self) -> None:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((self.host, self.port))
        server.listen(16)
        server.settimeout(0.5)
        self.server = server
        self.running = True
        self.log(f"broker em {self.host}:{self.port}")
        if self.simulate:
            self._publish(DEFAULT_TOPIC, self._state_payload(), retain=True)
            self.log(
                f"simulador: state={DEFAULT_TOPIC} command={DEFAULT_COMMAND_TOPIC}"
            )
        try:
            while self.running:
                try:
                    sock, address = server.accept()
                except TimeoutError:
                    continue
                except OSError:
                    break
                client = Client(sock, address)
                with self.lock:
                    self.clients.add(client)
                thread = threading.Thread(
                    target=self._serve_client, args=(client,), daemon=True
                )
                thread.start()
                self._threads.append(thread)
        finally:
            self.stop()

    def stop(self) -> None:
        self.running = False
        with self.lock:
            clients = list(self.clients)
            self.clients.clear()
        for client in clients:
            try:
                client.sock.close()
            except OSError:
                pass
        if self.server is not None:
            try:
                self.server.close()
            except OSError:
                pass
            self.server = None

    def _state_payload(self) -> bytes:
        return json.dumps(self.state, ensure_ascii=False).encode("utf-8")

    def _serve_client(self, client: Client) -> None:
        try:
            while self.running:
                packet_type, flags, body = read_packet(client.sock)
                if packet_type == 1:  # CONNECT
                    client.send(b"\x20\x02\x00\x00")
                elif packet_type == 3:  # PUBLISH
                    self._handle_publish(client, flags, body)
                elif packet_type == 8:  # SUBSCRIBE
                    self._handle_subscribe(client, body)
                elif packet_type == 10:  # UNSUBSCRIBE
                    self._handle_unsubscribe(client, body)
                elif packet_type == 12:  # PINGREQ
                    client.send(b"\xD0\x00")
                elif packet_type == 14:  # DISCONNECT
                    break
        except (ConnectionError, OSError, ValueError):
            pass
        finally:
            with self.lock:
                self.clients.discard(client)
            try:
                client.sock.close()
            except OSError:
                pass

    def _publish_packet(self, topic: str, payload: bytes, retain: bool = False) -> bytes:
        topic_bytes = topic.encode("utf-8")
        variable = struct.pack("!H", len(topic_bytes)) + topic_bytes + payload
        first = 0x30 | (0x01 if retain else 0x00)
        return bytes([first]) + encode_remaining_length(len(variable)) + variable

    def _publish(
        self, topic: str, payload: bytes, *, retain: bool = False, origin: Client | None = None
    ) -> None:
        with self.lock:
            if retain:
                if payload:
                    self.retained[topic] = payload
                else:
                    self.retained.pop(topic, None)
            targets = [
                client
                for client in self.clients
                if client is not origin
                and any(topic_matches(pattern, topic) for pattern in client.filters)
            ]
        packet = self._publish_packet(topic, payload, retain=False)
        for client in targets:
            try:
                client.send(packet)
            except OSError:
                pass

    def _handle_publish(self, client: Client, flags: int, body: bytes) -> None:
        qos = (flags >> 1) & 0x03
        retain = bool(flags & 0x01)
        if len(body) < 2:
            return
        topic_len = struct.unpack("!H", body[:2])[0]
        offset = 2 + topic_len
        topic = body[2:offset].decode("utf-8", "replace")
        packet_id = None
        if qos > 0:
            if len(body) < offset + 2:
                return
            packet_id = struct.unpack("!H", body[offset : offset + 2])[0]
            offset += 2
        payload = body[offset:]
        if qos == 1 and packet_id is not None:
            client.send(b"\x40\x02" + struct.pack("!H", packet_id))
        self._publish(topic, payload, retain=retain, origin=client)
        if self.simulate:
            self._simulate_command(topic, payload)

    def _simulate_command(self, topic: str, payload: bytes) -> None:
        text = payload.decode("utf-8", "replace").strip()
        if topic == DEFAULT_COMMAND_TOPIC:
            if text.upper() == "ON":
                self.state["state"] = "ON"
            elif text.upper() == "OFF":
                self.state["state"] = "OFF"
            elif text.upper() == "TOGGLE":
                self.state["state"] = "OFF" if self.state["state"] == "ON" else "ON"
            else:
                return
        elif topic == DEFAULT_BRIGHTNESS_TOPIC:
            try:
                level = max(0, min(100, int(text)))
            except ValueError:
                return
            self.state["brightness"] = level
            self.state["state"] = "ON"
        else:
            return
        self._publish(DEFAULT_TOPIC, self._state_payload(), retain=True)
        self.log(f"simulador: {topic} {text!r} -> {self.state['state']} {self.state['brightness']}%")

    def _handle_subscribe(self, client: Client, body: bytes) -> None:
        if len(body) < 2:
            return
        packet_id = body[:2]
        offset = 2
        granted: list[int] = []
        new_filters: list[tuple[str, int]] = []
        while offset < len(body):
            if offset + 2 > len(body):
                break
            topic_len = struct.unpack("!H", body[offset : offset + 2])[0]
            offset += 2
            if offset + topic_len + 1 > len(body):
                break
            pattern = body[offset : offset + topic_len].decode("utf-8", "replace")
            offset += topic_len
            requested = body[offset] & 0x03
            offset += 1
            with self.lock:
                client.filters[pattern] = min(requested, 1)
            granted.append(0)
            new_filters.append((pattern, min(requested, 1)))
        ack = b"\x90" + encode_remaining_length(2 + len(granted)) + packet_id
        ack += bytes(granted)
        client.send(ack)
        with self.lock:
            retained = list(self.retained.items())
        for pattern, _qos in new_filters:
            for topic, payload in retained:
                if topic_matches(pattern, topic):
                    try:
                        client.send(self._publish_packet(topic, payload, retain=True))
                    except OSError:
                        return

    def _handle_unsubscribe(self, client: Client, body: bytes) -> None:
        if len(body) < 2:
            return
        packet_id = body[:2]
        offset = 2
        while offset + 2 <= len(body):
            topic_len = struct.unpack("!H", body[offset : offset + 2])[0]
            offset += 2
            if offset + topic_len > len(body):
                break
            pattern = body[offset : offset + topic_len].decode("utf-8", "replace")
            offset += topic_len
            with self.lock:
                client.filters.pop(pattern, None)
        client.send(b"\xB0\x02" + packet_id)

    def register_mdns(self) -> Any:
        try:
            from zeroconf import ServiceInfo, Zeroconf
        except ImportError:
            self.log("zeroconf não instalado; mDNS não anunciado")
            return None
        try:
            address = "127.0.0.1" if self.host in ("0.0.0.0", "127.0.0.1") else self.host
            zc = Zeroconf()
            info = ServiceInfo(
                "_mqtt._tcp.local.",
                "miko-demo._mqtt._tcp.local.",
                addresses=[socket.inet_aton(address)],
                port=self.port,
                server="miko-demo.local.",
                properties={},
            )
            zc.register_service(info)
            self.log("mDNS: miko-demo._mqtt._tcp.local.")
            return zc
        except Exception as exc:  # noqa: BLE001 - mDNS é opcional
            self.log(f"mDNS falhou: {exc}")
            return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--no-simulate", action="store_true")
    parser.add_argument("--mdns", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    broker = FakeMqttBroker(
        host=args.host,
        port=args.port,
        simulate=not args.no_simulate,
        quiet=args.quiet,
    )
    stop = threading.Event()

    def handle_signal(_signum: int, _frame: Any) -> None:
        stop.set()
        broker.stop()

    signal.signal(signal.SIGINT, handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_signal)
    zc = broker.register_mdns() if args.mdns else None
    try:
        broker.start()
    finally:
        broker.stop()
        if zc is not None:
            with contextlib.suppress(Exception):
                zc.close()
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        # Evita erro de encoding no console do Windows.
        with contextlib.suppress(Exception):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
