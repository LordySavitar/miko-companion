"""Web Push (VAPID) e histórico de notificações em segundo plano.

Chaves VAPID, assinaturas de aparelhos e histórico ficam em `data/` (fora do
git). O envio usa `pywebpush` + `cryptography`; se as bibliotecas não estiverem
instaladas, o serviço informa o motivo e o app continua funcionando sem push.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .config import DATA_DIR

MAX_SUBSCRIPTIONS = 20
MAX_HISTORY = 100
PUSH_TTL = 300


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _device_label(user_agent: str) -> str:
    ua = (user_agent or "").strip()
    if not ua:
        return "Aparelho"
    low = ua.lower()
    system = ""
    if "iphone" in low:
        system = "iPhone"
    elif "ipad" in low:
        system = "iPad"
    elif "android" in low:
        system = "Android"
    elif "windows" in low:
        system = "Windows"
    elif "macintosh" in low or "mac os" in low:
        system = "macOS"
    elif "linux" in low:
        system = "Linux"
    browser = ""
    if "edg/" in low or "edgios" in low:
        browser = "Edge"
    elif "firefox" in low:
        browser = "Firefox"
    elif "chrome" in low or "criOS" in low:
        browser = "Chrome"
    elif "safari" in low:
        browser = "Safari"
    parts = [part for part in (system, browser) if part]
    if parts:
        return " · ".join(parts)
    return ua[:60]


class PushService:
    def __init__(
        self,
        path: Path | None = None,
        key_path: Path | None = None,
        subject: str = "mailto:miko@localhost",
    ) -> None:
        self.path = path or (DATA_DIR / "push_subscriptions.json")
        self.key_path = key_path or (DATA_DIR / "vapid_private.pem")
        self.subject = subject
        self._lock = threading.RLock()
        self._subscriptions: list[dict[str, Any]] | None = None
        self._public_key: str | None = None

    # ------------------------------------------------------------- utilidades

    def reason_unavailable(self) -> str | None:
        if importlib.util.find_spec("pywebpush") is None:
            return "pywebpush não instalado (pip install -r requirements.txt)"
        if importlib.util.find_spec("cryptography") is None:
            return "cryptography não instalado (pip install -r requirements.txt)"
        return None

    def available(self) -> bool:
        return self.reason_unavailable() is None

    @staticmethod
    def _public_item(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(item.get("id") or ""),
            "label": _device_label(str(item.get("user_agent") or "")),
            "user_agent": str(item.get("user_agent") or "")[:160],
            "created_at": float(item.get("created_at") or 0),
            "last_seen": float(item.get("last_seen") or 0),
            "last_ok": float(item.get("last_ok") or 0),
            "last_error": str(item.get("last_error") or "")[:160],
        }

    # ------------------------------------------------------------- assinaturas

    def _load(self) -> list[dict[str, Any]]:
        if self._subscriptions is not None:
            return self._subscriptions
        items: list[dict[str, Any]] = []
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    raw = raw.get("subscriptions") or []
                if isinstance(raw, list):
                    for entry in raw:
                        if not isinstance(entry, dict):
                            continue
                        endpoint = str(entry.get("endpoint") or "").strip()
                        keys = entry.get("keys")
                        if not endpoint or not isinstance(keys, dict):
                            continue
                        items.append(
                            {
                                "id": str(
                                    entry.get("id")
                                    or hashlib.sha256(endpoint.encode()).hexdigest()[:12]
                                ),
                                "endpoint": endpoint,
                                "keys": {
                                    "p256dh": str(keys.get("p256dh") or ""),
                                    "auth": str(keys.get("auth") or ""),
                                },
                                "user_agent": str(entry.get("user_agent") or "")[:200],
                                "created_at": float(entry.get("created_at") or time.time()),
                                "last_seen": float(entry.get("last_seen") or 0),
                                "last_ok": float(entry.get("last_ok") or 0),
                                "last_error": str(entry.get("last_error") or "")[:160],
                            }
                        )
        except (OSError, json.JSONDecodeError):
            items = []
        self._subscriptions = items
        return items

    def _save(self) -> None:
        with self._lock:
            items = self._load()
            payload = {"subscriptions": items}
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                staging = self.path.with_suffix(self.path.suffix + ".tmp")
                staging.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                staging.replace(self.path)
            except OSError:
                pass

    def subscribe(self, subscription: dict[str, Any], user_agent: str = "") -> dict[str, Any]:
        if not isinstance(subscription, dict):
            raise TypeError("Assinatura de push inválida.")
        endpoint = str(subscription.get("endpoint") or "").strip()
        if not endpoint.startswith("https://") or len(endpoint) > 2000:
            raise ValueError("Endpoint de push inválido.")
        keys = subscription.get("keys")
        if not isinstance(keys, dict):
            keys = {}
        p256dh = str(keys.get("p256dh") or "").strip()
        auth = str(keys.get("auth") or "").strip()
        if not p256dh or not auth:
            raise ValueError("Chaves da assinatura de push ausentes.")
        now = time.time()
        with self._lock:
            items = self._load()
            existing = next((item for item in items if item["endpoint"] == endpoint), None)
            if existing is not None:
                existing.update(
                    {
                        "keys": {"p256dh": p256dh, "auth": auth},
                        "user_agent": (user_agent or existing.get("user_agent") or "")[:200],
                        "last_seen": now,
                        "last_error": "",
                    }
                )
                current = existing
            else:
                current = {
                    "id": hashlib.sha256(endpoint.encode()).hexdigest()[:12],
                    "endpoint": endpoint,
                    "keys": {"p256dh": p256dh, "auth": auth},
                    "user_agent": (user_agent or "")[:200],
                    "created_at": now,
                    "last_seen": now,
                    "last_ok": 0.0,
                    "last_error": "",
                }
                items.append(current)
                if len(items) > MAX_SUBSCRIPTIONS:
                    del items[: len(items) - MAX_SUBSCRIPTIONS]
            self._save()
            return self._public_item(current)

    def unsubscribe(self, endpoint: str) -> bool:
        target = (endpoint or "").strip()
        if not target:
            return False
        with self._lock:
            items = self._load()
            before = len(items)
            items[:] = [item for item in items if item["endpoint"] != target]
            if len(items) != before:
                self._save()
                return True
            return False

    def remove(self, subscription_id: str) -> bool:
        key = (subscription_id or "").strip()
        if not key:
            return False
        with self._lock:
            items = self._load()
            before = len(items)
            items[:] = [item for item in items if item["id"] != key]
            if len(items) != before:
                self._save()
                return True
            return False

    # ------------------------------------------------------------------ chaves

    def _ensure_key_file(self) -> Path:
        reason = self.reason_unavailable()
        if reason:
            raise RuntimeError(reason)
        with self._lock:
            if self.key_path.is_file():
                return self.key_path
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import ec

            private = ec.generate_private_key(ec.SECP256R1())
            pem = private.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
            self.key_path.parent.mkdir(parents=True, exist_ok=True)
            staging = self.key_path.with_suffix(self.key_path.suffix + ".tmp")
            staging.write_bytes(pem)
            staging.replace(self.key_path)
            try:
                self.key_path.chmod(0o600)
            except OSError:
                pass
            return self.key_path

    def public_key(self) -> str:
        if self._public_key is not None:
            return self._public_key
        key_path = self._ensure_key_file()
        from cryptography.hazmat.primitives import serialization

        private = serialization.load_pem_private_key(
            key_path.read_bytes(), password=None
        )
        raw = private.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint,
        )
        self._public_key = _b64url(raw)
        return self._public_key

    # ------------------------------------------------------------------ envio

    def _deliver(self, subscription: dict[str, Any], data: str, ttl: int) -> None:
        from pywebpush import webpush

        webpush(
            {"endpoint": subscription["endpoint"], "keys": dict(subscription["keys"])},
            data=data,
            vapid_private_key=str(self.key_path),
            vapid_claims={"sub": self.subject},
            ttl=ttl,
            timeout=10,
            headers={"Urgency": "normal"},
        )

    @staticmethod
    def _status_of(exc: Exception) -> int | None:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
        if status is None:
            status = getattr(exc, "status_code", None)
        try:
            return int(status) if status is not None else None
        except (TypeError, ValueError):
            return None

    def send(self, payload: dict[str, Any], *, ttl: int = PUSH_TTL) -> dict[str, Any]:
        result: dict[str, Any] = {"sent": 0, "failed": 0, "removed": 0, "errors": []}
        with self._lock:
            subscriptions = [dict(item) for item in self._load()]
        if not subscriptions:
            return result
        reason = self.reason_unavailable()
        if reason:
            result["errors"].append(reason)
            return result
        try:
            self._ensure_key_file()
            data = json.dumps(payload, ensure_ascii=False)
        except Exception as exc:  # noqa: BLE001 - push nunca derruba o servidor
            result["errors"].append(str(exc)[:160])
            return result
        gone_ids: set[str] = set()
        outcomes: dict[str, tuple[bool, str]] = {}
        for subscription in subscriptions:
            try:
                self._deliver(subscription, data, ttl)
                result["sent"] += 1
                outcomes[subscription["id"]] = (True, "")
            except Exception as exc:  # noqa: BLE001
                result["failed"] += 1
                status = self._status_of(exc)
                if status in (404, 410):
                    gone_ids.add(subscription["id"])
                else:
                    result["errors"].append(str(exc)[:160])
                outcomes[subscription["id"]] = (False, str(exc)[:160])
        now = time.time()
        with self._lock:
            items = self._load()
            changed = False
            if gone_ids:
                before = len(items)
                items[:] = [item for item in items if item["id"] not in gone_ids]
                result["removed"] = before - len(items)
                changed = changed or result["removed"] > 0
            for item in items:
                outcome = outcomes.get(item["id"])
                if outcome is None:
                    continue
                ok, error = outcome
                if ok:
                    item["last_ok"] = now
                    item["last_error"] = ""
                    changed = True
                elif error != item.get("last_error"):
                    item["last_error"] = error
                    changed = True
            if changed:
                self._save()
        return result

    def notify(
        self,
        title: str,
        body: str,
        *,
        tag: str | None = None,
        url: str = "/",
        kind: str = "routine",
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_title = " ".join((title or "").split())[:80] or "Miko"
        clean_body = " ".join((body or "").split())[:240] or "Você tem um lembrete."
        payload: dict[str, Any] = {
            "title": clean_title,
            "body": clean_body,
            "tag": (tag or f"miko-{kind}")[:64],
            "url": url or "/",
            "kind": kind,
            "ts": int(time.time()),
        }
        if data:
            payload["data"] = data
        return self.send(payload)

    def test(self) -> dict[str, Any]:
        if not self._load():
            return {
                "sent": 0,
                "failed": 0,
                "removed": 0,
                "errors": ["Nenhum aparelho inscrito. Ative as notificações primeiro."],
            }
        return self.notify(
            "Miko",
            "Notificações ativadas! Vou avisar suas rotinas e lembretes por aqui.",
            tag="miko-test",
            kind="test",
        )

    def describe(self) -> dict[str, Any]:
        reason = self.reason_unavailable()
        public_key = ""
        if reason is None:
            try:
                public_key = self.public_key()
            except Exception as exc:  # noqa: BLE001
                reason = str(exc)[:160]
        devices = [self._public_item(item) for item in self._load()]
        return {
            "available": reason is None,
            "reason": reason or "",
            "public_key": public_key,
            "subscriptions": len(devices),
            "devices": devices,
        }


class NotificationStore:
    """Histórico curto + outbox para avisar o que chegou enquanto o app estava fora."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (DATA_DIR / "notifications.json")
        self._lock = threading.RLock()
        self._items: list[dict[str, Any]] | None = None

    def _load(self) -> list[dict[str, Any]]:
        if self._items is not None:
            return self._items
        items: list[dict[str, Any]] = []
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    raw = raw.get("items") or []
                if isinstance(raw, list):
                    items = [item for item in raw if isinstance(item, dict)]
        except (OSError, json.JSONDecodeError):
            items = []
        self._items = items[-MAX_HISTORY:]
        return self._items

    def _save(self) -> None:
        with self._lock:
            items = self._load()
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                staging = self.path.with_suffix(self.path.suffix + ".tmp")
                staging.write_text(
                    json.dumps({"items": items}, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                staging.replace(self.path)
            except OSError:
                pass

    def record(
        self,
        title: str,
        body: str,
        *,
        kind: str = "routine",
        tag: str = "",
        via: str = "ws",
        ws_delivered: bool = True,
        ts: float | None = None,
    ) -> dict[str, Any]:
        item = {
            "id": uuid.uuid4().hex[:12],
            "ts": float(ts if ts is not None else time.time()),
            "title": " ".join((title or "").split())[:80] or "Miko",
            "body": " ".join((body or "").split())[:400],
            "kind": kind,
            "tag": tag,
            "via": via,
            "ws_delivered": bool(ws_delivered),
        }
        with self._lock:
            items = self._load()
            items.append(item)
            if len(items) > MAX_HISTORY:
                del items[: len(items) - MAX_HISTORY]
            self._save()
        return item

    def recent(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            items = self._load()
            return [dict(item) for item in reversed(items[-max(1, int(limit)) :])]

    def pending_ws(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            pending = [item for item in self._load() if not item.get("ws_delivered")]
            return [dict(item) for item in pending[: max(1, int(limit))]]

    def ack_ws(self, ids: list[str]) -> int:
        wanted = set(ids)
        if not wanted:
            return 0
        count = 0
        with self._lock:
            for item in self._load():
                if item.get("id") in wanted and not item.get("ws_delivered"):
                    item["ws_delivered"] = True
                    count += 1
            if count:
                self._save()
        return count

    def pending_count(self) -> int:
        with self._lock:
            return sum(1 for item in self._load() if not item.get("ws_delivered"))
