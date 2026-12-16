"""Descoberta local de dispositivos (SSDP/UPnP e brokers MQTT via mDNS).

Nada sai da rede local: o SSDP usa multicast/unicast na porta 1900 e o mDNS
usa ``zeroconf`` (opcional) para achar brokers ``_mqtt._tcp.local.``. Os
resultados são apenas candidatos; o usuário decide o que cadastrar no painel.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import logging
import socket
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit

import httpx

from .adapters.ble import normalize_allowlist as normalize_ble_allowlist
from .adapters.ble import normalize_uuid as normalize_ble_uuid
from .adapters.http import AdapterError, validate_local_url
from .adapters.kasa import resolve_credentials as resolve_kasa_credentials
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


def _kasa_candidate(
    host: str,
    device: Any,
    *,
    allowlist: list[str] | None = None,
    allow_private: bool = True,
) -> dict[str, Any] | None:
    if not _local_ip_allowed(host, allowlist, allow_private):
        return None
    alias = str(getattr(device, "alias", "") or "").strip()
    model = str(getattr(device, "model", "") or "").strip()
    dtype = getattr(device, "device_type", None)
    dtype_value = str(getattr(dtype, "value", "") or dtype or "").lower()
    dtype_name = str(getattr(dtype, "name", "") or "").lower()
    modules = getattr(device, "modules", None) or {}
    keys = {str(key).lower() for key in modules}
    has_brightness = bool(keys & {"light", "brightness", "dimmer", "iotdimmer"})
    light_types = {"bulb", "lightstrip", "dimmer", "wallswitch"}
    plug_types = {"plug", "strip", "stripsocket"}
    if dtype_value in light_types or dtype_value.endswith("bulb"):
        kind = "light"
    elif dtype_value in plug_types or dtype_name in plug_types:
        kind = "plug"
    elif has_brightness and not any(
        word in dtype_value for word in ("plug", "strip", "socket")
    ):
        kind = "light"
    else:
        kind = "generic"
    supported = bool(
        dtype_value in light_types | plug_types
        or dtype_name in light_types | plug_types
        or keys & {"light", "brightness", "dimmer", "iotdimmer"}
    )
    capabilities = ["on_off"] + (
        ["brightness"] if kind == "light" and has_brightness else []
    )
    family = ""
    config = getattr(device, "config", None)
    try:
        family = str(config.connection_type.device_family.value)
    except Exception:  # noqa: BLE001 - metadado opcional
        family = ""
    brand = "Tapo" if "TAPO" in family.upper() else "Kasa"
    if alias:
        name = alias
    elif model:
        name = f"{brand} {model} ({host})"
    else:
        name = f"{brand} ({host})"
    description = " · ".join(part for part in (brand, model, dtype_value) if part)
    return {
        "type": "kasa",
        "source": "kasa",
        "name": name[:80],
        "description": description[:160],
        "address": host,
        "host": host,
        "adapter": "kasa",
        "kind": kind,
        "capabilities": capabilities,
        "config": {},
        "supported": supported,
        "already_known": False,
    }


def discover_kasa(
    timeout: float = 2.0,
    *,
    allowlist: list[str] | None = None,
    allow_private: bool = True,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Procura aparelhos Kasa/Tapo locais via python-kasa (opcional)."""
    try:
        from kasa import Discover
    except ImportError:
        return [], [
            (
                "Kasa/Tapo indisponível: instale python-kasa "
                "(requirements-kasa.txt) para descobrir esses aparelhos"
            )
        ]
    username, password = resolve_kasa_credentials()
    wait = max(1, min(4, round(float(timeout))))
    kwargs: dict[str, Any] = {
        "discovery_timeout": wait,
        "timeout": wait,
    }
    if username:
        kwargs["username"] = username
    if password:
        kwargs["password"] = password

    async def _run() -> dict[str, Any]:
        return await Discover.discover(**kwargs)

    try:
        found = asyncio.run(_run())
    except Exception as exc:  # noqa: BLE001 - descoberta é melhor esforço
        return [], [f"Kasa/Tapo falhou: {exc}"]
    devices: list[dict[str, Any]] = []
    for host, device in (found or {}).items():
        candidate = _kasa_candidate(
            str(host),
            device,
            allowlist=allowlist,
            allow_private=allow_private,
        )
        if candidate is not None:
            devices.append(candidate)
    return devices, []


