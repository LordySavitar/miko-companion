#!/usr/bin/env python
"""Simulador local de tomada/luz/fechadura para testar a casa sem hardware.

Exemplos:
    python scripts/fake_device.py --port 8791 --name "Tomada do cafÃ©"
    python scripts/fake_device.py --port 8792 --kind light --name "Luz da sala"
    python scripts/fake_device.py --port 8793 --kind lock --name "Porta da frente"

Fala o protocolo simples do Miko (/state e /action) e tambÃ©m Shelly (/status,
/relay/0, /light/0) e Tasmota (/cm?cmnd=Power...).
"""

from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class DeviceState:
    def __init__(self, name: str, kind: str) -> None:
        self.name = name
        self.kind = kind
        self.on = False
        self.brightness = 100
        self.locked = True
        self.open = False
        self.temperature = 22.0
        self.online = True

    def as_dict(self) -> dict[str, object]:
        data: dict[str, object] = {
            "name": self.name,
            "kind": self.kind,
            "online": self.online,
        }
        if self.kind in ("light", "plug", "heater"):
            data["on"] = self.on
        if self.kind == "light":
            data["brightness"] = self.brightness
        if self.kind == "lock":
            data["locked"] = self.locked
        if self.kind == "garage":
            data["open"] = self.open
        if self.kind in ("sensor", "heater"):
            data["temperature"] = self.temperature
        return data

    def apply(self, action: str, value: int | None = None) -> None:
        if action == "on":
            self.on = True
        elif action == "off":
            self.on = False
        elif action == "toggle":
            self.on = not self.on
        elif action == "brightness":
            self.on = True
            self.brightness = max(0, min(100, int(value if value is not None else 100)))
        elif action == "lock":
            self.locked = True
        elif action == "unlock":
            self.locked = False
        elif action == "open":
            self.open = True
        elif action == "close":
            self.open = False
        else:
            raise ValueError(f"aÃ§Ã£o desconhecida: {action}")


class Handler(BaseHTTPRequestHandler):
    server_version = "MikoFakeDevice/1.0"
    state: DeviceState

    def log_message(self, fmt: str, *args: object) -> None:
        if not getattr(self.server, "quiet", False):
            sys.stderr.write("fake-device: " + (fmt % args) + "\n")

    def _json(self, data: object, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _turn(self, query: dict[str, list[str]]) -> str:
        return (query.get("turn") or query.get("action") or [""])[0].lower()

    def _apply_turn(self, turn: str, value: int | None = None) -> bool:
        aliases = {
            "1": "on",
            "0": "off",
            "true": "on",
            "false": "off",
            "open": "open",
            "close": "close",
            "lock": "lock",
            "unlock": "unlock",
        }
        action = aliases.get(turn, turn)
        try:
            self.state.apply(action, value)
            return True
        except ValueError:
            return False

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        path = parts.path.rstrip("/") or "/"
        query = parse_qs(parts.query)

        if path in ("/", "/health"):
            self._json({"ok": True, "name": self.state.name, "kind": self.state.kind})
            return
        if path == "/state":
            self._json(self.state.as_dict())
            return
        if path == "/status":
            if self.state.kind == "lock":
                self._json({"locked": self.state.locked, "name": self.state.name})
            elif self.state.kind == "garage":
                self._json({"open": self.state.open, "name": self.state.name})
            elif self.state.kind == "light":
                self._json(
                    {
                        "name": self.state.name,
                        "relays": [{"ison": self.state.on}],
                        "lights": [
                            {"ison": self.state.on, "brightness": self.state.brightness}
                        ],
                    }
                )
            else:
                self._json(
                    {
                        "name": self.state.name,
                        "relays": [{"ison": self.state.on}],
                    }
                )
            return
        if path in ("/relay/0", "/light/0", "/lock/0", "/garage/0"):
            value = None
            if "brightness" in query:
                try:
                    value = int(query["brightness"][0])
                except (TypeError, ValueError):
                    value = None
            if path == "/light/0" and "brightness" in query:
                self._apply_turn("brightness", value)
            elif not self._apply_turn(self._turn(query), value):
                self._json({"ok": False, "error": "aÃ§Ã£o invÃ¡lida"}, 400)
                return
            self._json({"ok": True, **self.state.as_dict()})
            return
        if path == "/cm":
            cmnd = (query.get("cmnd") or [""])[0].strip()
            lowered = cmnd.lower()
            if lowered in ("power", ""):
                self._json({"POWER": "ON" if self.state.on else "OFF"})
                return
            if lowered in ("dimmer",):
                self._json({"Dimmer": self.state.brightness})
                return
            if lowered.startswith("power "):
                self._apply_turn(lowered.split(" ", 1)[1])
                self._json({"POWER": "ON" if self.state.on else "OFF"})
                return
            if lowered.startswith("dimmer "):
                try:
                    value = int(lowered.split(" ", 1)[1])
                except ValueError:
                    value = 100
                self._apply_turn("brightness", value)
                self._json({"Dimmer": self.state.brightness})
                return
            self._json({"WARNING": "comando desconhecido"}, 400)
            return
        self._json({"ok": False, "error": "caminho desconhecido"}, 404)

    def do_POST(self) -> None:
        parts = urlsplit(self.path)
        path = parts.path.rstrip("/") or "/"
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json({"ok": False, "error": "JSON invÃ¡lido"}, 400)
            return
        if path != "/action":
            self._json({"ok": False, "error": "caminho desconhecido"}, 404)
            return
        action = str(data.get("action") or "").lower()
        value = data.get("value")
        try:
            value = int(value) if value is not None else None
        except (TypeError, ValueError):
            value = None
        try:
            self.state.apply(action, value)
        except ValueError as exc:
            self._json({"ok": False, "error": str(exc)}, 400)
            return
        self._json({"ok": True, **self.state.as_dict()})


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulador de dispositivo da casa")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--name", default="Tomada do cafÃ©")
    parser.add_argument(
        "--kind",
        default="plug",
        choices=["plug", "light", "lock", "garage", "heater", "sensor"],
    )
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    Handler.state = DeviceState(args.name, args.kind)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.quiet = args.quiet  # type: ignore[attr-defined]
    print(
        f"simulador {args.kind} â€œ{args.name}â€ em http://{args.host}:{args.port}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
