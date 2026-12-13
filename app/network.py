"""Acesso pela rede local: HTTPS, pareamento e proteção das rotas."""

from __future__ import annotations

import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import Request, WebSocket
from fastapi.responses import Response

from . import certs
from .config import DATA_DIR, ROOT, Settings

COOKIE_NAME = "miko_session"
EXEMPT_PATHS = {
    "/",
    "/favicon.ico",
    "/manifest.webmanifest",
    "/sw.js",
    "/api/ping",
    "/api/auth/status",
    "/api/auth/pair",
    "/api/auth/logout",
}


@dataclass
class Pairing:
    code: str
    token: str
    expires_at: float


def _host_only(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    try:
        parsed = urlsplit(value if "://" in value else "//" + value)
        return (parsed.hostname or "").lower()
    except ValueError:
        return ""


def _is_private_host(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local


class NetworkManager:
    """Estado de pareamento, cookies e validação de Host/Origem."""

    def __init__(self, settings: Settings, state_file: Path | None = None) -> None:
        self.settings = settings
        self.cfg = settings.network
        self.state_file = Path(state_file) if state_file else DATA_DIR / "network.json"
        self._lock = threading.RLock()
        self._pairing: Pairing | None = None
        self._attempts: dict[str, list[float]] = {}
        self._ip_cache: tuple[float, str] | None = None
        self._state = self._load_state()
        self.mdns_active = False
        self.mdns_error: str | None = None

    # ------------------------------------------------------------------ estado

    def _default_state(self) -> dict[str, Any]:
        return {
            "secret": secrets.token_hex(32),
            "devices": [],
            "created_at": time.time(),
        }

    def _load_state(self) -> dict[str, Any]:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        if self.state_file.exists():
            try:
                data = json.loads(self.state_file.read_text(encoding="utf-8"))
                secret = data.get("secret") if isinstance(data, dict) else None
                if isinstance(secret, str) and len(secret) >= 32:
                    bytes.fromhex(secret)
                    data.setdefault("devices", [])
                    return data
            except (OSError, json.JSONDecodeError, ValueError):
                pass
        data = self._default_state()
        self._write_state(data)
        return data

    def _write_state(self, data: dict[str, Any]) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_name(self.state_file.name + ".tmp")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        tmp.replace(self.state_file)
        try:
            os.chmod(self.state_file, 0o600)
        except OSError:
            pass

    def _save(self) -> None:
        self._write_state(self._state)

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.enabled)

    def _resolve(self, value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else ROOT / path

    @property
    def certfile(self) -> Path:
        return self._resolve(self.cfg.certfile)

    @property
    def keyfile(self) -> Path:
        return self._resolve(self.cfg.keyfile)

    @property
    def certs_ready(self) -> bool:
        return self.certfile.is_file() and self.keyfile.is_file()

    @property
    def is_https(self) -> bool:
        return bool(self.cfg.https and self.certs_ready)

    def lan_ip(self) -> str:
        now = time.monotonic()
        if self._ip_cache and now - self._ip_cache[0] < 60:
            return self._ip_cache[1]
        ip = ""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.connect(("8.8.8.8", 80))
                ip = sock.getsockname()[0]
        except OSError:
            ip = ""
        if not ip or ip.startswith("127."):
            try:
                ip = socket.gethostbyname(socket.gethostname())
            except OSError:
                ip = ""
        if ip.startswith(("127.", "169.254.")):
            ip = ""
        self._ip_cache = (now, ip)
        return ip

    def urls(self) -> list[str]:
        port = self.settings.port
        if not self.enabled:
            return [f"http://127.0.0.1:{port}"]
        scheme = "https" if self.is_https else "http"
        hosts: list[str] = []
        hostname = (self.cfg.hostname or "").strip().rstrip(".")
        if self.mdns_active and hostname:
            hosts.append(hostname)
        ip = self.lan_ip()
        if ip and ip not in hosts:
            hosts.append(ip)
        return [f"{scheme}://{host}:{port}" for host in hosts]

    def allowed_hosts(self) -> set[str]:
        hosts = {"localhost", "127.0.0.1", "::1"}
        ip = self.lan_ip()
        if ip:
            hosts.add(ip)
        hostname = (self.cfg.hostname or "").strip().lower()
        if hostname:
            hosts.add(hostname)
        hosts.update(
            item.strip().lower()
            for item in self.cfg.allowed_hosts
            if item and item.strip()
        )
        return hosts

    def host_allowed(self, host: str) -> bool:
        if not self.enabled:
            return True
        value = _host_only(host)
        if not value:
            return False
        if value in self.allowed_hosts():
            return True
        return _is_private_host(value)

    def origin_allowed(self, origin: str) -> bool:
        if not origin:
            return True
        try:
            parsed = urlsplit(origin)
        except ValueError:
            return False
        if parsed.scheme not in ("http", "https"):
            return False
        if not self.host_allowed(parsed.hostname or ""):
            return False
        try:
            expected = parsed.port or (443 if parsed.scheme == "https" else 80)
        except ValueError:
            return False
        return expected == self.settings.port

    @staticmethod
    def client_is_local(host: str) -> bool:
        if not host:
            return False
        if host == "localhost":
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False

    # ------------------------------------------------------------------ cookies

    def _sign(self, device_id: str, expiry: int) -> str:
        secret = bytes.fromhex(str(self._state["secret"]))
        message = f"{device_id}.{expiry}".encode()
        return hmac.new(secret, message, hashlib.sha256).hexdigest()

    def make_cookie(self, device_id: str) -> tuple[str, int]:
        max_age = max(3600, int(self.cfg.session_days) * 86400)
        expiry = int(time.time()) + max_age
        return f"{device_id}.{expiry}.{self._sign(device_id, expiry)}", max_age

    def valid_cookie(self, value: str | None) -> dict[str, Any] | None:
        if not value:
            return None
        parts = value.split(".")
        if len(parts) != 3:
            return None
        device_id, expiry_text, signature = parts
        try:
            expiry = int(expiry_text)
        except ValueError:
            return None
        if expiry < int(time.time()):
            return None
        if not hmac.compare_digest(signature, self._sign(device_id, expiry)):
            return None
        with self._lock:
            for device in self._state.get("devices", []):
                if device.get("id") == device_id:
                    now = time.time()
                    if now - float(device.get("last_seen") or 0) > 60:
                        device["last_seen"] = now
                        self._save()
                    return dict(device)
        return None

    def set_cookie(self, response: Response, value: str, max_age: int) -> None:
        response.set_cookie(
            COOKIE_NAME,
            value,
            max_age=max_age,
            httponly=True,
            secure=self.is_https,
            samesite="strict",
            path="/",
        )

    def clear_cookie(self, response: Response) -> None:
        response.delete_cookie(COOKIE_NAME, path="/")

    # ------------------------------------------------------------------- rotas

    def status(self, request: Request) -> dict[str, Any]:
        local = self.client_is_local(request.client.host if request.client else "")
        paired = (
            not self.enabled
            or local
            or self.valid_cookie(request.cookies.get(COOKIE_NAME)) is not None
        )
        return {
            "required": self.enabled,
            "enabled": self.enabled,
            "paired": paired,
            "local": local,
            "network": self.enabled,
            "https": self.is_https,
            "certs_ready": self.certs_ready,
            "hostname": self.cfg.hostname,
            "mdns_active": self.mdns_active,
            "mdns_error": self.mdns_error,
            "port": self.settings.port,
            "urls": self.urls(),
        }

    def info(self, request: Request, include_pairing: bool = False) -> dict[str, Any]:
        local = self.client_is_local(request.client.host if request.client else "")
        pairing = self.active_pairing() if (include_pairing and local) else None
        return {
            **self.status(request),
            "devices": self.devices(),
            "lan_ip": self.lan_ip(),
            "cert": certs.status(self),
            "pairing": pairing,
            "session_days": self.cfg.session_days,
            "pairing_ttl": self.cfg.pairing_ttl,
        }

    def check_http(self, request: Request) -> tuple[int, str] | None:
        if not self.enabled:
            return None
        if not self.host_allowed(request.headers.get("host", "")):
            return 400, "Host não permitido. Use o endereço local da Miko."
        if self.client_is_local(request.client.host if request.client else ""):
            return None
        method = request.method.upper()
        if method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin", "")
            if origin and not self.origin_allowed(origin):
                return 403, "Origem não permitida."
            fetch_site = request.headers.get("sec-fetch-site", "")
            if fetch_site and fetch_site not in ("same-origin", "none"):
                return 403, "Requisição entre sites bloqueada."
        path = request.url.path
        if path in EXEMPT_PATHS or path.startswith("/static/"):
            return None
        if self.valid_cookie(request.cookies.get(COOKIE_NAME)) is None:
            return 401, "Pareie este aparelho para usar a Miko."
        return None

    def check_ws(self, ws: WebSocket) -> bool:
        if not self.enabled:
            return True
        if not self.host_allowed(ws.headers.get("host", "")):
            return False
        if self.client_is_local(ws.client.host if ws.client else ""):
            return True
        origin = ws.headers.get("origin", "")
        if origin and not self.origin_allowed(origin):
            return False
        return self.valid_cookie(ws.cookies.get(COOKIE_NAME)) is not None

    # --------------------------------------------------------------- pareamento

    def _prune_attempts(self, ip: str) -> list[float]:
        now = time.monotonic()
        window = max(30, int(self.cfg.pairing_window))
        attempts = [item for item in self._attempts.get(ip, []) if now - item < window]
        self._attempts[ip] = attempts
        return attempts

    def rate_limited(self, ip: str) -> tuple[bool, int]:
        attempts = self._prune_attempts(ip)
        limit = max(1, int(self.cfg.pairing_attempts))
        if len(attempts) < limit:
            return False, 0
        retry = int(max(0, max(30, int(self.cfg.pairing_window)) - (time.monotonic() - attempts[0])))
        return True, max(1, retry)

    def _record_attempt(self, ip: str) -> None:
        self._attempts.setdefault(ip, []).append(time.monotonic())

    def active_pairing(self) -> dict[str, Any] | None:
        pairing = self._pairing
        if pairing is None:
            return None
        remaining = int(pairing.expires_at - time.monotonic())
        if remaining <= 0:
            self._pairing = None
            return None
        return {
            "code": pairing.code,
            "token": pairing.token,
            "expires_in": remaining,
        }

    def pair_url(self, token: str) -> str:
        urls = self.urls()
        base = urls[0] if urls else f"http://127.0.0.1:{self.settings.port}"
        return base.rstrip("/") + "/#pair=" + token

    def start_pairing(self) -> dict[str, Any]:
        ttl = max(60, int(self.cfg.pairing_ttl))
        pairing = Pairing(
            code=f"{secrets.randbelow(1_000_000):06d}",
            token=secrets.token_urlsafe(24),
            expires_at=time.monotonic() + ttl,
        )
        self._pairing = pairing
        return {
            "code": pairing.code,
            "token": pairing.token,
            "expires_in": ttl,
            "urls": self.urls(),
            "qr_url": self.pair_url(pairing.token),
        }

    def pair(
        self,
        *,
        code: str = "",
        token: str = "",
        name: str = "",
        client_host: str = "",
        user_agent: str = "",
    ) -> tuple[dict[str, Any] | None, dict[str, Any], int]:
        limited, retry = self.rate_limited(client_host)
        if limited:
            return None, {
                "detail": "Muitas tentativas. Aguarde um pouco e tente de novo.",
                "retry_after": retry,
            }, 429
        with self._lock:
            pairing = self._pairing
            if pairing is None:
                return None, {"detail": "Nenhum pareamento ativo. Gere um código no PC."}, 400
            if pairing.expires_at <= time.monotonic():
                self._pairing = None
                return None, {"detail": "O código expirou. Gere outro no PC."}, 400
            supplied = (code or "").strip()
            supplied_token = (token or "").strip()
            valid = (
                supplied
                and hmac.compare_digest(supplied, pairing.code)
            ) or (
                supplied_token
                and hmac.compare_digest(supplied_token, pairing.token)
            )
            if not valid:
                self._record_attempt(client_host)
                return None, {"detail": "Código de pareamento inválido."}, 401
            self._pairing = None
            self._attempts.pop(client_host, None)
            device_id = secrets.token_hex(8)
            clean_name = re.sub(r"[^\w\s-]", "", name or "").strip()[:40] or "Aparelho"
            device = {
                "id": device_id,
                "name": clean_name,
                "created_at": time.time(),
                "last_seen": time.time(),
                "user_agent": (user_agent or "")[:200],
            }
            self._state.setdefault("devices", []).append(device)
            self._save()
            cookie, max_age = self.make_cookie(device_id)
            return {
                "device": self._public_device(device),
                "cookie": cookie,
                "max_age": max_age,
            }, {}, 200

    @staticmethod
    def _public_device(device: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": device.get("id", ""),
            "name": device.get("name", ""),
            "created_at": device.get("created_at", 0),
            "last_seen": device.get("last_seen", 0),
        }

    def devices(self) -> list[dict[str, Any]]:
        with self._lock:
            items = [dict(item) for item in self._state.get("devices", [])]
        return [
            self._public_device(item)
            for item in sorted(items, key=lambda item: item.get("created_at", 0))
        ]

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            before = len(self._state.get("devices", []))
            self._state["devices"] = [
                item
                for item in self._state.get("devices", [])
                if item.get("id") != device_id
            ]
            changed = len(self._state["devices"]) != before
            if changed:
                self._save()
            return changed

    def revoke_all(self) -> None:
        with self._lock:
            self._state["secret"] = secrets.token_hex(32)
            self._state["devices"] = []
            self._save()

    def revoke_from_cookie(self, value: str | None) -> bool:
        device = self.valid_cookie(value)
        if not device:
            return False
        return self.revoke(str(device["id"]))

    # --------------------------------------------------------------------- QR

    def qr_svg(self, url: str | None = None) -> bytes:
        try:
            import segno
        except ImportError as exc:
            raise RuntimeError("QR indisponível; instale segno (requirements-network.txt)") from exc
        if not url:
            pairing = self.active_pairing()
            if pairing:
                url = self.pair_url(pairing["token"])
            else:
                urls = self.urls()
                url = urls[0] if urls else f"http://127.0.0.1:{self.settings.port}"
        qr = segno.make(url, error="m")
        buffer = io.BytesIO()
        qr.save(buffer, kind="svg", scale=6, border=2, dark="#0b0712", light="#ffffff")
        return buffer.getvalue()

    def describe(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "https": self.is_https,
            "certs_ready": self.certs_ready,
            "hostname": self.cfg.hostname,
            "mdns_active": self.mdns_active,
            "port": self.settings.port,
            "urls": self.urls(),
        }