def discover_ble(
    timeout: float = 2.0,
    *,
    allowlist: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Procura aparelhos BLE anunciando serviços da allowlist (bleak opcional)."""
    try:
        cleaned = normalize_ble_allowlist(allowlist or [])
    except ValueError as exc:
        return [], [f"allowlist BLE inválida: {exc}"]
    if not cleaned:
        return [], []
    try:
        from bleak import BleakScanner
    except ImportError:
        return [], [
            (
                "Bluetooth LE indisponível: instale bleak "
                "(requirements-ble.txt) para descobrir aparelhos BLE"
            )
        ]
    wait = max(1.0, min(5.0, float(timeout)))

    async def _run() -> Any:
        return await BleakScanner.discover(
            timeout=wait,
            return_adv=True,
            service_uuids=cleaned,
        )

    try:
        found = asyncio.run(_run())
    except Exception as exc:  # noqa: BLE001 - BLE é melhor esforço
        return [], [f"BLE falhou: {exc}"]
    if isinstance(found, dict):
        items = list(found.items())
    else:
        items = [
            (getattr(device, "address", ""), (device, None))
            for device in (found or [])
        ]
    candidates: list[dict[str, Any]] = []
    for key, item in items:
        try:
            device, adv = item
        except (TypeError, ValueError):
            continue
        address = str(getattr(device, "address", "") or key or "").strip()
        if not address:
            continue
        service_uuids: list[str] = []
        for raw in getattr(adv, "service_uuids", []) or []:
            with contextlib.suppress(ValueError):
                service_uuids.append(normalize_ble_uuid(raw))
        allowed = [item for item in service_uuids if item in cleaned]
        if not allowed:
            continue
        name = str(
            getattr(device, "name", "")
            or getattr(adv, "local_name", "")
            or f"BLE {address}"
        ).strip()[:80]
        candidates.append(
            {
                "type": "ble",
                "source": "ble",
                "name": name,
                "description": "BLE · " + ", ".join(item[:8] for item in allowed),
                "address": address,
                "host": address,
                "adapter": "ble",
                "kind": "sensor",
                "capabilities": ["status"],
                "config": {"service_uuid": allowed[0]},
                "service_uuids": service_uuids,
                "allowed_uuids": allowed,
                "rssi": getattr(adv, "rssi", None),
                "supported": True,
                "requires_config": True,
                "already_known": False,
            }
        )
    return candidates, []


def discover(
    timeout: float = 2.0,
    *,
    allowlist: list[str] | None = None,
    allow_private: bool = True,
    ble_allowlist: list[str] | None = None,
) -> dict[str, Any]:
    """Executa a descoberta local completa (SSDP + mDNS + Kasa/Tapo + BLE)."""
    warnings: list[str] = []
    devices: list[dict[str, Any]] = []
    brokers: list[dict[str, Any]] = []
    mdns_timeout = min(max(0.5, float(timeout)), 2.0)
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            "ssdp": executor.submit(
                discover_ssdp,
                timeout=timeout,
                allowlist=allowlist,
                allow_private=allow_private,
            ),
            "mdns": executor.submit(
                discover_mdns_brokers,
                timeout=mdns_timeout,
                allowlist=allowlist,
                allow_private=allow_private,
            ),
            "kasa": executor.submit(
                discover_kasa,
                timeout=timeout,
                allowlist=allowlist,
                allow_private=allow_private,
            ),
            "ble": executor.submit(
                discover_ble,
                timeout=timeout,
                allowlist=ble_allowlist,
            ),
        }
        for name, future in futures.items():
            try:
                result = future.result()
            except Exception as exc:  # noqa: BLE001 - descoberta é melhor esforço
                warnings.append(f"{name} falhou: {exc}")
                continue
            if name == "ssdp":
                devices.extend(result)
            elif name == "mdns":
                found_brokers, mdns_warnings = result
                brokers.extend(found_brokers)
                warnings.extend(mdns_warnings)
            elif name == "kasa":
                found_devices, kasa_warnings = result
                devices.extend(found_devices)
                warnings.extend(kasa_warnings)
            elif name == "ble":
                found_devices, ble_warnings = result
                devices.extend(found_devices)
                warnings.extend(ble_warnings)

    deduped: dict[str, dict[str, Any]] = {}
    for item in devices:
        address = str(item.get("address") or "").lower().rstrip("/")
        key = address or f"{item.get('source')}:{item.get('name')}"
        current = deduped.get(key)
        if current is None or (item.get("supported") and not current.get("supported")):
            deduped[key] = item
    devices = list(deduped.values())
    return {
        "supported": True,
        "devices": devices,
        "brokers": brokers,
        "warnings": warnings,
        "message": (
            f"Encontrei {len(devices)} aparelho(s) e "
            f"{len(brokers)} broker(s) MQTT."
            if devices or brokers
            else "Nenhum aparelho UPnP/Kasa nem broker MQTT encontrado na rede local."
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
