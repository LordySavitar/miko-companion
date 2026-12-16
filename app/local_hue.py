"""Ponte local compatível com Philips Hue para o Echo/Alexa controlar a casa.

O Echo não tem API local para falar/executar rotinas, mas descobre pontes Hue na
rede local por SSDP e as controla por HTTP. Esta ponte expõe **somente** os
aparelhos escolhidos em ``alexa.local_expose`` (luzes/tomadas com liga/desliga,
nunca fechaduras) e aceita apenas ``on`` e ``bri`` (brilho 0–254) de clientes
da rede privada. Nada aqui usa conta Amazon, tokens ou nuvem.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import inspect
import ipaddress
import json
import logging
import re
import secrets
import socket
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit
from xml.sax.saxutils import escape as xml_escape

log = logging.getLogger("miko.alexa.hue")

HUE_USERNAME = "miko"
BROADCAST_ADDR = "239.255.255.250"
BROADCAST_PORT = 1900
MAX_BODY_BYTES = 65536
BRIDGE_NAME = "Miko Casa"
_BRIDGE_ID_RE = re.compile(r"^[0-9a-f]{16}$")


def detect_lan_ip() -> str:
    """Descobre o IP local usado na LAN (sem enviar pacotes)."""
    ip = ""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.2)
            sock.connect(("10.255.255.255", 1))
            ip = sock.getsockname()[0]
    except OSError:
        ip = ""
    if ip and not ip.startswith(("127.", "169.254.", "0.")):
        return ip
    try:
        ip = socket.gethostbyname(socket.gethostname())
    except OSError:
        ip = ""
    if ip and not ip.startswith(("127.", "169.254.", "0.")):
        return ip
    return "127.0.0.1"


def is_local_client(host: str) -> bool:
    """Aceita só loopback ou faixas privadas/link-local da rede local."""
    cleaned = str(host or "").strip()
    if not cleaned:
        return False
    cleaned = cleaned.removeprefix("::ffff:")
    with contextlib.suppress(ValueError):
        address = ipaddress.ip_address(cleaned.split("%", 1)[0])
        return bool(address.is_loopback or address.is_private or address.is_link_local)
    return False


def device_is_dimmable(device: Any) -> bool:
    return "brightness" in set(getattr(device, "capabilities", None) or [])


def eligible_home_device(device: Any) -> bool:
    """Só luzes/tomadas não críticas com liga/desliga podem ser expostas."""
    if getattr(device, "critical", False):
        return False
    kind = str(getattr(device, "kind", "") or "").strip().lower()
    if kind in ("lock", "garage", "sensor", "tv"):
        return False
    capabilities = set(getattr(device, "capabilities", None) or [])
    return "on_off" in capabilities or kind in ("light", "plug", "heater", "switch")


def _bridge_uuid(serial: str) -> str:
    return f"2f402f80-da50-11e1-9b23-{serial[-12:].lower()}"


def _load_bridge_id(data_dir: Path) -> str:
    path = Path(data_dir) / "hue_bridge.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        value = str(data.get("bridge_id") or "").strip().lower()
        if _BRIDGE_ID_RE.match(value):
            return value
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    value = "001788fffe" + secrets.token_hex(3)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"bridge_id": value}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError:
        log.debug("hue: não consegui persistir o bridge_id em %s", path)
    return value


def build_ssdp_response(
    request_text: str, advertise_ip: str, port: int, serial: str
) -> bytes | None:
    """Monta a resposta SSDP de M-SEARCH fingindo uma ponte Hue."""
    if "M-SEARCH" not in (request_text or ""):
        return None
    uuid = _bridge_uuid(serial)
    if "upnp:rootdevice" in request_text:
        search_target = "upnp:rootdevice"
        usn = f"uuid:{uuid}::upnp:rootdevice"
    else:
        search_target = "urn:schemas-upnp-org:device:Basic:1"
        usn = f"uuid:{uuid}"
    response = (
        "HTTP/1.1 200 OK\r\n"
        "CACHE-CONTROL: max-age=60\r\n"
        "EXT:\r\n"
        f"LOCATION: http://{advertise_ip}:{port}/description.xml\r\n"
        "SERVER: FreeRTOS/6.0.5, UPnP/1.0, IpBridge/1.16.0\r\n"
        f"hue-bridgeid: {serial.upper()}\r\n"
        f"ST: {search_target}\r\n"
        f"USN: {usn}\r\n"
        "\r\n"
    )
    return response.encode("utf-8")


def _hue_error(address: str, description: str, error_type: int = 7) -> dict[str, Any]:
    return {
        "error": {
            "type": error_type,
            "address": address,
            "description": description,
        }
    }


class _SSDPResponder(asyncio.DatagramProtocol):
    def __init__(self, advertise_ip: str, port: int, serial: str) -> None:
        self.advertise_ip = advertise_ip
        self.port = port
        self.serial = serial
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        response = build_ssdp_response(
            data.decode("utf-8", errors="ignore"),
            self.advertise_ip,
            self.port,
            self.serial,
        )
        if response and self.transport is not None:
            with contextlib.suppress(Exception):
                self.transport.sendto(response, addr)

    def error_received(self, exc: Exception) -> None:
        log.debug("hue: erro SSDP ignorado: %s", exc)

    def close(self) -> None:
        transport = self.transport
        self.transport = None
        if transport is not None:
            with contextlib.suppress(Exception):
                transport.close()


async def _start_ssdp(
    loop: asyncio.AbstractEventLoop, advertise_ip: str, port: int, serial: str
) -> _SSDPResponder:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setblocking(False)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            with contextlib.suppress(OSError):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("", BROADCAST_PORT))
        with contextlib.suppress(OSError):
            sock.setsockopt(
                socket.IPPROTO_IP,
                socket.IP_MULTICAST_IF,
                socket.inet_aton(advertise_ip),
            )
        try:
            membership = socket.inet_aton(BROADCAST_ADDR) + socket.inet_aton(advertise_ip)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, membership)
        except OSError:
            membership = socket.inet_aton(BROADCAST_ADDR) + socket.inet_aton("0.0.0.0")
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, membership)
        _transport, protocol = await loop.create_datagram_endpoint(
            lambda: _SSDPResponder(advertise_ip, port, serial),
            sock=sock,
        )
        return protocol
    except Exception:
        with contextlib.suppress(OSError):
            sock.close()
        raise


class _BridgeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler], bridge: Any
    ) -> None:
        super().__init__(address, handler)
        self.bridge = bridge


class LocalHueBridge:
    """Servidor HTTP (API Hue v1) + respondedor SSDP para o Echo local."""

    def __init__(
        self,
        *,
        home: Any = None,
        data_dir: Path,
        host: str = "0.0.0.0",
        port: int = 80,
        advertise_ip: str = "",
        expose_ids: list[str] | None = None,
        bridge_name: str = BRIDGE_NAME,
        action_callback: Callable[[str, str, Any], Any] | None = None,
        enable_ssdp: bool = True,
        timeout: float = 15.0,
    ) -> None:
        self.home = home
        self.data_dir = Path(data_dir)
        self.host = (host or "0.0.0.0").strip()
        self.port = int(port)
        self.advertise_ip = (advertise_ip or "").strip() or detect_lan_ip()
        self.bridge_name = (bridge_name or BRIDGE_NAME).strip()[:40]
        cleaned: list[str] = []
        for item in expose_ids or []:
            value = str(item or "").strip()
            if value and value not in cleaned:
                cleaned.append(value)
        self.expose_ids = cleaned
        self.action_callback = action_callback
        self.enable_ssdp = bool(enable_ssdp)
        self.timeout = max(3.0, float(timeout))
        self.bridge_id = _load_bridge_id(self.data_dir)
        self.serial = self.bridge_id.upper()
        self.uuid = _bridge_uuid(self.bridge_id)
        self.error = ""
        self.ssdp_error = ""
        self.running = False
        self._server: _BridgeHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ssdp_protocol: _SSDPResponder | None = None

    # ----------------------------------------------------------------- início/fim

    async def start(self) -> bool:
        if self.running:
            return True
        self._loop = asyncio.get_running_loop()
        self.error = ""
        self.ssdp_error = ""
        try:
            server = _BridgeHTTPServer((self.host, self.port), _HueRequestHandler, self)
        except OSError as exc:
            self.error = (
                f"não consegui abrir a porta {self.port} ({exc}). "
                "Em redes com Echo mais novo a ponte precisa da porta 80; "
                "verifique se outra aplicação usa a porta e libere no firewall."
            )
            log.warning("hue: %s", self.error)
            return False
        self.port = int(server.server_address[1])
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="miko-hue-http",
            daemon=True,
        )
        thread.start()
        self._server = server
        self._thread = thread
        self.running = True
        if self.enable_ssdp:
            try:
                protocol = await _start_ssdp(
                    self._loop, self.advertise_ip, self.port, self.bridge_id
                )
                self._ssdp_protocol = protocol
            except Exception as exc:  # noqa: BLE001 - SSDP é melhor esforço
                self.ssdp_error = str(exc) or type(exc).__name__
                log.warning("hue: SSDP indisponível: %s", self.ssdp_error)
        return True

    async def stop(self) -> None:
        protocol = self._ssdp_protocol
        self._ssdp_protocol = None
        if protocol is not None:
            with contextlib.suppress(Exception):
                protocol.close()
        server = self._server
        self._server = None
        if server is not None:
            await asyncio.to_thread(server.shutdown)
            with contextlib.suppress(Exception):
                server.server_close()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            with contextlib.suppress(Exception):
                await asyncio.to_thread(thread.join, 2.0)
        self.running = False
        self._loop = None

    # ------------------------------------------------------------------- estado

    def _all_devices(self) -> list[Any]:
        if self.home is None:
            return []
        try:
            if hasattr(self.home, "settings") and not getattr(self.home.settings, "enabled", True):
                return []
            return list(self.home.registry.list_devices())
        except Exception:  # noqa: BLE001 - leitura de estado é melhor esforço
            log.debug("hue: não consegui listar aparelhos da casa")
            return []

    def exposed_devices(self) -> list[tuple[str, Any]]:
        by_id = {device.id: device for device in self._all_devices()}
        entries: list[tuple[str, Any]] = []
        for index, device_id in enumerate(self.expose_ids, start=1):
            device = by_id.get(device_id)
            if device is None or not eligible_home_device(device):
                continue
            entries.append((str(index), device))
        return entries

    def light_entry(self, device: Any) -> dict[str, Any]:
        state = dict(getattr(device, "state", None) or {})
        dimmable = device_is_dimmable(device)
        on = bool(state.get("on", False))
        reachable = state.get("online") is not False
        hue_state: dict[str, Any] = {
            "on": on,
            "reachable": reachable,
            "mode": "homeautomation",
            "alert": "none",
        }
        if dimmable:
            if on:
                brightness = state.get("brightness")
                if isinstance(brightness, (int, float)) and not isinstance(brightness, bool):
                    bri = round(max(0, min(100, float(brightness))) * 254 / 100)
                else:
                    bri = 254
                bri = max(1, min(254, int(bri)))
            else:
                bri = 0
            hue_state["bri"] = bri
        return {
            "state": hue_state,
            "swversion": "1.0.0",
            "name": str(device.name or "Aparelho")[:64],
            "modelid": "MIKO-DIM" if dimmable else "MIKO-ONOFF",
            "manufacturername": "Miko",
            "productname": "Miko Hue light" if dimmable else "Miko smart plug",
            "type": "Dimmable light" if dimmable else "On/Off light",
            "uniqueid": hashlib.md5(
                f"{self.bridge_id}:{device.id}".encode()
            ).hexdigest(),
        }

    def lights_json(self) -> dict[str, Any]:
        return {
            light_id: self.light_entry(device)
            for light_id, device in self.exposed_devices()
        }

    def _find_light(self, light_id: str) -> tuple[str, Any] | None:
        for current_id, device in self.exposed_devices():
            if current_id == str(light_id):
                return current_id, device
        return None

    def config_json(self) -> dict[str, Any]:
        now = datetime.now().astimezone()
        timestamp = now.strftime("%Y-%m-%dT%H:%M:%S")
        mac = ":".join(
            self.serial[:12][index : index + 2] for index in range(0, 12, 2)
        )
        return {
            "name": self.bridge_name,
            "zigbeechannel": 25,
            "bridgeid": self.serial,
            "mac": mac,
            "dhcp": True,
            "ipaddress": f"{self.advertise_ip}:{self.port}",
            "netmask": "255.255.255.0",
            "gateway": "0.0.0.0",
            "proxyaddress": "",
            "proxyport": 0,
            "UTC": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S"),
            "localtime": timestamp,
            "timezone": now.strftime("%Z") or "local",
            "modelid": "BSB002",
            "datastoreversion": "70",
            "swversion": "1935144020",
            "apiversion": "1.16.0",
            "linkbutton": True,
            "portalservices": False,
            "portalconnection": "disconnected",
            "factorynew": False,
            "replacesbridgeid": None,
            "starterkitid": "",
            "whitelist": {
                HUE_USERNAME: {
                    "last use date": timestamp,
                    "create date": timestamp,
                    "name": "Miko",
                }
            },
        }

    def description_xml(self) -> str:
        friendly = xml_escape(f"{self.bridge_name} ({self.advertise_ip})")
        return (
            '<?xml version="1.0" encoding="UTF-8" ?>\n'
            '<root xmlns="urn:schemas-upnp-org:device-1-0">\n'
            "<specVersion>\n<major>1</major>\n<minor>0</minor>\n</specVersion>\n"
            f"<URLBase>http://{self.advertise_ip}:{self.port}/</URLBase>\n"
            "<device>\n"
            "<deviceType>urn:schemas-upnp-org:device:Basic:1</deviceType>\n"
            f"<friendlyName>{friendly}</friendlyName>\n"
            "<manufacturer>Royal Philips Electronics</manufacturer>\n"
            "<manufacturerURL>http://www.philips.com</manufacturerURL>\n"
            "<modelDescription>Philips hue Personal Wireless Lighting</modelDescription>\n"
            "<modelName>Philips hue bridge 2015</modelName>\n"
            "<modelNumber>BSB002</modelNumber>\n"
            "<modelURL>http://www.meethue.com</modelURL>\n"
            f"<serialNumber>{self.serial}</serialNumber>\n"
            f"<UDN>uuid:{self.uuid}</UDN>\n"
            "</device>\n"
            "</root>\n"
        )

    def status(self) -> dict[str, Any]:
        exposed = []
        for light_id, device in self.exposed_devices():
            exposed.append(
                {
                    "light_id": light_id,
                    "id": device.id,
                    "name": device.name,
                    "room": getattr(device, "room", ""),
                    "kind": getattr(device, "kind", ""),
                    "dimmable": device_is_dimmable(device),
                }
            )
        return {
            "running": self.running,
            "host": self.host,
            "port": self.port,
            "advertise_ip": self.advertise_ip,
            "url": f"http://{self.advertise_ip}:{self.port}",
            "bridge_id": self.serial,
            "bridge_name": self.bridge_name,
            "ssdp_active": self._ssdp_protocol is not None,
            "ssdp_error": self.ssdp_error,
            "error": self.error,
            "exposed": exposed,
        }

    # ------------------------------------------------------------------ comandos

    async def _resolve(self, value: Any) -> Any:
        if inspect.isawaitable(value):
            return await value
        return value

    def _run_action(self, device_id: str, action: str, value: Any) -> tuple[bool, str]:
        callback = self.action_callback
        if callback is None and self.home is not None:
            def callback(device: str, act: str, val: Any) -> Any:
                return self.home.action(device, act, val, confirmed=True)
        if callback is None:
            return False, "ponte local sem serviço da casa"
        try:
            result = callback(device_id, action, value)
            if inspect.isawaitable(result):
                loop = self._loop
                if loop is None or not loop.is_running():
                    return False, "servidor da Miko indisponível"
                future = asyncio.run_coroutine_threadsafe(self._resolve(result), loop)
                result = future.result(timeout=self.timeout)
        except Exception as exc:  # noqa: BLE001 - erro do aparelho vira resposta Hue
            return False, str(exc) or type(exc).__name__
        kind = str(getattr(result, "kind", "") or "").lower()
        if kind in ("error", "clarify", "confirm", "cancelled"):
            condition = getattr(result, "ok", None)
            if condition is False:
                return False, str(getattr(result, "reply", "") or "ação recusada")
        return True, str(getattr(result, "reply", "") or "")

    def set_light_state(
        self, light_id: str, body: Any
    ) -> tuple[int, list[dict[str, Any]]]:
        found = self._find_light(light_id)
        if found is None:
            return 404, [_hue_error(f"/lights/{light_id}", "light not found")]
        _light_id, device = found
        if not isinstance(body, dict):
            return 400, [_hue_error(f"/lights/{light_id}/state", "JSON precisa ser objeto")]
        address = f"/lights/{light_id}/state"

        on_value: bool | None = None
        if "on" in body:
            if not isinstance(body["on"], bool):
                return 400, [_hue_error(f"{address}/on", "on precisa ser booleano")]
            on_value = bool(body["on"])
        bri_value: int | None = None
        if "bri" in body:
            raw_bri = body["bri"]
            if isinstance(raw_bri, bool):
                return 400, [_hue_error(f"{address}/bri", "bri precisa ser número")]
            with contextlib.suppress(TypeError, ValueError):
                bri_value = max(0, min(254, int(float(raw_bri))))
            if bri_value is None:
                return 400, [_hue_error(f"{address}/bri", "bri precisa ser número")]

        dimmable = device_is_dimmable(device)
        actions: list[tuple[str, int | None]] = []
        if dimmable:
            if bri_value is not None:
                if on_value is False or bri_value == 0:
                    actions.append(("off", None))
                else:
                    actions.append(("on", None))
                    percent = max(1, min(100, round(bri_value * 100 / 254)))
                    actions.append(("brightness", percent))
            elif on_value is not None:
                actions.append(("on" if on_value else "off", None))
        else:
            if on_value is not None:
                actions.append(("on" if on_value else "off", None))
            elif bri_value is not None:
                actions.append(("on" if bri_value > 0 else "off", None))

        for action, value in actions:
            ok, message = self._run_action(device.id, action, value)
            if not ok:
                log.warning("hue: %s %s falhou: %s", device.name, action, message)
                return 200, [_hue_error(address, message or "ação falhou", 901)]

        response: list[dict[str, Any]] = []
        for key, value in body.items():
            if not isinstance(key, str):
                continue
            if key == "on" and on_value is not None:
                sent: Any = on_value
            elif key == "bri" and bri_value is not None:
                sent = bri_value
            else:
                sent = value
            response.append({"success": {f"{address}/{key}": sent}})
        if not response:
            response.append({"success": {address: "ok"}})
        return 200, response


class _HueRequestHandler(BaseHTTPRequestHandler):
    server_version = "MikoHue/1.0"
    protocol_version = "HTTP/1.1"

    @property
    def bridge(self) -> LocalHueBridge:
        return self.server.bridge  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        log.debug("hue http: " + fmt, *args)

    def _send(
        self, status: int, body: Any, content_type: str = "application/json"
    ) -> None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = bytes(body)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(data)

    def _read_json(self) -> Any:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError as exc:
            raise ValueError("Content-Length inválido") from exc
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValueError("corpo grande demais")
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("JSON inválido") from exc

    def _local_allowed(self) -> bool:
        if is_local_client(self.client_address[0]):
            return True
        self._send(
            403,
            [_hue_error("/", "apenas clientes da rede local", 1)],
        )
        return False

    def _parts(self) -> list[str]:
        path = unquote(urlsplit(self.path).path)
        return [part for part in path.split("/") if part]

    def do_GET(self) -> None:
        if not self._local_allowed():
            return
        parts = self._parts()
        bridge = self.bridge
        if parts == ["description.xml"]:
            self._send(200, bridge.description_xml(), "text/xml; charset=utf-8")
            return
        if not parts:
            self._send(200, {"bridge": bridge.bridge_name}, "application/json")
            return
        if parts[0] != "api":
            self._send(404, [_hue_error("/", "not found")])
            return
        if len(parts) == 1:
            self._send(
                200,
                [_hue_error("/", "unauthorized user", 1)],
            )
            return
        username = parts[1]
        if len(parts) == 2:
            if username != HUE_USERNAME:
                self._send(200, [_hue_error("/", "unauthorized user", 1)])
                return
            self._send(
                200,
                {
                    "lights": bridge.lights_json(),
                    "config": bridge.config_json(),
                    "groups": {},
                    "schedules": {},
                    "scenes": {},
                    "rules": {},
                    "sensors": {},
                },
            )
            return
        action = parts[2]
        if action == "config" and len(parts) == 3:
            self._send(200, bridge.config_json())
            return
        if action == "lights":
            if len(parts) == 3:
                self._send(200, bridge.lights_json())
                return
            if len(parts) == 4:
                found = bridge._find_light(parts[3])
                if found is None:
                    self._send(404, [_hue_error(f"/lights/{parts[3]}", "light not found")])
                    return
                self._send(200, bridge.light_entry(found[1]))
                return
        if action == "groups" and len(parts) == 3:
            self._send(200, {})
            return
        self._send(404, [_hue_error(urlsplit(self.path).path, "not found")])

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_POST(self) -> None:
        if not self._local_allowed():
            return
        parts = self._parts()
        if parts == ["api"]:
            try:
                body = self._read_json()
            except ValueError as exc:
                self._send(400, [_hue_error("/", str(exc))])
                return
            if not isinstance(body, dict) or not body.get("devicetype"):
                self._send(400, [_hue_error("/", "devicetype não informado")])
                return
            self._send(200, [{"success": {"username": HUE_USERNAME}}])
            return
        self._send(404, [_hue_error(urlsplit(self.path).path, "not found")])

    def do_PUT(self) -> None:
        if not self._local_allowed():
            return
        parts = self._parts()
        bridge = self.bridge
        if (
            len(parts) == 5
            and parts[0] == "api"
            and parts[1]
            and parts[2] == "lights"
            and parts[4] == "state"
        ):
            try:
                body = self._read_json()
            except ValueError as exc:
                self._send(400, [_hue_error(f"/lights/{parts[3]}/state", str(exc))])
                return
            status, response = bridge.set_light_state(parts[3], body)
            self._send(status, response)
            return
        if (
            len(parts) == 5
            and parts[0] == "api"
            and parts[1]
            and parts[2] == "groups"
            and parts[4] == "action"
        ):
            with contextlib.suppress(ValueError):
                self._read_json()
            self._send(
                200,
                [_hue_error(f"/groups/{parts[3]}/action/scene", "scene não suportada")],
            )
            return
        self._send(404, [_hue_error(urlsplit(self.path).path, "not found")])
