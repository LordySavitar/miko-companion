"""Descoberta local de dispositivos (SSDP/UPnP e brokers MQTT via mDNS).

Nada sai da rede local: o SSDP usa multicast/unicast na porta 1900 e o mDNS
usa ``zeroconf`` (opcional) para achar brokers ``_mqtt._tcp.local.``. Os
resultados são apenas candidatos; o usuário decide o que cadastrar no painel.
"""

from __future__ import annotations

import contextlib
import ipaddress
import logging
import socket
import time
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import urlsplit

import httpx

from .adapters.http import AdapterError, validate_local_url
from .registry import normalize

log = logging.getLogger("miko.home.discovery")

SSDP_ADDRESS = ("239.255.255.250", 1900)
SSDP_MX = 1
MAX_RESPONSE_BYTES = 200_000


def build_msearch(search_target: str, host_header: str) -> str:
    return (
        "M-SEARCH * HTTP/1.1\r\n"
        f"HOST: {host_header}\r\n"
        'MAN: "ssdp:discover"\r\n'
        f"MX: {SSDP_MX}\r\n"
        f"ST: {search_target}\r\n"
        "USER-AGENT: Miko/1.0 UPnP/1.1\r\n\r\n"
    )


def parse_ssdp_response(data: bytes | str) -> dict[str, str] | None:
    """Interpreta uma resposta HTTP/1.1 200 do SSDP."""
    text = (
        data.decode("utf-8", "replace")
        if isinstance(data, (bytes, bytearray))
        else str(data or "")
    )
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not lines[0].upper().startswith("HTTP/1.1 200"):
        return None
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        headers[key.strip().lower()] = value.strip()
    if not headers.get("location") and not headers.get("st"):
        return None
    return headers


def _local_ip_allowed(
    host: str,
    allowlist: list[str] | None = None,
    allow_private: bool = True,
) -> bool:
    clean = (host or "").strip().strip("[]").lower()
    if not clean:
        return False
    if clean == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(clean)
    except ValueError:
        return False
    if ip.is_loopback:
        return True
    if allow_private and (ip.is_private or ip.is_link_local):
        return True
    for item in allowlist or []:
        try:
            network = ipaddress.ip_network(item, strict=False)
        except ValueError:
            continue
        if ip in network:
            return True
    return False


def _xml_text(root: ET.Element, name: str) -> str:
    for element in root.iter():
        local = element.tag.rsplit("}", 1)[-1].lower()
        if local == name and element.text and element.text.strip():
            return element.text.strip()
    return ""


def _suggest_from_upnp(
    candidate: dict[str, Any],
    *,
    friendly: str,
    manufacturer: str,
    model: str,
    server: str,
    st: str,
) -> None:
    haystack = f"{friendly} {manufacturer} {model} {server} {st}".lower()
    candidate["name"] = (
        friendly
        or model
        or server.split("/")[0].strip()
        or "Dispositivo UPnP"
    )[:80]
    candidate["description"] = " · ".join(
        part for part in (manufacturer, model) if part
    )[:160]
    if "shelly" in haystack:
        is_light = any(
            word in haystack for word in ("light", "bulb", "dimmer", "rgb", "luz")
        )
        candidate.update(
            {
                "adapter": "shelly",
                "kind": "light" if is_light else "plug",
                "capabilities": ["on_off"] + (["brightness"] if is_light else []),
                "supported": True,
            }
        )
        return
    if "tasmota" in haystack or "sonoff" in haystack:
        is_light = any(word in haystack for word in ("light", "dimmer", "luz"))
        candidate.update(
            {
                "adapter": "tasmota",
                "kind": "light" if is_light else "plug",
                "capabilities": ["on_off"] + (["brightness"] if is_light else []),
                "supported": True,
            }
        )
        return
    candidate.update(
        {
            "adapter": "http",
            "kind": "generic",
            "capabilities": ["on_off"],
            "supported": False,
        }
    )


def _candidate_from_ssdp(
    headers: dict[str, str], source_ip: str
) -> dict[str, Any]:
    location = headers.get("location", "").strip()
    parts = urlsplit(location) if location else None
    host = (parts.hostname if parts and parts.hostname else "") or source_ip
    port = parts.port if parts else None
    scheme = parts.scheme if parts and parts.scheme else "http"
    if not host:
        host = source_ip
    base = f"{scheme}://{host}" + (f":{port}" if port else "")
    candidate: dict[str, Any] = {
        "type": "upnp",
        "source": "ssdp",
        "name": "Dispositivo UPnP",
        "description": "",
        "address": base,
        "host": host,
        "port": port,
        "location": location,
        "server": headers.get("server", "").strip(),
        "st": headers.get("st", "").strip(),
        "usn": headers.get("usn", "").strip(),
        "adapter": "http",
        "kind": "generic",
        "capabilities": ["on_off"],
        "config": {},
        "supported": False,
        "already_known": False,
    }
    _suggest_from_upnp(
        candidate,
        friendly="",
        manufacturer="",
        model="",
        server=str(candidate.get("server") or ""),
        st=str(candidate.get("st") or ""),
    )
    return candidate


