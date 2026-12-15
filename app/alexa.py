"""Integração opcional com Echo/Alexa.

Caminho rápido (atual): conector não oficial via AlexaPy, opt-in, usando a conta
Amazon na nuvem (cookie salvo localmente em data/alexa — nunca no git).
O provedor local via Matter fica reservado como opção futura do roadmap.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import DATA_DIR, SETTINGS_FILE, Settings

log = logging.getLogger("miko.alexa")

MAX_MESSAGE_CHARS = 500
MAX_ROUTINE_CHARS = 120


class AlexaError(RuntimeError):
    """Erro amigável da integração Echo/Alexa."""


@dataclass
class AlexaResult:
    reply: str
    kind: str = "alexa"
    state: dict[str, Any] | None = None


@dataclass
class AlexaDeviceInfo:
    serial: str
    name: str
    device_type: str
    family: str = ""
    account_name: str = ""
    online: bool = True

    def public(self) -> dict[str, Any]:
        return {
            "serial": self.serial,
            "name": self.name,
            "device_type": self.device_type,
            "family": self.family,
            "account_name": self.account_name,
            "online": self.online,
        }


class _ApiDevice:
    """Adaptador mínimo esperado pelo AlexaAPI(device, login)."""

    def __init__(self, info: AlexaDeviceInfo) -> None:
        self.device_serial_number = info.serial
        self._device_type = info.device_type or "ECHO"
        self._device_family = info.family or ""
        self._locale = "pt-BR"
        self.account_name = info.account_name or info.name or info.serial
        self.name = info.name or info.serial
        self._cluster_members: list[str] = []


def _cookie_filename(email: str) -> str:
    # Mesmo padrão do AlexaLogin (outputpath("... .cookies")).
    return f"alexa_media.{email}.cookies"


def parse_alexa_command(text: str) -> tuple[str, str | None] | None:
    """Reconhece comandos determinísticos de Echo/Alexa no chat."""
    raw = " ".join((text or "").strip().split())
    if not raw:
        return None
    flag = re.IGNORECASE
    speak_patterns = (
        (
            r"^(?:mande|manda|pe[cç]a|pede|fa[cç]a|faz)\s+"
            r"(?:(?:para|pro|pra|ao|a)\s+)?(?:o\s+|a\s+)?(?:echo|alexa)(?:\s+dot)?\s+"
            r"(?:para\s+)?(?:falar|dizer|anunciar|avisar)\s*(?:que\s+)?(.+)$"
        ),
        (
            r"^(?:fale|fala|diga|diz|anuncie|anuncia|avise|avisa|mande|manda)\s+"
            r"(?:(?:no|na|pelo|pela|para o|para a|pro|pra|ao|a|o)\s+)?"
            r"(?:echo|alexa)(?:\s+dot)?\s*(?:que\s+)?(.+)$"
        ),
        (
            r"^(?:echo|alexa)(?:\s+dot)?\s*[,:-]?\s*"
            r"(?:fale|fala|diga|diz|anuncie|anuncia|avise|avisa)\s*(?:que\s+)?(.+)$"
        ),
    )
    for pattern in speak_patterns:
        match = re.match(pattern, raw, flag)
        if match and match.group(1).strip():
            return "speak", match.group(1).strip()

    routine_patterns = (
        (
            r"^(?:execute|executa|rode|roda|ative|ativa|inicie|inicia)\s+(?:a\s+)?"
            r"rotina\s+(.+?)\s+(?:no|na|pelo|pela|para o|pro|ao)\s+(?:echo|alexa)(?:\s+dot)?$"
        ),
        (
            r"^(?:mande|manda|pe[cç]a|pede)\s+(?:(?:para\s+o|pro|ao)\s+)?"
            r"(?:echo|alexa)(?:\s+dot)?\s+(?:para\s+)?"
            r"(?:rodar|executar|ativar|iniciar)\s+(?:a\s+)?rotina\s+(.+)$"
        ),
        (
            r"^(?:echo|alexa)(?:\s+dot)?\s*[,:-]?\s*"
            r"(?:rode|roda|execute|executa|ative|ativa|inicie|inicia)\s+(?:a\s+)?rotina\s+(.+)$"
        ),
    )
    for pattern in routine_patterns:
        match = re.match(pattern, raw, flag)
        if match and match.group(1).strip():
            return "routine", match.group(1).strip()

    volume_patterns = (
        (
            r"^(?:(?:coloque|coloca|deixe|deixa|ajuste|ajusta|mude|muda|bote|bota)\s+)?"
            r"(?:o\s+)?volume\s+(?:do|da)\s+(?:echo|alexa)(?:\s+dot)?\s+"
            r"(?:em|para|a|no|pra)?\s*(\d{1,3})\s*%?$"
        ),
        (
            r"^(?:echo|alexa)(?:\s+dot)?\s*[,:-]?\s*volume\s+"
            r"(?:em|para|a|no|pra)?\s*(\d{1,3})\s*%?$"
        ),
    )
    for pattern in volume_patterns:
        match = re.match(pattern, raw, flag)
        if match:
            return "volume", match.group(1)

    stop_patterns = (
        (
            r"^(?:pare|para|desligue|desliga|silencie|silencio)\s+(?:o\s+|a\s+)?"
            r"(?:som|m[uú]sica|reprodu[cç][aã]o|[aá]udio)?\s*(?:do|da|no|na)?\s*"
            r"(?:echo|alexa)(?:\s+dot)?$"
        ),
        r"^(?:pare|para)\s+(?:o\s+|a\s+)?(?:echo|alexa)(?:\s+dot)?$",
    )
    for pattern in stop_patterns:
        if re.match(pattern, raw, flag):
            return "stop", None
    if re.match(
        r"^(?:echo|alexa)(?:\s+dot)?\s*[,:-]?\s*(?:pare|para|silencie|silencio)$",
        raw,
        flag,
    ):
        return "stop", None
    return None


class AlexaService:
    def __init__(
        self,
        settings: Settings,
        data_dir: Path | None = None,
        *,
        sync_settings: bool = True,
        settings_path: Path | None = None,
    ) -> None:
        self.settings = settings
        self.data_dir = Path(data_dir) if data_dir is not None else DATA_DIR / "alexa"
        self._sync_settings = bool(sync_settings)
        self._settings_path = (
            Path(settings_path) if settings_path is not None else Path(SETTINGS_FILE)
        )
        self._settings_mtime = self._current_settings_mtime()
        self._login: Any = None
        self._alexapy: Any = None
        self._login_key: tuple[str, str] | None = None
        self._login_loop: asyncio.AbstractEventLoop | None = None
        self._devices: list[AlexaDeviceInfo] = []
        self._last_error = ""
        self._lock: asyncio.Lock | None = None
        self._lock_loop: asyncio.AbstractEventLoop | None = None

    # ------------------------------------------------------------------ estado

    def _current_settings_mtime(self) -> int | None:
        try:
            return self._settings_path.stat().st_mtime_ns
        except OSError:
            return None

    def _sync_config_from_disk(self) -> None:
        """Recarrega o bloco alexa se o script externo alterou settings.json."""
        if not self._sync_settings:
            return
        mtime = self._current_settings_mtime()
        if mtime is None:
            self._settings_mtime = None
            return
        if mtime == self._settings_mtime:
            return
        self._settings_mtime = mtime
        try:
            raw = json.loads(self._settings_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return
        block = raw.get("alexa") if isinstance(raw, dict) else None
        if not isinstance(block, dict):
            return
        cfg = self.settings.alexa
        if "enabled" in block:
            cfg.enabled = bool(block.get("enabled"))
        provider = str(block.get("provider") or cfg.provider).strip().lower()
        if provider in ("alexapy", "local"):
            cfg.provider = provider
        if isinstance(block.get("email"), str):
            cfg.email = block["email"].strip()
        if isinstance(block.get("amazon_url"), str) and block["amazon_url"].strip():
            cfg.amazon_url = block["amazon_url"].strip()
        if isinstance(block.get("default_device"), str):
            cfg.default_device = block["default_device"].strip()[:120]
        try:
            if block.get("timeout") is not None:
                cfg.timeout = float(block["timeout"])
        except (TypeError, ValueError):
            pass
        if not self._cookie_present(cfg.email):
            self._devices = []

    def _lock_for_loop(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    def _import_alexapy(self) -> Any:
        try:
            return importlib.import_module("alexapy")
        except Exception as exc:
            raise AlexaError(
                "AlexaPy não está instalado. Rode: pip install -r requirements-alexa.txt"
            ) from exc

    def _installed(self) -> bool:
        try:
            self._import_alexapy()
            return True
        except AlexaError:
            return False

    def _cookie_path(self, email: str) -> Path | None:
        clean = (email or "").strip()
        if not clean or re.search(r"[/\\]", clean):
            return None
        return self.data_dir / ".storage" / _cookie_filename(clean)

    def _cookie_present(self, email: str) -> bool:
        path = self._cookie_path(email)
        try:
            return bool(path and path.exists() and path.stat().st_size > 0)
        except OSError:
            return False

    def _outputpath(self, relative: str) -> str:
        target = self.data_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        return str(target)

    @property
    def audit_file(self) -> Path:
        return self.data_dir / "audit.jsonl"

    def _record_audit(
        self, action: str, detail: str, *, ok: bool = True, error: str = ""
    ) -> None:
        entry = {
            "at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "action": action,
            "detail": detail[:200],
            "ok": bool(ok),
            "error": error[:200],
        }
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            with self.audit_file.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            log.warning("alexa: não consegui salvar auditoria")

    def _read_audit(self, limit: int = 12) -> list[dict[str, Any]]:
        if limit <= 0 or not self.audit_file.exists():
            return []
        try:
            lines = self.audit_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        entries: list[dict[str, Any]] = []
        for line in reversed(lines[-max(limit * 2, limit) :]):
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                entries.append(item)
            if len(entries) >= limit:
                break
        return entries

    def _providers(self, installed: bool) -> list[dict[str, Any]]:
        return [
            {
                "id": "alexapy",
                "label": "Alexa na nuvem (AlexaPy) — rápido",
                "cloud": True,
                "available": installed,
                "note": (
                    "Usa sua conta Amazon pela internet; biblioteca não oficial. "
                    "Senha não é salva — apenas o cookie de sessão fica em data/alexa."
                ),
            },
            {
                "id": "local",
                "label": "Matter local (futuro)",
                "cloud": False,
                "available": False,
                "note": (
                    "Caminho 100% local via Matter reservado no roadmap; "
                    "ainda não implementado."
                ),
            },
        ]

    def describe(self) -> dict[str, Any]:
        self._sync_config_from_disk()
        return {
            "enabled": bool(self.settings.alexa.enabled),
            "provider": self.settings.alexa.provider,
            "email": self.settings.alexa.email,
            "amazon_url": self.settings.alexa.amazon_url,
            "default_device": self.settings.alexa.default_device,
            "installed": self._installed(),
            "linked": self._cookie_present(self.settings.alexa.email),
            "ready": bool(self.snapshot().get("ready")),
        }

    def snapshot(self) -> dict[str, Any]:
        self._sync_config_from_disk()
        cfg = self.settings.alexa
        installed = self._installed()
        provider = cfg.provider if cfg.provider in ("alexapy", "local") else "alexapy"
        linked = self._cookie_present(cfg.email)
        enabled = bool(cfg.enabled)
        ready = bool(
            enabled
            and provider == "alexapy"
            and installed
            and linked
            and cfg.email
        )
        if provider == "local":
            message = (
                "Opção local (Matter) reservada para uma fase futura do roadmap. "
                "Por enquanto use o provedor Alexa na nuvem (AlexaPy)."
            )
        elif not installed:
            message = "AlexaPy não instalado. Rode: pip install -r requirements-alexa.txt"
        elif not cfg.email or not linked:
            message = (
                "Conta Amazon ainda não conectada. Rode: "
                "python scripts/alexa_login.py --email seu@email.com"
            )
        elif not enabled:
            message = (
                "Integração Echo/Alexa desligada. Ative abaixo para permitir que a "
                "Miko fale e execute ações no Echo (usa nuvem/Amazon)."
            )
        else:
            message = (
                f"Conectado como {cfg.email}. Pronto para falar e executar ações no Echo."
            )
        return {
            "enabled": enabled,
            "provider": provider,
            "providers": self._providers(installed),
            "email": cfg.email,
            "amazon_url": cfg.amazon_url,
            "default_device": cfg.default_device,
            "installed": installed,
            "linked": linked,
            "ready": ready,
            "devices": [device.public() for device in self._devices],
            "last_error": self._last_error,
            "audit": self._read_audit(12),
            "message": message,
        }

    # --------------------------------------------------------------- conexão

    async def _close_login(self, login: Any) -> None:
        if login is None:
            return
        try:
            result = login.close()
            if inspect.isawaitable(result):
                await result
        except Exception as exc:  # noqa: BLE001 - sessão pode pertencer a outro loop
            log.debug("alexa: falha ao fechar sessão antiga: %s", exc)

    async def _ensure_connection(self) -> tuple[Any, Any]:
        self._sync_config_from_disk()
        cfg = self.settings.alexa
        if not cfg.enabled:
            raise AlexaError(
                "A integração Echo/Alexa está desligada em Casa → Echo/Alexa."
            )
        provider = cfg.provider if cfg.provider in ("alexapy", "local") else "alexapy"
        if provider == "local":
            raise AlexaError(
                "O provedor local (Matter) ainda não foi implementado. "
                "Use o provedor Alexa na nuvem (AlexaPy) por enquanto."
            )
        if provider != "alexapy":
            raise AlexaError("Provedor Alexa desconhecido.")
        if not cfg.email:
            raise AlexaError(
                "Conta Amazon não configurada. Rode: "
                "python scripts/alexa_login.py --email seu@email.com"
            )
        if not self._cookie_present(cfg.email):
            raise AlexaError(
                "Sessão da Amazon não encontrada em data/alexa. "
                "Rode: python scripts/alexa_login.py --email seu@email.com"
            )
        loop = asyncio.get_running_loop()
        key = (cfg.email, cfg.amazon_url)
        if (
            self._login is not None
            and self._login_loop is loop
            and self._login_key == key
        ):
            session = getattr(self._login, "session", None)
            if session is None or not getattr(session, "closed", False):
                return self._login, self._alexapy

        if self._login is not None:
            await self._close_login(self._login)
        mod = self._import_alexapy()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / ".storage").mkdir(parents=True, exist_ok=True)
        login = mod.AlexaLogin(
            url=cfg.amazon_url,
            email=cfg.email,
            password="",
            outputpath=self._outputpath,
        )
        try:
            cookies = await login.load_cookie()
            if not cookies:
                raise AlexaError(
                    "Sessão da Amazon não encontrada ou inválida. "
                    "Rode scripts/alexa_login.py novamente."
                )
            await login.login()
            status = getattr(login, "status", None) or {}
            if not status.get("login_successful"):
                detail = (
                    status.get("error_message")
                    or status.get("login_failed")
                    or "sessão expirada"
                )
                raise AlexaError(
                    f"Não consegui autenticar na conta Amazon ({detail}). "
                    "Rode scripts/alexa_login.py novamente."
                )
        except Exception:
            await self._close_login(login)
            raise
        self._login = login
        self._alexapy = mod
        self._login_key = key
        self._login_loop = loop
        return login, mod

    async def _load_devices(self, login: Any, mod: Any) -> list[AlexaDeviceInfo]:
        raw = await mod.AlexaAPI.get_devices(login)
        infos: list[AlexaDeviceInfo] = []
        seen: set[str] = set()
        for item in raw or []:
            if not isinstance(item, dict):
                continue
            serial = str(
                item.get("serialNumber") or item.get("deviceSerialNumber") or ""
            ).strip()
            if not serial or serial in seen:
                continue
            seen.add(serial)
            name = str(
                item.get("name")
                or item.get("accountName")
                or item.get("friendlyName")
                or serial
            ).strip()
            infos.append(
                AlexaDeviceInfo(
                    serial=serial,
                    name=name,
                    device_type=str(
                        item.get("deviceType") or item.get("deviceTypeId") or "ECHO"
                    ),
                    family=str(item.get("deviceFamily") or ""),
                    account_name=str(item.get("accountName") or name),
                    online=item.get("online") is not False,
                )
            )
        self._devices = infos
        return infos

    def _find_device(self, query: str) -> AlexaDeviceInfo | None:
        needle = query.strip().casefold()
        if not needle:
            return None
        for device in self._devices:
            candidates = (device.serial, device.name, device.account_name)
            if any(needle == value.strip().casefold() for value in candidates if value):
                return device
        return None

    def _is_echo_like(self, device: AlexaDeviceInfo) -> bool:
        family = device.family.upper()
        if family in {"ECHO", "ROOK", "KNIGHT", "ECHO_SHOW", "ECHO_SPOT"}:
            return True
        return "echo" in device.name.casefold() or "echo" in device.account_name.casefold()

    def _default_device(self) -> AlexaDeviceInfo:
        requested = self.settings.alexa.default_device.strip()
        if requested:
            matched = self._find_device(requested)
            if matched is None:
                raise AlexaError(
                    f"Echo “{requested}” não encontrado na conta. "
                    "Atualize os dispositivos no painel Casa → Echo/Alexa."
                )
            return matched
        for device in self._devices:
            if self._is_echo_like(device):
                return device
        if self._devices:
            return self._devices[0]
        raise AlexaError(
            "Nenhum dispositivo Echo/Alexa encontrado na conta Amazon."
        )

    async def _api_for_action(self) -> tuple[Any, Any]:
        login, mod = await self._ensure_connection()
        if not self._devices:
            await self._load_devices(login, mod)
        api_device = self._default_device()
        api = mod.AlexaAPI(_ApiDevice(api_device), login)
        return api, api_device

    async def list_devices(self, refresh: bool = False) -> list[dict[str, Any]]:
        async with self._lock_for_loop():
            self._sync_config_from_disk()
            try:
                if refresh or not self._devices:
                    login, mod = await self._ensure_connection()
                    await self._load_devices(login, mod)
                self._last_error = ""
                return [device.public() for device in self._devices]
            except Exception as exc:
                msg = str(exc) if isinstance(exc, AlexaError) else (str(exc) or type(exc).__name__)
                self._last_error = msg
                if isinstance(exc, AlexaError):
                    raise
                raise AlexaError(msg) from exc

    # --------------------------------------------------------------- ações

    async def speak(self, message: str, device: str = "") -> str:
        clean = " ".join((message or "").split())
        if not clean:
            raise AlexaError("Escreva a mensagem que o Echo deve falar.")
        if len(clean) > MAX_MESSAGE_CHARS:
            raise AlexaError(
                f"Mensagem muito longa para o Echo (máx. {MAX_MESSAGE_CHARS} caracteres)."
            )
        async with self._lock_for_loop():
            detail = f"anúncio: {clean[:120]}"
            try:
                api, _ = await self._api_for_action()
                requested = (device or self.settings.alexa.default_device or "").strip()
                if requested:
                    target = self._find_device(requested)
                    if target is None:
                        raise AlexaError(
                            f"Echo “{requested}” não encontrado na conta. "
                            "Atualize os dispositivos no painel Casa → Echo/Alexa."
                        )
                    await api.send_announcement(
                        clean, method="speak", targets=[target.serial]
                    )
                    label = target.name
                else:
                    await api.send_announcement(
                        clean, method="speak", all_devices=True
                    )
                    label = "todos os Echoes"
                self._last_error = ""
                self._record_audit("speak", f"{label}: {clean[:120]}", ok=True)
                return f"Falei no Echo ({label}): “{clean}”."
            except Exception as exc:
                msg = str(exc) if isinstance(exc, AlexaError) else (str(exc) or type(exc).__name__)
                self._last_error = msg
                self._record_audit("speak", detail, ok=False, error=msg)
                if isinstance(exc, AlexaError):
                    raise
                raise AlexaError(f"Não consegui falar no Echo: {msg}") from exc

    async def run_routine(self, utterance: str) -> str:
        clean = " ".join((utterance or "").split())
        if not clean:
            raise AlexaError("Informe o nome da rotina Alexa.")
        if len(clean) > MAX_ROUTINE_CHARS:
            raise AlexaError(
                f"Nome de rotina muito longo (máx. {MAX_ROUTINE_CHARS} caracteres)."
            )
        async with self._lock_for_loop():
            try:
                api, _ = await self._api_for_action()
                await api.run_routine(clean)
                self._last_error = ""
                self._record_audit("routine", clean, ok=True)
                return f"Pedi ao Echo para executar a rotina “{clean}”."
            except Exception as exc:
                msg = str(exc) if isinstance(exc, AlexaError) else (str(exc) or type(exc).__name__)
                self._last_error = msg
                self._record_audit("routine", clean, ok=False, error=msg)
                if isinstance(exc, AlexaError):
                    raise
                raise AlexaError(f"Não consegui executar a rotina: {msg}") from exc

    async def set_volume(self, level: int) -> str:
        try:
            value = int(level)
        except (TypeError, ValueError) as exc:
            raise AlexaError("Informe o volume como número inteiro de 0 a 100.") from exc
        if not 0 <= value <= 100:
            raise AlexaError("O volume precisa ficar entre 0 e 100.")
        async with self._lock_for_loop():
            try:
                api, device = await self._api_for_action()
                await api.set_volume(value / 100.0)
                self._last_error = ""
                self._record_audit("volume", f"{device.name}: {value}%", ok=True)
                return f"Volume do Echo ({device.name}) em {value}%."
            except Exception as exc:
                msg = str(exc) if isinstance(exc, AlexaError) else (str(exc) or type(exc).__name__)
                self._last_error = msg
                self._record_audit("volume", f"{value}%", ok=False, error=msg)
                if isinstance(exc, AlexaError):
                    raise
                raise AlexaError(f"Não consegui ajustar o volume: {msg}") from exc

    async def stop(self) -> str:
        async with self._lock_for_loop():
            try:
                api, device = await self._api_for_action()
                await api.stop()
                self._last_error = ""
                self._record_audit("stop", device.name, ok=True)
                return f"Parei o áudio no Echo ({device.name})."
            except Exception as exc:
                msg = str(exc) if isinstance(exc, AlexaError) else (str(exc) or type(exc).__name__)
                self._last_error = msg
                self._record_audit("stop", "", ok=False, error=msg)
                if isinstance(exc, AlexaError):
                    raise
                raise AlexaError(f"Não consegui parar o Echo: {msg}") from exc

    # ------------------------------------------------------------- chat

    async def handle(self, text: str) -> AlexaResult | None:
        parsed = parse_alexa_command(text)
        if parsed is None:
            return None
        command, arg = parsed
        if not self.settings.alexa.enabled:
            return AlexaResult(
                "A integração Echo/Alexa está desligada. "
                "Ative em Casa → Echo/Alexa (usa nuvem/Amazon).",
                kind="error",
            )
        try:
            if command == "speak":
                reply = await self.speak(arg or "")
            elif command == "routine":
                reply = await self.run_routine(arg or "")
            elif command == "volume":
                reply = await self.set_volume(int(arg or 0))
            elif command == "stop":
                reply = await self.stop()
            else:
                return None
        except AlexaError as exc:
            return AlexaResult(
                f"Não consegui falar com o Echo: {exc}",
                kind="error",
                state=self.snapshot(),
            )
        return AlexaResult(reply, state=self.snapshot())
