"""Adaptador local para Fire TV via ADB over TCP (rede local, sem nuvem).

Usa o pacote opcional `adb-shell` (Apache-2.0) e uma chave RSA local em
`data/firetv/adbkey`. Só expõe ações fixas (mídia, navegação e abrir apps da
allowlist) — nunca aceita comando ADB/shell livre da LLM.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from ...config import DATA_DIR
from ..registry import Device
from .http import AdapterError

DEFAULT_PORT = 5555
DEFAULT_TIMEOUT = 8.0

DEFAULT_APPS: dict[str, str] = {
    "YouTube": "com.amazon.firebat",
    "Netflix": "com.netflix.ninja",
    "Prime Video": "com.amazon.avod.thirdpartyclient",
    "Disney+": "com.disney.disneyplus",
    "Spotify": "com.spotify.tv.android",
}

KEYEVENTS: dict[str, int] = {
    "play_pause": 85,
    "next": 87,
    "previous": 88,
    "stop": 86,
    "home": 3,
    "back": 4,
    "up": 19,
    "down": 20,
    "left": 21,
    "right": 22,
    "select": 23,
    "volume_up": 24,
    "volume_down": 25,
    "mute": 164,
    "power": 26,
}

TV_ACTIONS: tuple[str, ...] = (*KEYEVENTS.keys(), "launch_app")
_PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
log = logging.getLogger("miko.firetv")


class FireTVAdapter:
    def __init__(
        self,
        timeout: float = DEFAULT_TIMEOUT,
        allowlist: list[str] | None = None,
        allow_private: bool = True,
        key_path: str | Path | None = None,
    ) -> None:
        self.timeout = max(2.0, float(timeout or DEFAULT_TIMEOUT))
        self.allowlist = list(allowlist or [])
        self.allow_private = bool(allow_private)
        self.key_path = (
            Path(key_path)
            if key_path is not None
            else DATA_DIR / "firetv" / "adbkey"
        )
        self._conn_lock = threading.Lock()
        self._connections: dict[tuple[str, int], tuple[Any, Any]] = {}

    def _load_adb(self) -> Any:
        try:
            from adb_shell.adb_device import AdbDevice
            from adb_shell.auth.keygen import keygen
            from adb_shell.auth.sign_pythonrsa import PythonRSASigner
            from adb_shell.transport.tcp_transport import TcpTransport
        except Exception as exc:
            raise AdapterError(
                "O controle do Fire TV precisa do adb-shell. "
                "Rode: pip install -r requirements-firetv.txt"
            ) from exc
        return SimpleNamespace(
            AdbDevice=AdbDevice,
            TcpTransport=TcpTransport,
            PythonRSASigner=PythonRSASigner,
            keygen=keygen,
        )

    def _ensure_signer(self, mod: Any) -> Any:
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        pub = Path(str(self.key_path) + ".pub")
        if not self.key_path.exists() or not pub.exists():
            mod.keygen(str(self.key_path))
        return mod.PythonRSASigner.FromRSAKeyPath(str(self.key_path))

    def _parse_address(self, device: Device) -> tuple[str, int]:
        raw = (device.address or "").strip()
        raw = raw.removeprefix("adb://")
        raw = raw.strip().rstrip("/")
        if not raw:
            raise AdapterError(f"{device.name} não tem IP configurado")
        port = DEFAULT_PORT
        host = raw
        if raw.count(":") == 1:
            host, port_text = raw.rsplit(":", 1)
            try:
                port = int(port_text)
            except ValueError as exc:
                raise AdapterError("porta do Fire TV inválida") from exc
        else:
            configured = (device.config or {}).get("port")
            if configured is not None:
                try:
                    port = int(configured)
                except (TypeError, ValueError) as exc:
                    raise AdapterError("porta do Fire TV inválida") from exc
        if not 1 <= port <= 65535:
            raise AdapterError("porta do Fire TV inválida")
        try:
            ip = ipaddress.ip_address(host.strip())
        except ValueError as exc:
            raise AdapterError(
                "use o IP local do Fire TV (ex.: 192.168.0.50), não um nome de domínio"
            ) from exc
        allowed = ip.is_loopback
        if self.allow_private and (ip.is_private or ip.is_link_local):
            allowed = True
        for item in self.allowlist:
            try:
                if ip in ipaddress.ip_network(item, strict=False):
                    allowed = True
                    break
            except ValueError:
                continue
        if not allowed:
            raise AdapterError(f"o IP {ip} não está na rede local permitida")
        return str(ip), port

    def _drop_connection_locked(self, key: tuple[str, int]) -> None:
        entry = self._connections.pop(key, None)
        if not entry:
            return
        adb = entry[0]
        try:
            adb.close()
        except Exception as exc:  # noqa: BLE001 - fechamento é limpeza
            log.debug("Fire TV: falha ao fechar ADB: %s", exc)

    def close_connections(self) -> None:
        """Fecha conexões ADB em cache (usado em testes/desligamento)."""
        with self._conn_lock:
            keys = list(self._connections)
            for key in keys:
                self._drop_connection_locked(key)

    def _with_device(self, device: Device, callback: Callable[[Any], Any]) -> Any:
        mod = self._load_adb()
        host, port = self._parse_address(device)
        key = (host, port)
        with self._conn_lock:
            entry = self._connections.get(key)
            if entry is not None:
                adb, entry_mod = entry
                if entry_mod is mod and getattr(adb, "available", True):
                    try:
                        return callback(adb)
                    except AdapterError:
                        self._drop_connection_locked(key)
                        raise
                    except Exception:  # noqa: BLE001 - conexão pode ter caído
                        # Conexão caiu (TV dormiu/rede mudou): descarta e
                        # reconecta uma vez antes de desistir.
                        self._drop_connection_locked(key)
                else:
                    self._drop_connection_locked(key)

            signer = self._ensure_signer(mod)
            adb = mod.AdbDevice(mod.TcpTransport(host, port))
            try:
                try:
                    connected = bool(
                        adb.connect(
                            rsa_keys=[signer],
                            transport_timeout_s=self.timeout,
                            auth_timeout_s=min(10.0, self.timeout),
                            read_timeout_s=self.timeout,
                        )
                    )
                except Exception as exc:
                    raise AdapterError(
                        f"não consegui conectar ao Fire TV em {host}:{port}. "
                        "Ative a Depuração ADB no Fire TV e aceite o aviso na TV "
                        "(ou rode scripts/firetv_pair.py)."
                    ) from exc
                if not connected:
                    raise AdapterError(
                        f"o Fire TV em {host}:{port} recusou a conexão ADB. "
                        "Ative a Depuração ADB no Fire TV e aceite o aviso de "
                        "depuração na TV (ou rode scripts/firetv_pair.py)."
                    )
                try:
                    result = callback(adb)
                except AdapterError:
                    raise
                except Exception as exc:
                    raise AdapterError(
                        f"o Fire TV falhou ao executar a ação: {exc}"
                    ) from exc
            except Exception:
                try:
                    adb.close()
                except Exception as exc:  # noqa: BLE001 - limpeza
                    log.debug("Fire TV: falha ao fechar ADB: %s", exc)
                raise
            self._connections[key] = (adb, mod)
            return result

    async def _call(self, device: Device, callback: Callable[[Any], Any]) -> Any:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._with_device, device, callback),
                timeout=max(15.0, self.timeout * 3),
            )
        except TimeoutError as exc:
            raise AdapterError("o Fire TV não respondeu a tempo") from exc

    def apps_for(self, device: Device) -> dict[str, str]:
        apps = dict(DEFAULT_APPS)
        configured = (device.config or {}).get("apps")
        if isinstance(configured, dict):
            for name, package in configured.items():
                if (
                    isinstance(name, str)
                    and isinstance(package, str)
                    and name.strip()
                    and package.strip()
                ):
                    apps[name.strip()] = package.strip()
        return apps

    def _app_package(self, device: Device, value: Any) -> str:
        requested = str(value or "").strip()
        if not requested:
            raise AdapterError("informe o nome do app para abrir no Fire TV")
        apps = self.apps_for(device)
        for name, package in apps.items():
            if requested.casefold() in (name.casefold(), package.casefold()):
                if not _PACKAGE_RE.fullmatch(package):
                    raise AdapterError(f"package inválido para {name} na configuração")
                return package
        allowed = ", ".join(sorted(apps))
        raise AdapterError(
            f"o app “{requested}” não está na allowlist de {device.name}. "
            f"Apps permitidos: {allowed}."
        )

    async def status(self, device: Device) -> dict[str, Any]:
        def run(adb: Any) -> dict[str, Any]:
            current = ""
            try:
                output = (
                    adb.shell(
                        "dumpsys activity activities | grep mResumedActivity",
                        timeout_s=self.timeout,
                    )
                    or ""
                )
            except Exception:  # noqa: BLE001 - estado é melhor esforço
                output = ""
            match = re.search(r"([A-Za-z0-9_.]+)/[A-Za-z0-9_.$]+", str(output))
            if match:
                current = match.group(1)
            model = ""
            try:
                model = str(
                    adb.shell("getprop ro.product.model", timeout_s=self.timeout) or ""
                ).strip()
            except Exception:  # noqa: BLE001 - modelo é opcional
                model = ""
            return {"online": True, "current_app": current, "model": model}

        return await self._call(device, run)

    async def execute(
        self, device: Device, action: str, value: Any = None
    ) -> None:
        key = str(action or "").strip().lower()
        if key == "launch_app":
            package = self._app_package(device, value)
            command = f"monkey -p {package} -c android.intent.category.LEANBACK_LAUNCHER 1"
        elif key in KEYEVENTS:
            command = f"input keyevent {KEYEVENTS[key]}"
        else:
            raise AdapterError(f"ação “{action}” não suportada pelo Fire TV")

        def run(adb: Any) -> None:
            output = adb.shell(command, timeout_s=self.timeout)
            text = str(output or "")
            if "No activities found" in text or "Error:" in text:
                raise AdapterError(f"o Fire TV respondeu: {text.strip()[:200]}")

        await self._call(device, run)