def _enrich_upnp(
    candidate: dict[str, Any],
    *,
    timeout: float,
    allowlist: list[str] | None,
    allow_private: bool,
) -> dict[str, Any]:
    location = str(candidate.get("location") or "").strip()
    if not location:
        return candidate
    try:
        validate_local_url(location, allowlist, allow_private)
    except AdapterError as exc:
        candidate["warning"] = str(exc)
        return candidate
    try:
        with httpx.Client(
            timeout=max(0.5, min(timeout, 2.5)), follow_redirects=False
        ) as client:
            response = client.get(location)
            response.raise_for_status()
            content = response.content
    except Exception as exc:  # noqa: BLE001 - descrição UPnP é melhor esforço
        candidate["warning"] = f"descrição UPnP indisponível: {exc}"
        return candidate
    if len(content) > MAX_RESPONSE_BYTES:
        candidate["warning"] = "descrição UPnP grande demais; ignorada"
        return candidate
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        candidate["warning"] = f"XML UPnP inválido: {exc}"
        return candidate
    friendly = _xml_text(root, "friendlyname")
    manufacturer = _xml_text(root, "manufacturer")
    model = _xml_text(root, "modelname")
    server = str(candidate.get("server") or "")
    st = str(candidate.get("st") or "")
    _suggest_from_upnp(
        candidate,
        friendly=friendly,
        manufacturer=manufacturer,
        model=model,
        server=server,
        st=st,
    )
    if friendly:
        candidate["name"] = friendly[:80]
    return candidate


def discover_ssdp(
    timeout: float = 2.0,
    *,
    target: tuple[str, int] | None = None,
    resolve: bool = True,
    allowlist: list[str] | None = None,
    allow_private: bool = True,
) -> list[dict[str, Any]]:
    """Procura dispositivos UPnP via SSDP na rede local."""
    address = target or SSDP_ADDRESS
    host_header = f"{address[0]}:{address[1]}"
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        with contextlib.suppress(AttributeError, OSError):
            sock.ioctl(socket.SIO_UDP_CONNRESET, False)
        sock.bind(("", 0))
        sock.settimeout(0.25)
        for search_target in ("ssdp:all", "urn:schemas-upnp-org:device:Basic:1"):
            message = build_msearch(search_target, host_header).encode("utf-8")
            with contextlib.suppress(OSError):
                sock.sendto(message, address)
        deadline = time.monotonic() + max(0.2, float(timeout))
        responses: dict[str, tuple[dict[str, str], str]] = {}
        while time.monotonic() < deadline:
            try:
                data, source = sock.recvfrom(65535)
            except TimeoutError:
                continue
            except OSError:
                break
            headers = parse_ssdp_response(data)
            if not headers:
                continue
            key = (
                headers.get("usn")
                or headers.get("location")
                or f"{source[0]}:{source[1]}"
            )
            if key not in responses:
                responses[key] = (headers, source[0])
    finally:
        sock.close()

    candidates: list[dict[str, Any]] = []
    seen_addresses: set[str] = set()
    for headers, source_ip in responses.values():
        candidate = _candidate_from_ssdp(headers, source_ip)
        if resolve:
            candidate = _enrich_upnp(
                candidate,
                timeout=timeout,
                allowlist=allowlist,
                allow_private=allow_private,
            )
        address_key = str(candidate.get("address") or "").lower().rstrip("/")
        if address_key and address_key in seen_addresses:
            continue
        if address_key:
            seen_addresses.add(address_key)
        candidates.append(candidate)
    return candidates[:30]


def _mdns_broker(
    name: str,
    host: str,
    port: int,
) -> dict[str, Any]:
    clean = (name or "").strip().removesuffix("._mqtt._tcp.local.").removesuffix(".")
    return {
        "type": "mqtt_broker",
        "source": "mdns",
        "name": clean or host,
        "host": host,
        "port": int(port),
        "address": f"mqtt://{host}:{int(port)}",
        "adapter": "mqtt",
        "kind": "broker",
        "capabilities": [],
        "config": {},
        "supported": True,
        "already_known": False,
        "description": "Broker MQTT anunciado via mDNS",
    }


