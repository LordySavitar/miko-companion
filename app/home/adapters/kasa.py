"""Adaptador local Kasa/Tapo via ``python-kasa`` (dependência opcional).

O ``python-kasa`` é GPL-3.0-or-later e fica fora do requirements principal:
instale com ``pip install -r requirements-kasa.txt`` para usar aparelhos
Kasa/Tapo. O adaptador só aceita IP local/privado/allowlist, expõe ações
conhecidas (ligar/desligar/alternar/brilho) e nunca recebe comandos livres.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import ipaddress
import logging
import os
from collections.abc import Callable
from typing import Any

from ..registry import Device
from .http import AdapterError

log = logging.getLogger("miko.home.kasa")


def resolve_credentials(config: dict[str, Any] | None = None) -> tuple[str, str]:
    """Lê credenciais TP-Link do aparelho ou do ambiente/.env."""
    config = dict(config or {})
    username = str(
        config.get("username")
        or os.environ.get("MIKO_KASA_USERNAME")
        or os.environ.get("KASA_USERNAME")
        or ""
    )
    env_name = str(config.get("password_env") or "").strip()
    if env_name:
        password = os.environ.get(env_name, "")
    else:
        password = str(
            os.environ.get("MIKO_KASA_PASSWORD")
            or os.environ.get("KASA_PASSWORD")
            or config.get("password")
            or ""
        )
    return username, password


class PythonKasaClient:
    """Cliente real usando python-kasa; mantém a conexão só durante a chamada."""

    def __init__(self, timeout: float = 3.0) -> None:
        self.timeout = max(1.0, float(timeout or 3.0))

    async def _connect(
        self, host: str, username: str, password: str
    ) -> Any:
        try:
            from kasa import Discover
        except ImportError as exc:
            raise AdapterError(
                "O controle Kasa/Tapo precisa do python-kasa. "
                "Rode: pip install -r requirements-kasa.txt"
            ) from exc
        kwargs: dict[str, Any] = {
            "discovery_timeout": max(1, min(4, round(self.timeout))),
            "timeout": max(1, round(self.timeout)),
        }
        if username:
            kwargs["username"] = username
        if password:
            kwargs["password"] = password
        try:
            device = await Discover.discover_single(host, **kwargs)
        except Exception as exc:
            name = type(exc).__name__
            message = str(exc)
            if "auth" in name.lower() or "auth" in message.lower():
                raise AdapterError(
                    "autenticação Kasa/Tapo falhou; confira "
                    "MIKO_KASA_USERNAME/MIKO_KASA_PASSWORD no .env (ou "
                    "username + password_env na configuração do aparelho). "
                    "Em câmeras Tapo, habilite a compatibilidade com terceiros "
                    "no app Tapo."
                ) from exc
            if "unsupported" in name.lower():
                raise AdapterError(
                    f"aparelho Kasa/Tapo em {host} não suportado pelo python-kasa"
                ) from exc
            raise AdapterError(
                f"não consegui falar com o aparelho Kasa/Tapo em {host}: {exc}"
            ) from exc
        if device is None:
            raise AdapterError(
                f"nenhum aparelho Kasa/Tapo respondeu em {host}. "
                "Confira o IP e se o aparelho está na mesma rede local."
            )
        try:
            await device.update()
        except Exception as exc:
            with contextlib.suppress(Exception):
                await device.disconnect()
            raise AdapterError(
                f"o aparelho Kasa/Tapo em {host} não atualizou o estado: {exc}"
            ) from exc
        return device

    @staticmethod
    def _brightness_module(device: Any) -> Any:
        try:
            from kasa import Module
        except ImportError:
            return None
        modules = getattr(device, "modules", None) or {}
        light = modules.get(Module.Light)
        if light is not None and hasattr(light, "set_brightness"):
            return light
        brightness = modules.get(Module.Brightness)
        if brightness is not None and hasattr(brightness, "set_brightness"):
            return brightness
        return None

    async def status(
        self, device: Device, host: str, username: str, password: str
    ) -> dict[str, Any]:
        device_obj = await self._connect(host, username, password)
        try:
            state: dict[str, Any] = {"online": True}
            with contextlib.suppress(Exception):
                state["on"] = bool(device_obj.is_on)
            brightness = self._brightness_module(device_obj)
            if brightness is not None:
                with contextlib.suppress(Exception):
                    state["brightness"] = max(
                        0, min(100, round(float(brightness.brightness)))
                    )
            return state
        finally:
            with contextlib.suppress(Exception):
                await device_obj.disconnect()

    async def execute(
        self,
        device: Device,
        host: str,
        username: str,
        password: str,
        action: str,
        value: Any = None,
    ) -> None:
        key = str(action or "").strip().lower()
        device_obj = await self._connect(host, username, password)
        try:
            if key == "on":
                await device_obj.turn_on()
            elif key == "off":
                await device_obj.turn_off()
            elif key == "toggle":
                await device_obj.update()
                if bool(device_obj.is_on):
                    await device_obj.turn_off()
                else:
                    await device_obj.turn_on()
            elif key == "brightness":
                module = self._brightness_module(device_obj)
                if module is None:
                    raise AdapterError(f"{device.name} não aceita controle de brilho")
                level = max(
                    0, min(100, round(float(value if value is not None else 100)))
                )
                await module.set_brightness(level)
            else:
                raise AdapterError(
                    f"ação “{action}” não suportada em aparelhos Kasa/Tapo"
                )
        except AdapterError:
            raise
        except Exception as exc:
            raise AdapterError(
                f"o aparelho Kasa/Tapo falhou ao executar {action}: {exc}"
            ) from exc
        finally:
            with contextlib.suppress(Exception):
                await device_obj.disconnect()


class KasaAdapter:
    """Adaptador unificado para aparelhos Kasa e Tapo locais."""

    def __init__(
        self,
        timeout: float = 3.0,
        allow_private: bool = True,
        allowlist: list[str] | None = None,
        *,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.timeout = max(1.5, float(timeout or 3.0))
        self.allow_private = bool(allow_private)
        self.allowlist = list(allowlist or [])
        self._client_factory = client_factory
        self._client: Any = None

    def available(self) -> bool:
        if self._client_factory is not None:
            return True
        return importlib.util.find_spec("kasa") is not None

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if self._client_factory is not None:
            self._client = self._client_factory()
        else:
            self._client = PythonKasaClient(self.timeout)
        return self._client

    def _host(self, device: Device) -> str:
        config = device.config or {}
        raw = str(config.get("host") or device.address or "").strip()
        lowered = raw.lower()
        for prefix in ("kasa://", "tapo://"):
            if lowered.startswith(prefix):
                raw = raw[len(prefix) :]
                break
        raw = raw.strip().rstrip("/")
        if not raw:
            raise AdapterError(f"{device.name} não tem IP configurado")
        if "/" in raw or ":" in raw:
            raise AdapterError(
                "use apenas o IP local do aparelho Kasa/Tapo "
                "(ex.: 192.168.0.50), sem URL ou porta"
            )
        host = raw.strip("[]").lower()
        if host != "localhost":
            try:
                ip = ipaddress.ip_address(host)
            except ValueError as exc:
                raise AdapterError(
                    "use o IP local do aparelho Kasa/Tapo "
                    "(ex.: 192.168.0.50), não um nome de domínio"
                ) from exc
            if not ip.is_loopback:
                allowed = self.allow_private and (ip.is_private or ip.is_link_local)
                if not allowed:
                    for item in self.allowlist:
                        try:
                            network = ipaddress.ip_network(item, strict=False)
                        except ValueError:
                            continue
                        if ip in network:
                            allowed = True
                            break
                if not allowed:
                    raise AdapterError(
                        f"o IP {ip} do aparelho Kasa/Tapo não está na rede local permitida"
                    )
        return host

    async def status(self, device: Device) -> dict[str, Any]:
        host = self._host(device)
        username, password = resolve_credentials(device.config)
        try:
            return await asyncio.wait_for(
                self._get_client().status(device, host, username, password),
                timeout=max(4.0, self.timeout + 3.0),
            )
        except TimeoutError as exc:
            raise AdapterError("o aparelho Kasa/Tapo não respondeu a tempo") from exc

    async def execute(
        self, device: Device, action: str, value: Any = None
    ) -> None:
        key = str(action or "").strip().lower()
        if key not in ("on", "off", "toggle", "brightness"):
            raise AdapterError(
                f"ação “{action}” não suportada em aparelhos Kasa/Tapo"
            )
        host = self._host(device)
        username, password = resolve_credentials(device.config)
        try:
            await asyncio.wait_for(
                self._get_client().execute(
                    device, host, username, password, action, value
                ),
                timeout=max(4.0, self.timeout + 3.0),
            )
        except TimeoutError as exc:
            raise AdapterError("o aparelho Kasa/Tapo não respondeu a tempo") from exc
