"""Adaptador MQTT local para a casa inteligente (paho-mqtt opcional).

O broker e os tópicos ficam fixos na configuração do aparelho; a LLM nunca
escolhe tópico nem payload livre. O adaptador só publica as ações conhecidas
(ligar/desligar/alternar/brilho/trava/portão) nos tópicos configurados e mantém
o último estado recebido dos state topics em cache.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

from ..registry import Device
from .http import AdapterError, _dot, _format

log = logging.getLogger("miko.home.mqtt")

DEFAULT_PORT = 1883
DEFAULT_TLS_PORT = 8883
DEFAULT_KEEPALIVE = 30
DEFAULT_STATE_TTL = 30.0
DEFAULT_STATE_WAIT = 0.8


def _reason_code(reason: Any) -> int:
    """Normaliza o reason code do paho 1.x (int) e 2.x (ReasonCode)."""
    if reason is None:
        return 0
    if hasattr(reason, "is_failure"):
        if not reason.is_failure:
            return 0
        with contextlib.suppress(TypeError, ValueError):
            return int(getattr(reason, "value", 1))
        return 1
    try:
        return int(reason)
    except (TypeError, ValueError):
        return 0 if not reason else 1


class PahoMqttClient:
    """Wrapper fino para paho-mqtt 1.x/2.x com callbacks normalizados."""

    def __init__(self, mqtt_module: Any, client_id: str) -> None:
        self.on_connect: Callable[[Any], None] | None = None
        self.on_message: Callable[[str, bytes], None] | None = None
        self.on_disconnect: Callable[[Any], None] | None = None
        protocol = getattr(mqtt_module, "MQTTv311", 4)
        try:
            callback_api = mqtt_module.CallbackAPIVersion
            self._client = mqtt_module.Client(
                callback_api.VERSION2,
                client_id=client_id,
                protocol=protocol,
            )
        except (AttributeError, TypeError):
            self._client = mqtt_module.Client(
                client_id=client_id,
                protocol=protocol,
            )
        self._client.on_connect = self._handle_connect
        self._client.on_message = self._handle_message
        self._client.on_disconnect = self._handle_disconnect

    def _handle_connect(
        self,
        client: Any,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        if self.on_connect is not None:
            self.on_connect(reason_code)

    def _handle_message(self, client: Any, userdata: Any, message: Any) -> None:
        if self.on_message is not None:
            self.on_message(str(message.topic), bytes(message.payload or b""))

    def _handle_disconnect(self, client: Any, userdata: Any, *args: Any) -> None:
        if not self.on_disconnect:
            return
        reason = args[1] if len(args) >= 2 else (args[0] if args else 0)
        self.on_disconnect(reason)

    def connect(self, host: str, port: int, keepalive: int = DEFAULT_KEEPALIVE) -> None:
        self._client.connect(host, port, keepalive=keepalive)

    def loop_start(self) -> None:
        self._client.loop_start()

    def loop_stop(self) -> None:
        self._client.loop_stop()

    def disconnect(self) -> None:
        self._client.disconnect()

    def subscribe(self, topic: str, qos: int = 0) -> Any:
        return self._client.subscribe(topic, qos=qos)

    def publish(self, topic: str, payload: str, qos: int = 0) -> Any:
        return self._client.publish(topic, payload, qos=qos)

    def is_connected(self) -> bool:
        return bool(self._client.is_connected())

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        self._client.username_pw_set(username, password)

    def tls_set(self) -> None:
        self._client.tls_set()


class _BrokerSession:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        tls: bool,
        username: str,
        password: str,
        keepalive: int,
        timeout: float,
    ) -> None:
        self.host = host
        self.port = port
        self.tls = tls
        self.username = username
        self.password = password
        self.keepalive = keepalive
        self.timeout = timeout
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.ready = threading.Event()
        self.client: Any = None
        self.connect_error = ""
        self.last_error = ""
        self.devices: dict[str, Device] = {}
        self.states: dict[str, tuple[dict[str, Any], float]] = {}
        self.subscribed: set[str] = set()


def topic_matches(pattern: str, topic: str) -> bool:
    """Compara um filtro MQTT (+/#) com um tópico concreto."""
    pattern = (pattern or "").strip()
    topic = (topic or "").strip()
    if not pattern or not topic:
        return False
    pattern_parts = pattern.split("/")
    topic_parts = topic.split("/")
    for index, part in enumerate(pattern_parts):
        if part == "#":
            return True
        if index >= len(topic_parts) or (part != "+" and part != topic_parts[index]):
            return False
    return len(pattern_parts) == len(topic_parts)


def _coerce_state(key: str, value: Any, config: dict[str, Any]) -> Any:
    if key == "on":
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            lower = value.strip().lower()
            on_value = str(config.get("state_on") or config.get("payload_on") or "ON")
            off_value = str(config.get("state_off") or config.get("payload_off") or "OFF")
            if lower in {
                on_value.lower(),
                "true",
                "on",
                "1",
                "yes",
                "ligado",
                "ligada",
            }:
                return True
            if lower in {
                off_value.lower(),
                "false",
                "off",
                "0",
                "no",
                "desligado",
                "desligada",
            }:
                return False
        return bool(value)
    if key == "brightness":
        try:
            return max(0, min(100, round(float(value))))
        except (TypeError, ValueError):
            return value
    if key == "temperature":
        try:
            return float(value)
        except (TypeError, ValueError):
            return value
    if key in ("locked", "open", "online"):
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
    return value


def parse_mqtt_state(device_or_config: Device | dict[str, Any], payload: str) -> dict[str, Any]:
    """Converte o payload de um state topic em estado da casa."""
    config = (
        device_or_config.config
        if isinstance(device_or_config, Device)
        else device_or_config
    ) or {}
    raw = (payload or "").strip()
    if not raw:
        return {}
    data: Any = None
    with contextlib.suppress(json.JSONDecodeError, TypeError):
        data = json.loads(raw)

    state: dict[str, Any] = {}
    state_map = config.get("state_map")
    if isinstance(state_map, dict) and state_map:
        for key, path in state_map.items():
            path_text = str(path)
            value = _dot(data, path_text) if data is not None else None
            if value is None and data is None and path_text in ("", "."):
                value = raw
            if value is not None:
                state[str(key)] = _coerce_state(str(key), value, config)
        return state

    value: Any = data
    if isinstance(data, dict):
        for key in ("state", "power", "on", "status", "value"):
            if key in data:
                value = data[key]
                break
        for field in ("brightness", "temperature", "locked", "open", "online"):
            field_path = config.get(f"{field}_field") or field
            found = _dot(data, str(field_path))
            if found is not None:
                state[field] = _coerce_state(field, found, config)
    elif data is None:
        value = raw

    if value is not None:
        if isinstance(value, (bool, int, float)):
            state["on"] = _coerce_state("on", value, config)
        elif isinstance(value, str):
            lowered = value.strip().lower()
            on_value = str(config.get("state_on") or config.get("payload_on") or "ON")
            off_value = str(config.get("state_off") or config.get("payload_off") or "OFF")
            if lowered in {
                on_value.lower(),
                "true",
                "on",
                "1",
                "yes",
                "ligado",
                "ligada",
            }:
                state["on"] = True
            elif lowered in {
                off_value.lower(),
                "false",
                "off",
                "0",
                "no",
                "desligado",
                "desligada",
            }:
                state["on"] = False
    return state


class MqttAdapter:
    """Publica comandos e escuta state topics de um ou mais brokers locais."""

    def __init__(
        self,
        timeout: float = 3.0,
        allow_private: bool = True,
        allowlist: list[str] | None = None,
        *,
        client_factory: Callable[[str], Any] | None = None,
        mqtt_module: Any = None,
        state_wait: float = DEFAULT_STATE_WAIT,
        state_ttl: float = DEFAULT_STATE_TTL,
    ) -> None:
        self.timeout = max(1.0, float(timeout or 3.0))
        self.allow_private = bool(allow_private)
        self.allowlist = list(allowlist or [])
        self._client_factory = client_factory
        self._mqtt_module = mqtt_module
        self._state_wait = max(0.0, float(state_wait))
        self._state_ttl = max(1.0, float(state_ttl))
        self._sessions: dict[tuple[Any, ...], _BrokerSession] = {}
        self._sessions_lock = threading.RLock()
        self._latest: dict[str, dict[str, Any]] = {}
        self._latest_lock = threading.RLock()
        self._module_checked = mqtt_module is not None

    # --------------------------------------------------------------- ambiente

    def _load_mqtt(self) -> Any:
        if self._mqtt_module is not None:
            return self._mqtt_module
        if self._module_checked and self._client_factory is None:
            return None
        self._module_checked = True
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            return None
        self._mqtt_module = mqtt
        return mqtt

    def available(self) -> bool:
        if self._client_factory is not None:
            return True
        return self._load_mqtt() is not None

    def _new_client(self, client_id: str) -> Any:
        if self._client_factory is not None:
            return self._client_factory(client_id)
        mqtt_module = self._load_mqtt()
        if mqtt_module is None:
            raise AdapterError(
                "O MQTT precisa do paho-mqtt. Rode: pip install -r requirements-mqtt.txt"
            )
        return PahoMqttClient(mqtt_module, client_id)

    # ---------------------------------------------------------------- endereço

    def _broker_spec(
        self, device: Device
    ) -> tuple[tuple[Any, ...], str, int, bool, str, str, int]:
        config = device.config or {}
        raw = str(config.get("broker") or device.address or "").strip()
        if not raw:
            raise AdapterError(f"{device.name} não tem endereço do broker MQTT")
        tls = bool(config.get("tls")) or raw.lower().startswith("mqtts://")
        lowered = raw.lower()
        if lowered.startswith("mqtt://"):
            raw = raw[len("mqtt://") :]
        elif lowered.startswith("mqtts://"):
            raw = raw[len("mqtts://") :]
        if "@" in raw:
            raise AdapterError(
                "não coloque usuário/senha no endereço MQTT; use username e password_env"
            )
        raw = raw.strip().rstrip("/")
        port = int(config.get("port") or (DEFAULT_TLS_PORT if tls else DEFAULT_PORT))
        host = raw
        if raw.count(":") == 1:
            host_text, port_text = raw.rsplit(":", 1)
            host = host_text
            try:
                port = int(port_text)
            except ValueError as exc:
                raise AdapterError("porta do broker MQTT inválida") from exc
        elif raw.count(":") > 1:
            raise AdapterError("endereço MQTT inválido; use IP:porta")
        host = host.strip("[]").strip().lower()
        if not host:
            raise AdapterError(f"{device.name} não tem endereço do broker MQTT")
        if not 1 <= port <= 65535:
            raise AdapterError("porta do broker MQTT inválida")
        if host != "localhost":
            try:
                ip = ipaddress.ip_address(host)
            except ValueError as exc:
                raise AdapterError(
                    "use o IP local do broker MQTT (ex.: 192.168.0.10:1883), "
                    "não um nome de domínio"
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
                        f"o IP {ip} do broker MQTT não está na rede local permitida"
                    )
        username = str(config.get("username") or "")
        password_env = str(config.get("password_env") or "").strip()
        password = (
            os.environ.get(password_env, "")
            if password_env
            else str(config.get("password") or "")
        )
        keepalive = max(5, int(config.get("keepalive") or DEFAULT_KEEPALIVE))
        key = (host, port, bool(tls), username, password_env or password, keepalive)
        return key, host, port, bool(tls), username, password, keepalive

    def _session_for(self, device: Device) -> _BrokerSession:
        key, host, port, tls, username, password, keepalive = self._broker_spec(device)
        with self._sessions_lock:
            session = self._sessions.get(key)
            if session is None:
                session = _BrokerSession(
                    host=host,
                    port=port,
                    tls=tls,
                    username=username,
                    password=password,
                    keepalive=keepalive,
                    timeout=self.timeout,
                )
                self._sessions[key] = session
            session.devices[device.id] = device
            return session

    # --------------------------------------------------------------- conexão

    def _on_connect(self, session: _BrokerSession, reason: Any) -> None:
        code = _reason_code(reason)
        if code == 0:
            with session.cond:
                session.connect_error = ""
                session.last_error = ""
                session.ready.set()
                session.cond.notify_all()
            self._subscribe_all(session)
            return
        with session.cond:
            session.connect_error = f"o broker MQTT recusou a conexão (código {code})"
            session.ready.set()
            session.cond.notify_all()

    def _on_disconnect(self, session: _BrokerSession, reason: Any) -> None:
        with session.cond:
            session.ready.clear()
            session.subscribed.clear()
            code = _reason_code(reason)
            if code:
                session.last_error = f"MQTT desconectado (código {code})"
                log.warning("MQTT %s:%s: %s", session.host, session.port, session.last_error)
            session.cond.notify_all()

    def _on_message(self, session: _BrokerSession, topic: str, payload: Any) -> None:
        if isinstance(payload, (bytes, bytearray)):
            text = payload.decode("utf-8", "replace")
        else:
            text = str(payload or "")
        now = time.monotonic()
        with session.cond:
            for device in list(session.devices.values()):
                config = device.config or {}
                state_topic = str(config.get("state_topic") or "").strip()
                if not state_topic or not topic_matches(state_topic, topic):
                    continue
                parsed = parse_mqtt_state(device, text)
                if not parsed:
                    continue
                previous = session.states.get(device.id, ({}, 0.0))[0]
                merged = {**previous, **parsed}
                session.states[device.id] = (merged, now)
                with self._latest_lock:
                    self._latest[device.id] = dict(merged)
                session.cond.notify_all()

    def _subscribe_device(self, session: _BrokerSession, device: Device) -> None:
        config = device.config or {}
        state_topic = str(config.get("state_topic") or "").strip()
        if not state_topic:
            return
        with session.lock:
            if state_topic in session.subscribed or session.client is None:
                return
            client = session.client
            if not client.is_connected():
                return
            try:
                result = client.subscribe(state_topic, qos=int(config.get("state_qos") or 0))
            except Exception as exc:
                raise AdapterError(
                    f"não consegui assinar o tópico MQTT {state_topic}: {exc}"
                ) from exc
            if isinstance(result, tuple) and result and result[0] not in (0, None):
                raise AdapterError(
                    f"o broker MQTT recusou a assinatura de {state_topic} "
                    f"(código {result[0]})"
                )
            session.subscribed.add(state_topic)

    def _subscribe_all(self, session: _BrokerSession) -> None:
        with session.lock:
            devices = list(session.devices.values())
        for device in devices:
            try:
                self._subscribe_device(session, device)
            except AdapterError as exc:
                log.warning("MQTT: %s", exc)

    @staticmethod
    def _drop_client(client: Any) -> None:
        if client is None:
            return
        with contextlib.suppress(Exception):
            client.disconnect()
        loop_stop = getattr(client, "loop_stop", None)
        if callable(loop_stop):
            with contextlib.suppress(Exception):
                loop_stop()

    def _ensure_connected(self, session: _BrokerSession) -> None:
        with session.lock:
            client = session.client
            if client is not None and session.ready.is_set() and client.is_connected():
                return
            old_client = client
            session.client = None
            session.subscribed.clear()
        self._drop_client(old_client)
        client_id = f"miko-{uuid.uuid4().hex[:10]}"
        client = self._new_client(client_id)
        with session.lock:
            session.client = client
            session.ready.clear()
            session.connect_error = ""
            session.subscribed.clear()
            client.on_connect = lambda reason: self._on_connect(session, reason)
            client.on_message = lambda topic, payload: self._on_message(
                session, topic, payload
            )
            client.on_disconnect = lambda reason: self._on_disconnect(session, reason)
        try:
            if session.tls:
                tls_set = getattr(client, "tls_set", None)
                if callable(tls_set):
                    tls_set()
            if session.username:
                auth = getattr(client, "username_pw_set", None)
                if callable(auth):
                    auth(session.username, session.password or None)
            client.connect(session.host, session.port, keepalive=session.keepalive)
            client.loop_start()
        except Exception as exc:
            self._drop_client(client)
            raise AdapterError(
                f"não consegui conectar ao broker MQTT "
                f"{session.host}:{session.port}: {exc}"
            ) from exc
        if not session.ready.wait(timeout=min(self.timeout, 5.0)):
            self._drop_client(client)
            raise AdapterError(
                f"o broker MQTT {session.host}:{session.port} não respondeu a tempo"
            )
        if session.connect_error:
            error = session.connect_error
            self._drop_client(client)
            raise AdapterError(f"{session.host}:{session.port}: {error}")

    # --------------------------------------------------------------- operações

    def _wait_state(
        self, session: _BrokerSession, device_id: str, since: float, timeout: float
    ) -> dict[str, Any] | None:
        deadline = time.monotonic() + max(0.0, timeout)
        with session.cond:
            while True:
                entry = session.states.get(device_id)
                if entry and entry[1] >= since:
                    return dict(entry[0])
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                session.cond.wait(timeout=remaining)

    def _status_sync(self, device: Device) -> dict[str, Any]:
        session = self._session_for(device)
        self._ensure_connected(session)
        config = device.config or {}
        state_topic = str(config.get("state_topic") or "").strip()
        if not state_topic:
            return {"online": True}
        self._subscribe_device(session, device)
        now = time.monotonic()
        with session.lock:
            entry = session.states.get(device.id)
            if entry and now - entry[1] < self._state_ttl:
                return {"online": True, **entry[0]}
        since = time.monotonic()
        with session.lock:
            session.subscribed.discard(state_topic)
        self._subscribe_device(session, device)
        wait_seconds = self._state_wait
        with contextlib.suppress(TypeError, ValueError):
            wait_seconds = max(0.0, float(config.get("state_wait", wait_seconds)))
        state = self._wait_state(session, device.id, since, wait_seconds)
        if state is None:
            with session.lock:
                entry = session.states.get(device.id)
                state = dict(entry[0]) if entry else {}
        return {"online": True, **state}

    async def status(self, device: Device) -> dict[str, Any]:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._status_sync, device),
                timeout=max(3.0, self.timeout + 2.0),
            )
        except TimeoutError as exc:
            raise AdapterError("o broker MQTT não respondeu a tempo") from exc

    def _command_for(
        self, device: Device, action: str, value: Any
    ) -> tuple[str, str, int]:
        config = device.config or {}
        key = str(action or "").strip().lower()
        raw_topic = config.get(f"{key}_topic") or config.get("command_topic")
        if not raw_topic:
            raise AdapterError(
                f"{device.name} não tem command_topic configurado para MQTT"
            )
        variables = {"action": key, "value": value if value is not None else ""}
        topic = str(_format(str(raw_topic), variables))
        if f"{key}_payload" in config:
            template = config[f"{key}_payload"]
        elif key == "on":
            template = config.get("payload_on", "ON")
        elif key == "off":
            template = config.get("payload_off", "OFF")
        elif key == "toggle":
            template = config.get("payload_toggle", "TOGGLE")
        elif key == "brightness":
            template = config.get("brightness_payload", "{value}")
        elif key == "lock":
            template = config.get("payload_lock", "LOCK")
        elif key == "unlock":
            template = config.get("payload_unlock", "UNLOCK")
        elif key == "open":
            template = config.get("payload_open", "OPEN")
        elif key == "close":
            template = config.get("payload_close", "CLOSE")
        else:
            raise AdapterError(f"ação “{action}” não suportada pelo MQTT")
        formatted = _format(template, variables)
        if isinstance(formatted, str):
            payload = formatted
        else:
            payload = json.dumps(formatted, ensure_ascii=False)
        qos = int(config.get("qos") or 0)
        return topic, payload, qos

    def _execute_sync(self, device: Device, action: str, value: Any) -> None:
        session = self._session_for(device)
        self._ensure_connected(session)
        topic, payload, qos = self._command_for(device, action, value)
        config = device.config or {}
        if str(config.get("state_topic") or "").strip():
            self._subscribe_device(session, device)
        client = session.client
        if client is None:
            raise AdapterError("cliente MQTT não inicializado")
        try:
            info = client.publish(topic, payload, qos=qos)
        except Exception as exc:
            raise AdapterError(f"não consegui publicar em {topic}: {exc}") from exc
        rc = getattr(info, "rc", 0)
        if rc not in (0, None):
            raise AdapterError(f"o broker MQTT recusou a publicação (código {rc})")
        wait_publish = getattr(info, "wait_for_publish", None)
        if callable(wait_publish):
            try:
                wait_publish(timeout=self.timeout)
            except TypeError:
                wait_publish()
            except Exception as exc:
                raise AdapterError(f"a publicação MQTT não confirmou: {exc}") from exc
        if str(config.get("state_topic") or "").strip():
            with session.cond:
                session.states.pop(device.id, None)
                session.cond.notify_all()
            with self._latest_lock:
                self._latest.pop(device.id, None)

    async def execute(
        self, device: Device, action: str, value: Any = None
    ) -> None:
        try:
            await asyncio.wait_for(
                asyncio.to_thread(self._execute_sync, device, action, value),
                timeout=max(3.0, self.timeout + 2.0),
            )
        except TimeoutError as exc:
            raise AdapterError("o broker MQTT não respondeu a tempo") from exc

    # --------------------------------------------------------------- consulta

    def latest_state(self, device_id: str) -> dict[str, Any] | None:
        with self._latest_lock:
            state = self._latest.get(device_id)
            return dict(state) if state else None

    def status_info(self) -> dict[str, Any]:
        with self._sessions_lock:
            sessions = list(self._sessions.values())
        brokers: list[dict[str, Any]] = []
        for session in sessions:
            with session.lock:
                connected = bool(
                    session.client is not None
                    and session.ready.is_set()
                    and session.client.is_connected()
                )
                brokers.append(
                    {
                        "host": session.host,
                        "port": session.port,
                        "tls": session.tls,
                        "connected": connected,
                        "devices": len(session.devices),
                        "error": session.connect_error or session.last_error or "",
                    }
                )
        return {"available": self.available(), "brokers": brokers}

    def close(self) -> None:
        with self._sessions_lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for session in sessions:
            with session.lock:
                client = session.client
                session.client = None
                session.ready.clear()
                session.subscribed.clear()
            self._drop_client(client)
        with self._latest_lock:
            self._latest.clear()
