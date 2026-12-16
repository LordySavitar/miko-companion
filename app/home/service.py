"""Serviço da casa: permissões, confirmação, execução e auditoria."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import DATA_DIR, Settings
from . import discovery, intents
from .adapters import (
    TV_ACTIONS,
    AdapterError,
    BleAdapter,
    FireTVAdapter,
    HttpAdapter,
    KasaAdapter,
    MqttAdapter,
)
from .registry import CRITICAL_ACTIONS, Device, Registry

log = logging.getLogger("miko.home")


@dataclass
class Pending:
    actions: list[dict[str, Any]]
    prompt: str
    expires_at: float
    scene_id: str | None = None


@dataclass
class HomeResult:
    reply: str
    kind: str = "home"
    needs_confirmation: bool = False
    prompt: str | None = None
    state: dict[str, Any] | None = None
    actions: list[dict[str, Any]] = field(default_factory=list)


class HomeService:
    def __init__(
        self,
        settings: Settings,
        registry: Registry | None = None,
        adapter: HttpAdapter | None = None,
        firetv_adapter: FireTVAdapter | None = None,
        mqtt_adapter: MqttAdapter | None = None,
        kasa_adapter: KasaAdapter | None = None,
        ble_adapter: BleAdapter | None = None,
    ) -> None:
        self.settings = settings.home
        self.registry = registry or Registry(DATA_DIR / "home.db")
        self.adapter = adapter or HttpAdapter(
            timeout=self.settings.timeout,
            allowlist=self.settings.allowlist,
            allow_private=self.settings.allow_private,
        )
        self.firetv = firetv_adapter or FireTVAdapter(
            timeout=max(8.0, float(self.settings.timeout)),
            allowlist=self.settings.allowlist,
            allow_private=self.settings.allow_private,
        )
        self.mqtt = mqtt_adapter or MqttAdapter(
            timeout=max(3.0, float(self.settings.timeout)),
            allowlist=self.settings.allowlist,
            allow_private=self.settings.allow_private,
        )
        self.kasa = kasa_adapter or KasaAdapter(
            timeout=max(2.0, float(self.settings.timeout)),
            allowlist=self.settings.allowlist,
            allow_private=self.settings.allow_private,
        )
        self.ble = ble_adapter or BleAdapter(
            timeout=max(5.0, float(self.settings.timeout) + 2.0),
            allowlist=self.settings.ble_allowlist,
        )
        self._pending: Pending | None = None
        self._lock: asyncio.Lock | None = None
        self._lock_loop: asyncio.AbstractEventLoop | None = None
        try:
            self.registry.ensure_default_scene()
        except Exception:
            log.exception("não consegui preparar a cena padrão")

    # ------------------------------------------------------------------ estado

    def describe(self) -> dict[str, Any]:
        return {
            "enabled": self.settings.enabled,
            "devices": len(self.registry.list_devices()),
            "rooms": self.registry.rooms(),
            "pending": self._pending is not None,
            "fake_device_url": self.settings.fake_device_url,
            "require_confirmation": self.settings.require_confirmation,
            "mqtt": self.mqtt.status_info(),
            "kasa": {"available": self.kasa.available()},
            "ble": self.ble.status_info(),
        }

    def snapshot(self) -> dict[str, Any]:
        pending = None
        if self._pending is not None:
            pending = {
                "prompt": self._pending.prompt,
                "expires_in": max(0, int(self._pending.expires_at - time.monotonic())),
            }
        devices: list[dict[str, Any]] = []
        for device in self.registry.list_devices():
            item = device.public()
            if device.adapter == "firetv":
                item["apps"] = self.firetv.apps_for(device)
            elif device.adapter == "mqtt":
                cached = self.mqtt.latest_state(device.id)
                if cached:
                    item["state"] = {**item.get("state", {}), **cached}
            devices.append(item)
        return {
            "enabled": self.settings.enabled,
            "devices": devices,
            "rooms": self.registry.rooms(),
            "scenes": self.registry.list_scenes(),
            "audit": self.registry.list_audit(40),
            "pending": pending,
            "fake_device_url": self.settings.fake_device_url,
            "require_confirmation": self.settings.require_confirmation,
            "mqtt": self.mqtt.status_info(),
            "kasa": {"available": self.kasa.available()},
            "ble": self.ble.status_info(),
        }

    def _adapter_for(self, device: Device) -> Any:
        if device.adapter == "firetv":
            return self.firetv
        if device.adapter == "mqtt":
            return self.mqtt
        if device.adapter in ("kasa", "tapo"):
            return self.kasa
        if device.adapter == "ble":
            return self.ble
        return self.adapter

    def audit(self, limit: int = 50) -> list[dict[str, Any]]:
        return self.registry.list_audit(limit)

    def _lock_for_loop(self) -> asyncio.Lock:
        """Um lock por event loop (testes usam vários asyncio.run)."""
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    # ------------------------------------------------------------------ entrada

    async def handle(self, text: str) -> HomeResult | None:
        if not self.settings.enabled:
            return None
        async with self._lock_for_loop():
            self._expire_pending()
            intent = intents.parse(text, self.registry)

            if self._pending is not None:
                if intent.kind == "confirm":
                    pending = self._pending
                    self._pending = None
                    return await self._execute_pending(pending)
                if intent.kind == "cancel":
                    self._pending = None
                    return HomeResult("Cancelado.", kind="cancelled")
                self._pending = None

            if intent.kind == "unknown":
                return None
            if intent.kind == "confirm":
                # Sem confirmação pendente, deixa o "sim" seguir para o agente/chat.
                return None
            if intent.kind == "cancel":
                return None
            if intent.kind == "clarify":
                return HomeResult(intent.reply or "Não entendi qual aparelho.", kind="clarify")
            if intent.kind == "status":
                return await self._status(intent.devices)
            if intent.kind == "all":
                return await self._all(intent.action or "off")
            if intent.kind == "scene":
                return await self._scene(intent.scene, confirmed=False)
            if intent.kind == "command":
                return await self._command(intent)
            return None

    # ----------------------------------------------------------------- comandos

    async def _command(self, intent: intents.Intent) -> HomeResult:
        actions: list[dict[str, Any]] = []
        for device in intent.devices:
            action, value = await self._prepare_action(
                device, intent.action or "", intent.value
            )
            problem = self._validate(device, action)
            if problem:
                return HomeResult(problem, kind="error")
            actions.append(
                {"device_id": device.id, "action": action, "value": value}
            )
        critical = any(
            self._is_critical(device, action["action"])
            for device, action in zip(intent.devices, actions, strict=False)
        )
        if critical and self.settings.require_confirmation:
            return self._ask_confirmation(actions)
        return await self._execute_actions(actions)

    async def _all(self, action: str) -> HomeResult:
        devices = [
            device
            for device in self.registry.list_devices()
            if self._supports(device, action)
        ]
        if not devices:
            return HomeResult(
                "Não há luzes ou tomadas cadastradas para isso.", kind="clarify"
            )
        actions = [
            {"device_id": device.id, "action": action, "value": None}
            for device in devices
        ]
        return await self._execute_actions(actions)

    async def _scene(self, scene_id: str, confirmed: bool = False) -> HomeResult:
        scene = self.registry.get_scene(scene_id)
        if not scene:
            return HomeResult("Essa cena não existe mais.", kind="error")
        actions = [dict(item) for item in scene.get("actions") or []]
        if not actions:
            return HomeResult(
                f"A cena “{scene['name']}” está vazia.", kind="clarify"
            )
        critical = self._actions_are_critical(actions)
        if critical and self.settings.require_confirmation and not confirmed:
            return self._ask_confirmation(actions, scene_id=scene_id)
        result = await self._execute_actions(actions)
        result.reply = f"Cena “{scene['name']}”: " + result.reply
        return result

    # ------------------------------------------------------------------ status

    async def _status(self, devices: list[Device]) -> HomeResult:
        lines: list[str] = []
        for device in devices:
            try:
                state = await self._adapter_for(device).status(device)
                if state:
                    self.registry.update_state(device.id, state)
                    device.state = state
            except AdapterError as exc:
                lines.append(f"Não consegui consultar {device.name}: {exc}")
                continue
            lines.append(self._format_status(device))
        reply = "\n".join(lines) if lines else "Não encontrei esses aparelhos."
        return HomeResult(reply, kind="status", state=self.snapshot())

    def _format_status(self, device: Device) -> str:
        state = device.state or {}
        feminine = device.kind in ("light", "plug", "lock")
        parts: list[str] = []
        if "on" in state:
            if state["on"]:
                parts.append("ligada" if feminine else "ligado")
            else:
                parts.append("desligada" if feminine else "desligado")
        if isinstance(state.get("brightness"), int):
            parts.append(f"brilho {state['brightness']}%")
        if "locked" in state:
            parts.append("trancada" if state["locked"] else "destrancada")
        if "open" in state:
            parts.append("aberto" if state["open"] else "fechado")
        if isinstance(state.get("temperature"), (int, float)):
            parts.append(f"{state['temperature']} °C")
        if isinstance(state.get("humidity"), (int, float)):
            parts.append(f"umidade {state['humidity']}%")
        if "value" in state and not isinstance(state["value"], bool):
            unit = str(state.get("unit") or "").strip()
            parts.append(f"{state['value']} {unit}".strip())
        if state.get("current_app"):
            parts.append(f"app {state['current_app']}")
        if state.get("online") is False:
            parts.append("offline")
        detail = ", ".join(parts) if parts else "sem estado conhecido"
        return f"{device.name} está {detail}."

    # ------------------------------------------------------------------ execução

    async def _execute_pending(self, pending: Pending) -> HomeResult:
        result = await self._execute_actions(pending.actions)
        if pending.scene_id:
            scene = self.registry.get_scene(pending.scene_id)
            if scene:
                result.reply = f"Cena “{scene['name']}”: " + result.reply
        return result

    async def _execute_actions(self, actions: list[dict[str, Any]]) -> HomeResult:
        expanded = self._expand_actions(actions)
        if not expanded:
            return HomeResult("Nada para fazer.", kind="clarify")

        done: list[str] = []
        failed: list[str] = []
        for item in expanded:
            device = self.registry.get_device(str(item.get("device_id") or ""))
            if device is None:
                failed.append("um aparelho que não existe mais")
                continue
            action = str(item.get("action") or "")
            value = item.get("value")
            problem = self._validate(device, action)
            if problem:
                failed.append(problem)
                continue
            try:
                await self._adapter_for(device).execute(device, action, value)
                state = await self._refresh(device)
                if not state or not (set(state) - {"online"}):
                    optimistic = self._optimistic_state(device, action, value)
                    if state.get("online") is not None:
                        optimistic.setdefault("online", state["online"])
                    state = optimistic
                    self.registry.update_state(device.id, state)
                self.registry.record_audit(
                    device.id,
                    action,
                    f"{action} {value if value is not None else ''}".strip(),
                    ok=True,
                )
                done.append(self._done_phrase(device, action, value))
            except Exception as exc:  # noqa: BLE001 - erro de um aparelho não derruba os outros
                log.warning("casa: %s falhou: %s", device.name, exc)
                self.registry.record_audit(
                    device.id,
                    action,
                    f"{action} {value if value is not None else ''}".strip(),
                    ok=False,
                    error=str(exc),
                )
                failed.append(f"{device.name}: {exc}")

        pieces: list[str] = []
        if done:
            pieces.append("Pronto: " + "; ".join(done) + ".")
        if failed:
            pieces.append("Não consegui: " + "; ".join(failed) + ".")
        reply = " ".join(pieces) if pieces else "Não consegui executar isso."
        return HomeResult(reply, kind="action", state=self.snapshot())

    def _expand_actions(self, actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        expanded: list[dict[str, Any]] = []
        for item in actions:
            if "all" in item:
                action = str(item["all"])
                for device in self.registry.list_devices():
                    if self._supports(device, action):
                        expanded.append(
                            {"device_id": device.id, "action": action, "value": None}
                        )
            elif item.get("device_id"):
                expanded.append(dict(item))
        return expanded

    async def _refresh(self, device: Device) -> dict[str, Any]:
        try:
            state = await self._adapter_for(device).status(device)
        except Exception:  # noqa: BLE001 - estado é melhor esforço
            return {}
        if state:
            self.registry.update_state(device.id, state)
            device.state = state
        return state

    async def _prepare_action(
        self, device: Device, action: str, value: Any
    ) -> tuple[str, Any]:
        if action not in ("brightness_up", "brightness_down"):
            return action, value
        state = device.state or {}
        current = state.get("brightness")
        if not isinstance(current, int):
            state = await self._refresh(device)
            current = state.get("brightness", 100)
        delta = int(value or 10)
        if action == "brightness_up":
            return "brightness", max(0, min(100, int(current) + delta))
        return "brightness", max(0, min(100, int(current) - delta))

    def _optimistic_state(
        self, device: Device, action: str, value: Any
    ) -> dict[str, Any]:
        state = dict(device.state or {})
        if action == "on":
            state["on"] = True
        elif action == "off":
            state["on"] = False
        elif action == "brightness":
            state["on"] = True
            state["brightness"] = int(value or 0)
        elif action == "lock":
            state["locked"] = True
        elif action == "unlock":
            state["locked"] = False
        elif action == "open":
            state["open"] = True
        elif action == "close":
            state["open"] = False
        elif action == "launch_app" and value is not None:
            state["online"] = True
            state["current_app"] = str(value)
        elif action in TV_ACTIONS:
            state["online"] = True
        return state

    # --------------------------------------------------------------- confirmação

    def _ask_confirmation(
        self, actions: list[dict[str, Any]], scene_id: str | None = None
    ) -> HomeResult:
        prompt = self._confirmation_prompt(actions)
        self._pending = Pending(
            actions=actions,
            prompt=prompt,
            expires_at=time.monotonic() + max(10, int(self.settings.confirmation_ttl)),
            scene_id=scene_id,
        )
        return HomeResult(
            prompt,
            kind="confirm",
            needs_confirmation=True,
            prompt=prompt,
            state=self.snapshot(),
            actions=actions,
        )

    def _confirmation_prompt(self, actions: list[dict[str, Any]]) -> str:
        phrases: list[str] = []
        for item in self._expand_actions(actions):
            device = self.registry.get_device(str(item.get("device_id") or ""))
            if device is None:
                continue
            phrases.append(self._critical_phrase(device, str(item.get("action") or "")))
        if not phrases:
            phrases.append("executar essa ação")
        return "Isso vai " + ", ".join(phrases) + ". Confirma? (sim/não)"

    def _critical_phrase(self, device: Device, action: str) -> str:
        verbs = {
            "lock": "trancar",
            "unlock": "destrancar",
            "open": "abrir",
            "close": "fechar",
        }
        return f"{verbs.get(action, action)} {device.name}"

    def _expire_pending(self) -> None:
        if self._pending is not None and self._pending.expires_at <= time.monotonic():
            self._pending = None

    # --------------------------------------------------------------- validação

    def _supports(self, device: Device, action: str) -> bool:
        capabilities = set(device.capabilities or [])
        if action in ("on", "off", "toggle"):
            return "on_off" in capabilities or device.kind in ("light", "plug", "heater")
        if action == "brightness":
            return "brightness" in capabilities
        if action in ("lock", "unlock"):
            return "lock" in capabilities or device.kind == "lock"
        if action in ("open", "close"):
            return "open_close" in capabilities or device.kind == "garage"
        if action in TV_ACTIONS:
            if action == "launch_app":
                return (
                    "apps" in capabilities
                    or device.kind == "tv"
                    or device.adapter == "firetv"
                )
            return (
                "media" in capabilities
                or device.kind == "tv"
                or device.adapter == "firetv"
            )
        return action == "status"

    def _validate(self, device: Device, action: str) -> str | None:
        if not self._supports(device, action):
            return f"{device.name} não aceita a ação “{action}”."
        return None

    def _is_critical(self, device: Device, action: str) -> bool:
        return device.critical or action in CRITICAL_ACTIONS

    def _actions_are_critical(self, actions: list[dict[str, Any]]) -> bool:
        for item in self._expand_actions(actions):
            device = self.registry.get_device(str(item.get("device_id") or ""))
            if device is not None and self._is_critical(device, str(item.get("action") or "")):
                return True
        return False

    # ------------------------------------------------------------------- API

    async def action(
        self,
        device_id: str,
        action: str,
        value: Any = None,
        confirmed: bool = False,
    ) -> HomeResult:
        async with self._lock_for_loop():
            self._expire_pending()
            device = self.registry.get_device(device_id)
            if device is None:
                return HomeResult("Esse aparelho não existe mais.", kind="error")
            action, value = await self._prepare_action(device, action, value)
            problem = self._validate(device, action)
            if problem:
                return HomeResult(problem, kind="error")
            item = {"device_id": device.id, "action": action, "value": value}
            if (
                self._is_critical(device, action)
                and self.settings.require_confirmation
                and not confirmed
            ):
                return self._ask_confirmation([item])
            return await self._execute_actions([item])

    async def confirm(self, accept: bool) -> HomeResult:
        async with self._lock_for_loop():
            self._expire_pending()
            pending = self._pending
            self._pending = None
            if pending is None:
                return HomeResult("Não há nada pendente.", kind="clarify")
            if not accept:
                return HomeResult("Cancelado.", kind="cancelled")
            return await self._execute_pending(pending)

    async def run_scene(self, scene_id: str, confirmed: bool = False) -> HomeResult:
        async with self._lock_for_loop():
            self._expire_pending()
            return await self._scene(scene_id, confirmed=confirmed)

    async def add_device(self, **kwargs: Any) -> Device:
        async with self._lock_for_loop():
            return self.registry.add_device(**kwargs)

    async def remove_device(self, device_id: str) -> bool:
        async with self._lock_for_loop():
            return self.registry.remove_device(device_id)

    async def discover(self) -> dict[str, Any]:
        if not self.settings.enabled:
            return {
                "supported": False,
                "devices": [],
                "brokers": [],
                "warnings": [],
                "message": "A casa inteligente está desativada nas configurações.",
            }
        timeout = max(0.3, float(getattr(self.settings, "discovery_timeout", 2.0)))
        result = await asyncio.to_thread(
            discovery.discover,
            timeout,
            allowlist=self.settings.allowlist,
            allow_private=self.settings.allow_private,
            ble_allowlist=self.settings.ble_allowlist,
        )
        discovery.mark_known(result, self.registry.list_devices())
        result["mqtt_available"] = self.mqtt.available()
        result["kasa_available"] = self.kasa.available()
        result["ble_available"] = self.ble.available()
        result["ble_allowlist"] = self.ble.allowlist
        return result

    def set_ble_allowlist(self, values: list[str]) -> list[str]:
        cleaned = self.ble.set_allowlist(values)
        self.settings.ble_allowlist = cleaned
        return cleaned

    def close(self) -> None:
        self.mqtt.close()

    def _done_phrase(self, device: Device, action: str, value: Any) -> str:
        if action == "on":
            verb = "acendi" if device.kind == "light" else "liguei"
            return f"{verb} {device.name}"
        if action == "off":
            verb = "apaguei" if device.kind == "light" else "desliguei"
            return f"{verb} {device.name}"
        if action == "brightness":
            return f"deixei {device.name} em {value}%"
        if action == "toggle":
            return f"alternei {device.name}"
        if action == "lock":
            return f"tranquei {device.name}"
        if action == "unlock":
            return f"destranquei {device.name}"
        if action == "open":
            return f"abri {device.name}"
        if action == "close":
            return f"fechei {device.name}"
        phrases = {
            "play_pause": "pausei/continuei",
            "next": "avancei",
            "previous": "voltei",
            "stop": "parei",
            "home": "fui para a tela inicial",
            "back": "voltei",
            "up": "movi para cima",
            "down": "movi para baixo",
            "left": "movi para a esquerda",
            "right": "movi para a direita",
            "select": "selecionei",
            "volume_up": "aumentei o volume",
            "volume_down": "abaixei o volume",
            "mute": "alternei o mudo",
            "power": "alternei o power",
        }
        if action == "launch_app":
            return f"abri {value} em {device.name}"
        if action in phrases:
            return f"{phrases[action]} em {device.name}"
        return f"executei {action} em {device.name}"
