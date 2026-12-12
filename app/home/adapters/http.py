"""Adaptador HTTP local: Shelly, Tasmota, HTTP genérico e simulador."""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..registry import Device


class AdapterError(RuntimeError):
    """Falha de rede, segurança ou resposta inesperada do dispositivo."""


def _dot(data: Any, path: str, default: Any = None) -> Any:
    current = data
    for part in (path or "").split("."):
        if not part:
            continue
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            current = current[index] if index < len(current) else None
        else:
            return default
        if current is None:
            return default
    return current if current is not None else default


def _format(value: Any, variables: dict[str, Any]) -> Any:
    if isinstance(value, str):
        try:
            return value.format(**variables)
        except (KeyError, IndexError, ValueError):
            return value
    if isinstance(value, dict):
        return {key: _format(item, variables) for key, item in value.items()}
    if isinstance(value, list):
        return [_format(item, variables) for item in value]
    return value


def validate_local_url(
    url: str, allowlist: list[str] | None = None, allow_private: bool = True
) -> str:
    """Aceita só HTTP(S) para localhost ou IP privado/allowlist."""
    parts = urlsplit((url or "").strip())
    if parts.scheme not in ("http", "https"):
        raise AdapterError("o endereço precisa começar com http:// ou https://")
    if parts.username or parts.password:
        raise AdapterError("não coloque usuário/senha na URL; use a configuração")
    host = (parts.hostname or "").strip().lower()
    if not host:
        raise AdapterError("endereço sem host")
    if host == "localhost":
        return url
    try:
        ip = ipaddress.ip_address(host)
    except ValueError as exc:
        raise AdapterError(
            "use o IP local do aparelho (ex.: 192.168.0.50), não um nome de domínio"
        ) from exc
    if ip.is_loopback:
        return url
    if allow_private and (ip.is_private or ip.is_link_local):
        return url
    for item in allowlist or []:
        try:
            network = ipaddress.ip_network(item, strict=False)
        except ValueError:
            continue
        if ip in network:
            return url
    raise AdapterError(f"o IP {ip} não está na rede local permitida")