def discover_mdns_brokers(
    timeout: float = 1.5,
    *,
    allowlist: list[str] | None = None,
    allow_private: bool = True,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Procura brokers ``_mqtt._tcp.local.`` com zeroconf (se instalado)."""
    try:
        from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
    except ImportError:
        return [], [
            (
                "mDNS indisponível: instale zeroconf (requirements-network.txt) "
                "para descobrir brokers MQTT automaticamente"
            )
        ]

    found: list[Any] = []

    class _Listener(ServiceListener):
        def add_service(self, zc: Any, type_: str, name: str) -> None:
            info = zc.get_service_info(type_, name, timeout=1000)
            if info is not None:
                found.append(info)

        def update_service(self, zc: Any, type_: str, name: str) -> None:
            self.add_service(zc, type_, name)

        def remove_service(self, zc: Any, type_: str, name: str) -> None:
            return None

    zc: Any = None
    browser: Any = None
    try:
        zc = Zeroconf()
        browser = ServiceBrowser(zc, "_mqtt._tcp.local.", _Listener())
        time.sleep(max(0.2, float(timeout)))
    except Exception as exc:  # noqa: BLE001 - mDNS é opcional/melhor esforço
        return [], [f"mDNS falhou: {exc}"]
    finally:
        if browser is not None:
            with contextlib.suppress(Exception):
                browser.cancel()
        if zc is not None:
            with contextlib.suppress(Exception):
                zc.close()

    brokers: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for info in found:
        port = int(getattr(info, "port", 0) or 0)
        if not 1 <= port <= 65535:
            continue
        addresses: list[str] = []
        with contextlib.suppress(Exception):
            addresses = list(info.parsed_addresses() or [])
        if not addresses:
            for raw in getattr(info, "addresses", []) or []:
                if isinstance(raw, (bytes, bytearray)) and len(raw) == 4:
                    addresses.append(socket.inet_ntoa(raw))
        name = str(getattr(info, "name", "") or getattr(info, "server", "") or "")
        for host in addresses:
            if not _local_ip_allowed(host, allowlist, allow_private):
                continue
            key = (host, port)
            if key in seen:
                continue
            seen.add(key)
            brokers.append(_mdns_broker(name, host, port))
    return brokers, []


def discover(
    timeout: float = 2.0,
    *,
    allowlist: list[str] | None = None,
    allow_private: bool = True,
) -> dict[str, Any]:
    """Executa a descoberta local completa (SSDP + mDNS)."""
    warnings: list[str] = []
    devices: list[dict[str, Any]] = []
    brokers: list[dict[str, Any]] = []
    try:
        devices = discover_ssdp(
            timeout=timeout,
            allowlist=allowlist,
            allow_private=allow_private,
        )
    except Exception as exc:  # noqa: BLE001 - descoberta é melhor esforço
        warnings.append(f"SSDP falhou: {exc}")
    try:
        mdns_timeout = min(max(0.5, float(timeout)), 2.0)
        brokers, mdns_warnings = discover_mdns_brokers(
            timeout=mdns_timeout,
            allowlist=allowlist,
            allow_private=allow_private,
        )
        warnings.extend(mdns_warnings)
    except Exception as exc:  # noqa: BLE001 - descoberta é melhor esforço
        warnings.append(f"mDNS falhou: {exc}")
    return {
        "supported": True,
        "devices": devices,
        "brokers": brokers,
        "warnings": warnings,
        "message": (
            f"Encontrei {len(devices)} dispositivo(s) UPnP e "
            f"{len(brokers)} broker(s) MQTT."
            if devices or brokers
            else "Nenhum dispositivo UPnP nem broker MQTT encontrado na rede local."
        ),
    }


def mark_known(
    result: dict[str, Any], devices: list[Any]
) -> dict[str, Any]:
    """Marca candidatos que já existem no registro (endereço ou nome)."""
    addresses = {
        str(getattr(device, "address", "") or "").lower().rstrip("/")
        for device in devices
        if getattr(device, "address", "")
    }
    names = {normalize(str(getattr(device, "name", "") or "")) for device in devices}
    for item in [*result.get("devices", []), *result.get("brokers", [])]:
        address = str(item.get("address") or "").lower().rstrip("/")
        name = normalize(str(item.get("name") or ""))
        item["already_known"] = bool(
            (address and address in addresses) or (name and name in names)
        )
    return result
