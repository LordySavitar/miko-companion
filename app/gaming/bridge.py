"""Ponte HTTP local do Modo Gaming (só 127.0.0.1, autenticada por token)."""

from __future__ import annotations

import contextlib
import hmac
import ipaddress
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .protocol import GamingError

log = logging.getLogger("miko.gaming.bridge")

MAX_BODY_BYTES = 131072


def _is_loopback(host: str) -> bool:
    cleaned = str(host or "").strip().removeprefix("::ffff:")
    with contextlib.suppress(ValueError):
        return ipaddress.ip_address(cleaned.split("%", 1)[0]).is_loopback
    return False


class _GamingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        handler: type[BaseHTTPRequestHandler],
        bridge: Any,
    ) -> None:
        super().__init__(address, handler)
        self.bridge = bridge


class _GamingHandler(BaseHTTPRequestHandler):
    server_version = "MikoGaming/1.0"
    protocol_version = "HTTP/1.1"

    @property
    def bridge(self) -> Any:
        return self.server.bridge  # type: ignore[attr-defined]

    @property
    def service(self) -> Any:
        return self.bridge.service

    def log_message(self, fmt: str, *args: Any) -> None:
        log.debug("gaming http: " + fmt, *args)

    def _send_bytes(self, status: int, data: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            self.wfile.write(data)

    def _send(self, status: int, body: Any) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, data, "application/json; charset=utf-8")

    def _read_json(self) -> Any:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError as exc:
            raise GamingError("Content-Length inválido.") from exc
        if length < 0 or length > MAX_BODY_BYTES:
            raise GamingError("Corpo da requisição grande demais.")
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GamingError("JSON inválido.") from exc

    def _allowed(self) -> bool:
        if not _is_loopback(self.client_address[0]):
            self._send(403, {"ok": False, "error": "apenas clientes locais (loopback)"})
            return False
        token = str(self.headers.get("X-Miko-Token") or "").strip()
        if not token or not hmac.compare_digest(token, str(self.service.token)):
            self._send(401, {"ok": False, "error": "token inválido"})
            return False
        return True

    def _parts(self) -> list[str]:
        return [part for part in urlsplit(self.path).path.split("/") if part]

    def do_GET(self) -> None:
        if not self._allowed():
            return
        parts = self._parts()
        query = parse_qs(urlsplit(self.path).query)
        try:
            if parts == ["v1", "health"]:
                self._send(
                    200,
                    {
                        "ok": True,
                        "service": "miko-gaming",
                        "enabled": bool(self.service.enabled),
                    },
                )
                return
            if parts == ["v1", "commands"]:
                client_id = (query.get("client_id") or [""])[0]
                commands = self.service.pull_commands(client_id)
                self._send(200, {"ok": True, "commands": commands})
                return
            self._send(404, {"ok": False, "error": "rota não encontrada"})
        except GamingError as exc:
            self._send(400, {"ok": False, "error": str(exc)})
        except Exception:
            log.exception("gaming: erro no GET %s", self.path)
            self._send(500, {"ok": False, "error": "erro interno da ponte"})

    def do_POST(self) -> None:
        if not self._allowed():
            return
        parts = self._parts()
        try:
            body = self._read_json()
            if parts == ["v1", "register"]:
                result = self.service.register(body)
                self._send(200, result)
                return
            if not isinstance(body, dict):
                raise GamingError("O corpo precisa ser um objeto JSON.")
            if parts == ["v1", "tts"]:
                data, mime = self.service.synthesize_speech(str(body.get("text") or ""))
                self._send_bytes(200, data, mime)
                return
            if parts == ["v1", "state"]:
                self.service.update_state(str(body.get("client_id") or ""), body.get("state"))
                self._send(200, {"ok": True})
                return
            if parts == ["v1", "events"]:
                added = self.service.add_events(
                    str(body.get("client_id") or ""), body.get("events")
                )
                self._send(200, {"ok": True, "added": added})
                return
            if parts == ["v1", "heartbeat"]:
                self.service.heartbeat(str(body.get("client_id") or ""))
                self._send(200, {"ok": True})
                return
            if parts == ["v1", "result"]:
                result = self.service.report_result(body)
                self._send(200, result)
                return
            if parts == ["v1", "unregister"]:
                removed = self.service.unregister(str(body.get("client_id") or ""))
                self._send(200, {"ok": True, "removed": removed})
                return
            self._send(404, {"ok": False, "error": "rota não encontrada"})
        except GamingError as exc:
            self._send(400, {"ok": False, "error": str(exc)})
        except Exception:
            log.exception("gaming: erro no POST %s", self.path)
            self._send(500, {"ok": False, "error": "erro interno da ponte"})


class GamingBridge:
    """Servidor HTTP/JSON em 127.0.0.1 para mods e scripts de jogo."""

    def __init__(self, service: Any, host: str = "127.0.0.1", port: int = 8781) -> None:
        self.service = service
        self.host = host if _is_loopback(host) or host == "localhost" else "127.0.0.1"
        self.port = int(port)
        self.error = ""
        self.running = False
        self._server: _GamingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if self.running:
            return True
        self.error = ""
        try:
            server = _GamingHTTPServer((self.host, self.port), _GamingHandler, self)
        except OSError as exc:
            self.error = (
                f"não consegui abrir 127.0.0.1:{self.port} ({exc}). "
                "Escolha outra porta em Modo Jogo."
            )
            return False
        self.port = int(server.server_address[1])
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="miko-gaming-http",
            daemon=True,
        )
        thread.start()
        self._server = server
        self._thread = thread
        self.running = True
        return True

    def stop(self) -> None:
        server = self._server
        self._server = None
        if server is not None:
            with contextlib.suppress(Exception):
                server.shutdown()
            with contextlib.suppress(Exception):
                server.server_close()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            with contextlib.suppress(Exception):
                thread.join(2.0)
        self.running = False

    def status(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "host": self.host,
            "port": self.port,
            "url": f"http://{self.host}:{self.port}" if self.running else "",
            "error": self.error,
            "token": str(self.service.token),
        }