class HttpAdapter:
    """Comunicação direta, sem nuvem, com timeout curto e sem redirects."""

    def __init__(
        self,
        timeout: float = 3.0,
        allowlist: list[str] | None = None,
        allow_private: bool = True,
    ) -> None:
        self.timeout = max(0.5, float(timeout or 3.0))
        self.allowlist = list(allowlist or [])
        self.allow_private = bool(allow_private)

    def _url(self, device: Device, path: str = "") -> str:
        base = (device.address or "").strip().rstrip("/")
        if not base:
            raise AdapterError(f"{device.name} não tem endereço configurado")
        url = base + ("/" + path.lstrip("/") if path else "")
        return validate_local_url(url, self.allowlist, self.allow_private)

    async def _request(
        self, method: str, url: str, **kwargs: Any
    ) -> httpx.Response:
        validate_local_url(url, self.allowlist, self.allow_private)
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout, follow_redirects=False
            ) as client:
                response = await client.request(method.upper(), url, **kwargs)
                response.raise_for_status()
                return response
        except httpx.HTTPStatusError as exc:
            raise AdapterError(
                f"{url} respondeu HTTP {exc.response.status_code}"
            ) from exc
        except httpx.HTTPError as exc:
            raise AdapterError(f"não consegui falar com {url}: {exc}") from exc

    # ------------------------------------------------------------------ status

    async def status(self, device: Device) -> dict[str, Any]:
        adapter = (device.adapter or "http").lower()
        if adapter == "fake":
            response = await self._request("GET", self._url(device, "/state"))
            return _fake_state(response.json())
        if adapter == "shelly":
            response = await self._request("GET", self._url(device, "/status"))
            return _shelly_state(response.json())
        if adapter == "tasmota":
            response = await self._request(
                "GET", self._url(device, "/cm"), params={"cmnd": "Power"}
            )
            state = _tasmota_state(response.json())
            if "brightness" in device.capabilities:
                try:
                    dimmer = await self._request(
                        "GET", self._url(device, "/cm"), params={"cmnd": "Dimmer"}
                    )
                    state.update(_tasmota_state(dimmer.json()))
                except AdapterError:
                    pass
            return state
        if adapter in ("http", "generic"):
            return await self._generic_status(device)
        raise AdapterError(f"adaptador desconhecido: {device.adapter}")

    async def _generic_status(self, device: Device) -> dict[str, Any]:
        config = device.config or {}
        path = str(config.get("status_path") or "/status")
        method = str(config.get("status_method") or "GET").upper()
        headers = config.get("headers") if isinstance(config.get("headers"), dict) else None
        response = await self._request(
            method, self._url(device, path), headers=headers
        )
        data = response.json()
        state_map = config.get("state_map")
        if isinstance(state_map, dict) and state_map:
            return {key: _dot(data, str(path_value)) for key, path_value in state_map.items()}
        return _primitives(data)

    # ------------------------------------------------------------------ comandos

    async def execute(
        self, device: Device, action: str, value: int | None = None
    ) -> None:
        adapter = (device.adapter or "http").lower()
        if adapter == "fake":
            await self._request(
                "POST",
                self._url(device, "/action"),
                json={"action": action, "value": value},
            )
            return
        if adapter == "shelly":
            await self._shelly_execute(device, action, value)
            return
        if adapter == "tasmota":
            await self._tasmota_execute(device, action, value)
            return
        if adapter in ("http", "generic"):
            await self._generic_execute(device, action, value)
            return
        raise AdapterError(f"adaptador desconhecido: {device.adapter}")

    async def _shelly_execute(
        self, device: Device, action: str, value: int | None
    ) -> None:
        if action in ("on", "off", "toggle"):
            turn = action
            preferred = "light" if device.kind == "light" else "relay"
            fallback = "relay" if preferred == "light" else "light"
            try:
                await self._request(
                    "GET",
                    self._url(device, f"/{preferred}/0"),
                    params={"turn": turn},
                )
            except AdapterError:
                await self._request(
                    "GET",
                    self._url(device, f"/{fallback}/0"),
                    params={"turn": turn},
                )
            return
        if action == "brightness":
            brightness = max(0, min(100, int(value if value is not None else 100)))
            await self._request(
                "GET",
                self._url(device, "/light/0"),
                params={"turn": "on", "brightness": brightness},
            )
            return
        raise AdapterError(f"ação {action} não suportada pelo Shelly")

    async def _tasmota_execute(
        self, device: Device, action: str, value: int | None
    ) -> None:
        commands = {
            "on": "Power On",
            "off": "Power Off",
            "toggle": "Power Toggle",
        }
        if action in commands:
            await self._request(
                "GET", self._url(device, "/cm"), params={"cmnd": commands[action]}
            )
            return
        if action == "brightness":
            brightness = max(0, min(100, int(value if value is not None else 100)))
            await self._request(
                "GET", self._url(device, "/cm"), params={"cmnd": f"Dimmer {brightness}"}
            )
            return
        raise AdapterError(f"ação {action} não suportada pelo Tasmota")

    async def _generic_execute(
        self, device: Device, action: str, value: int | None
    ) -> None:
        config = device.config or {}
        path = config.get(f"{action}_path") or config.get("command_path")
        if not path:
            raise AdapterError(
                f"{device.name} não tem caminho configurado para a ação {action}"
            )
        variables = {"value": value if value is not None else "", "action": action}
        path = str(_format(str(path), variables))
        method = str(config.get("command_method") or "GET").upper()
        headers = config.get("headers") if isinstance(config.get("headers"), dict) else None
        body = config.get("command_body")
        kwargs: dict[str, Any] = {"headers": headers}
        if body is not None and method in ("POST", "PUT", "PATCH"):
            kwargs["json"] = _format(body, variables)
        elif value is not None and method == "GET":
            kwargs["params"] = {"value": value}
        await self._request(method, self._url(device, path), **kwargs)


def _fake_state(data: dict[str, Any]) -> dict[str, Any]:
    keys = ("on", "brightness", "locked", "open", "temperature", "online")
    return {key: data[key] for key in keys if key in data}


def _shelly_state(data: dict[str, Any]) -> dict[str, Any]:
    state: dict[str, Any] = {}
    relays = data.get("relays")
    if isinstance(relays, list) and relays:
        state["on"] = bool(relays[0].get("ison"))
    lights = data.get("lights")
    if isinstance(lights, list) and lights:
        light = lights[0]
        state["on"] = bool(light.get("ison"))
        if "brightness" in light:
            try:
                state["brightness"] = int(light["brightness"])
            except (TypeError, ValueError):
                pass
    if not state:
        raise AdapterError("resposta do Shelly sem relé/luz")
    return state


def _tasmota_state(data: dict[str, Any]) -> dict[str, Any]:
    state: dict[str, Any] = {}
    if "POWER" in data:
        state["on"] = str(data["POWER"]).upper() == "ON"
    if "Dimmer" in data:
        try:
            state["brightness"] = int(data["Dimmer"])
        except (TypeError, ValueError):
            pass
    return state


def _primitives(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    return {
        key: value
        for key, value in data.items()
        if isinstance(value, (bool, int, float, str))
    }
