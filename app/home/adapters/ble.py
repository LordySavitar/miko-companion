"""Adaptador Bluetooth LE local via ``bleak`` (opcional) com allowlist de UUIDs.

Só conecta em aparelhos cujo ``service_uuid`` configurado esteja na allowlist
global ``home.ble_allowlist`` (UUIDs de serviços GATT, curtos ou 128 bits).
A leitura/escrita usa apenas características fixas da configuração do aparelho;
a LLM nunca escolhe UUID, comando ou bytes livres.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import json
import logging
import re
import struct
import uuid
from collections.abc import Callable
from typing import Any

from ..registry import Device
from .http import AdapterError, _dot, _format, _primitives

log = logging.getLogger("miko.home.ble")

BASE_UUID = "0000{}-0000-1000-8000-00805f9b34fb"
_UNPACK = {
    "uint8": "<B",
    "int8": "<b",
    "uint16": ">H",
    "uint16le": "<H",
    "int16": ">h",
    "int16le": "<h",
    "uint32": ">I",
    "uint32le": "<I",
    "int32": ">i",
    "int32le": "<i",
    "float32": ">f",
    "float32le": "<f",
}
_NUMERIC_TYPES = set(_UNPACK)


def normalize_uuid(value: Any) -> str:
    """Normaliza UUID curto (16/32 bits) ou 128 bits para minúsculo/canônico."""
    raw = str(value or "").strip().strip("{}").lower().removeprefix("0x")
    if not raw:
        raise ValueError("UUID vazio")
    if len(raw) == 4:
        return BASE_UUID.format(raw)
    if len(raw) == 8:
        return f"{raw}-0000-1000-8000-00805f9b34fb"
    try:
        return str(uuid.UUID(raw)).lower()
    except ValueError as exc:
        raise ValueError(f"UUID inválido: {value}") from exc


def normalize_allowlist(values: list[str] | None) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        normalized = normalize_uuid(value)
        if normalized not in seen:
            seen.add(normalized)
            cleaned.append(normalized)
    return cleaned


def _coerce_state(key: str, value: Any) -> Any:
    if key in ("on", "locked", "open", "online"):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            lower = value.strip().lower()
            if lower in {"true", "on", "1", "yes", "open", "aberto", "aberta"}:
                return True
            if lower in {"false", "off", "0", "no", "closed", "fechado", "fechada"}:
                return False
        return bool(value)
    if key == "brightness":
        try:
            return max(0, min(100, round(float(value))))
        except (TypeError, ValueError):
            return value
    if key in ("temperature", "humidity"):
        try:
            return float(value)
        except (TypeError, ValueError):
            return value
    if key == "value":
        if isinstance(value, (bool, int, float, str)):
            return value
        try:
            return float(value)
        except (TypeError, ValueError):
            return value
    return value


def parse_ble_state(config: dict[str, Any], data: bytes | bytearray) -> dict[str, Any]:
    """Converte os bytes de uma característica GATT em estado da casa."""
    config = dict(config or {})
    raw = bytes(data or b"")
    value_type = str(config.get("value_type") or "auto").strip().lower()
    state_map = config.get("state_map")
    if value_type == "json" or (
        isinstance(state_map, dict) and state_map and value_type in ("auto", "json")
    ):
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise AdapterError(f"payload JSON BLE inválido: {exc}") from exc
        if isinstance(state_map, dict) and state_map:
            state: dict[str, Any] = {}
            for key, path in state_map.items():
                value = _dot(payload, str(path)) if isinstance(payload, (dict, list)) else payload
                if value is not None:
                    state[str(key)] = _coerce_state(str(key), value)
            return state
        if isinstance(payload, dict):
            return {
                str(key): _coerce_state(str(key), value)
                for key, value in payload.items()
                if isinstance(value, (bool, int, float, str))
            }
        values = _primitives(payload) if isinstance(payload, dict) else {}
        return values or {"value": payload}

    if value_type in ("text", "string", "utf8"):
        key = str(config.get("state_key") or "value")
        return {key: raw.decode("utf-8", "replace").strip()}

    if value_type == "bool" or (
        value_type == "auto" and len(raw) == 1 and config.get("state_key") == "on"
    ):
        key = str(config.get("state_key") or "on")
        return {key: bool(raw[0]) if raw else False}

    fmt = _UNPACK.get(value_type) or _UNPACK["uint8"]
    size = struct.calcsize(fmt)
    if len(raw) < size:
        raise AdapterError(
            f"resposta BLE curta: esperava {size} bytes, recebi {len(raw)}"
        )
    value: Any = struct.unpack(fmt, raw[:size])[0]
    if isinstance(value, (int, float)):
        with contextlib.suppress(TypeError, ValueError):
            scale = float(config.get("scale", 1.0))
            offset = float(config.get("offset", 0.0))
            if scale != 1.0 or offset != 0.0:
                value = float(value) * scale + offset
                if isinstance(value, float) and value.is_integer():
                    value = int(value)
    key = str(config.get("state_key") or "value")
    if key in ("on", "locked", "open"):
        value = bool(value)
    elif key == "brightness":
        value = max(0, min(100, round(float(value))))
    state = {key: value}
    unit = str(config.get("unit") or "").strip()
    if unit and key == "value":
        state["unit"] = unit
    return state


def encode_ble_command(
    config: dict[str, Any], action: str, value: Any = None
) -> bytes:
    """Monta os bytes de comando conforme ``command_payloads``/``command_encoding``."""
    key = str(action or "").strip().lower()
    payloads = config.get("command_payloads")
    if not isinstance(payloads, dict) or key not in payloads:
        raise AdapterError(
            f"ação “{action}” não tem payload configurado em command_payloads"
        )
    variables = {"action": key, "value": value if value is not None else ""}
    formatted = _format(payloads[key], variables)
    encoding = str(config.get("command_encoding") or "hex").strip().lower()
    if encoding == "hex":
        if isinstance(formatted, (bytes, bytearray)):
            return bytes(formatted)
        if isinstance(formatted, list):
            try:
                return bytes(int(item) for item in formatted)
            except (TypeError, ValueError) as exc:
                raise AdapterError("payload BLE hex inválido") from exc
        if isinstance(formatted, int):
            return bytes([formatted & 0xFF])
        if isinstance(formatted, str):
            clean = re.sub(r"[\s:\-]", "", formatted)
            try:
                return bytes.fromhex(clean)
            except ValueError as exc:
                raise AdapterError(
                    f"payload BLE hexadecimal inválido: {formatted!r}"
                ) from exc
        raise AdapterError("payload BLE hex inválido")
    if encoding == "text":
        return str(formatted).encode("utf-8")
    if encoding == "json":
        if isinstance(formatted, str):
            return formatted.encode("utf-8")
        return json.dumps(formatted, ensure_ascii=False).encode("utf-8")
    if encoding in _NUMERIC_TYPES:
        try:
            if encoding.startswith(("uint", "int")):
                number: int | float = round(float(formatted))
            else:
                number = float(formatted)
        except (TypeError, ValueError) as exc:
            raise AdapterError(
                f"valor inválido para command_encoding={encoding}: {formatted!r}"
            ) from exc
        try:
            return struct.pack(_UNPACK[encoding], number)
        except struct.error as exc:
            raise AdapterError(f"valor fora do formato {encoding}: {formatted!r}") from exc
    raise AdapterError(f"command_encoding inválido: {encoding}")


class BleAdapter:
    """Cliente BLE genérico com allowlist de serviços GATT."""

    def __init__(
        self,
        timeout: float = 5.0,
        allowlist: list[str] | None = None,
        *,
        client_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self.timeout = max(2.0, float(timeout or 5.0))
        self._client_factory = client_factory
        self._allowlist: list[str] = []
        for item in allowlist or []:
            try:
                self._allowlist = normalize_allowlist([*self._allowlist, item])
            except ValueError as exc:
                log.warning("UUID BLE inválido na allowlist ignorado: %s", exc)

    def available(self) -> bool:
        if self._client_factory is not None:
            return True
        return importlib.util.find_spec("bleak") is not None

    @property
    def allowlist(self) -> list[str]:
        return list(self._allowlist)

    def set_allowlist(self, values: list[str]) -> list[str]:
        cleaned = normalize_allowlist(values)
        self._allowlist = cleaned
        return list(cleaned)

    def status_info(self) -> dict[str, Any]:
        return {
            "available": self.available(),
            "allowlist": list(self._allowlist),
        }

    @staticmethod
    def _address(device: Device) -> str:
        config = device.config or {}
        raw = str(config.get("address") or config.get("identifier") or device.address or "").strip()
        lowered = raw.lower()
        if lowered.startswith("ble://"):
            raw = raw[len("ble://") :]
        raw = raw.strip()
        if not raw:
            raise AdapterError(f"{device.name} não tem endereço BLE configurado")
        return raw

    def _service_uuid(self, device: Device) -> str:
        config = device.config or {}
        raw = config.get("service_uuid") or config.get("service") or ""
        if not raw:
            raise AdapterError(
                f"{device.name} não tem service_uuid BLE configurado"
            )
        try:
            service_uuid = normalize_uuid(raw)
        except ValueError as exc:
            raise AdapterError(str(exc)) from exc
        if not self._allowlist:
            raise AdapterError(
                "allowlist BLE vazia; configure os UUIDs de serviços permitidos "
                "em Casa → Bluetooth LE"
            )
        if service_uuid not in self._allowlist:
            raise AdapterError(
                f"o serviço BLE {service_uuid} não está na allowlist. "
                "Configure home.ble_allowlist antes de usar este aparelho."
            )
        return service_uuid

    @staticmethod
    def _char_uuid(raw: Any, label: str) -> str:
        if not raw:
            raise AdapterError(f"{label} não configurada")
        try:
            return normalize_uuid(raw)
        except ValueError as exc:
            raise AdapterError(str(exc)) from exc

    def _make_client(self, address: str) -> Any:
        if self._client_factory is not None:
            return self._client_factory(address)
        try:
            from bleak import BleakClient
        except ImportError as exc:
            raise AdapterError(
                "O controle Bluetooth LE precisa do bleak. "
                "Rode: pip install -r requirements-ble.txt"
            ) from exc
        return BleakClient(address, timeout=min(10.0, self.timeout + 3.0))

    async def status(self, device: Device) -> dict[str, Any]:
        service_uuid = self._service_uuid(device)
        address = self._address(device)
        config = device.config or {}
        char_uuid = self._char_uuid(
            config.get("state_char_uuid")
            or config.get("characteristic_uuid")
            or config.get("read_char_uuid"),
            f"{device.name}: state_char_uuid",
        )
        log.debug("BLE status %s (%s) serviço %s", device.name, address, service_uuid)

        async def run() -> dict[str, Any]:
            client = self._make_client(address)
            try:
                async with client:
                    data = await client.read_gatt_char(char_uuid)
            except AdapterError:
                raise
            except Exception as exc:
                raise AdapterError(
                    f"não consegui ler o BLE {device.name} ({address}): {exc}"
                ) from exc
            state = parse_ble_state(config, bytes(data))
            return {"online": True, **state}

        try:
            return await asyncio.wait_for(run(), timeout=max(4.0, self.timeout + 3.0))
        except TimeoutError as exc:
            raise AdapterError("o aparelho BLE não respondeu a tempo") from exc

    async def execute(
        self, device: Device, action: str, value: Any = None
    ) -> None:
        self._service_uuid(device)
        address = self._address(device)
        config = device.config or {}
        char_uuid = self._char_uuid(
            config.get("command_char_uuid") or config.get("write_char_uuid"),
            f"{device.name}: command_char_uuid",
        )
        payload = encode_ble_command(config, action, value)
        response = bool(config.get("write_response", True))

        async def run() -> None:
            client = self._make_client(address)
            try:
                async with client:
                    await client.write_gatt_char(
                        char_uuid, payload, response=response
                    )
            except AdapterError:
                raise
            except Exception as exc:
                raise AdapterError(
                    f"não consegui escrever no BLE {device.name} ({address}): {exc}"
                ) from exc

        try:
            await asyncio.wait_for(run(), timeout=max(4.0, self.timeout + 3.0))
        except TimeoutError as exc:
            raise AdapterError("o aparelho BLE não respondeu a tempo") from exc
