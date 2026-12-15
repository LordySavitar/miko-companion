"""Registro local de dispositivos, cenas e auditoria da casa."""

from __future__ import annotations

import json
import re
import sqlite3
import time
import unicodedata
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

CAPABILITIES_BY_KIND: dict[str, list[str]] = {
    "light": ["on_off", "brightness"],
    "plug": ["on_off"],
    "lock": ["lock"],
    "garage": ["open_close"],
    "heater": ["on_off", "temperature"],
    "sensor": ["status"],
    "generic": ["on_off"],
    "tv": ["media", "apps", "status"],
}

CRITICAL_KINDS = {"lock", "garage", "heater", "stove"}
CRITICAL_ACTIONS = {"lock", "unlock", "open", "close"}

ROOM_WORDS = {
    "sala",
    "quarto",
    "cozinha",
    "banheiro",
    "garagem",
    "entrada",
    "varanda",
    "escritorio",
    "corredor",
    "lavanderia",
    "despensa",
    "quintal",
    "jardim",
    "suite",
}

CONNECTORS = {
    "a",
    "o",
    "as",
    "os",
    "de",
    "da",
    "do",
    "das",
    "dos",
    "em",
    "no",
    "na",
    "nos",
    "nas",
    "para",
    "pra",
    "por",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    room TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'plug',
    adapter TEXT NOT NULL DEFAULT 'http',
    address TEXT NOT NULL DEFAULT '',
    capabilities TEXT NOT NULL DEFAULT '[]',
    config TEXT NOT NULL DEFAULT '{}',
    state TEXT NOT NULL DEFAULT '{}',
    trusted INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0,
    last_seen REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS aliases (
    alias TEXT NOT NULL,
    device_id TEXT NOT NULL,
    UNIQUE(alias, device_id)
);

CREATE INDEX IF NOT EXISTS idx_aliases_device ON aliases(device_id);

CREATE TABLE IF NOT EXISTS scenes (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]',
    actions TEXT NOT NULL DEFAULT '[]',
    created_at REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    device_id TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    ok INTEGER NOT NULL DEFAULT 1,
    error TEXT NOT NULL DEFAULT ''
);
"""


def normalize(text: str) -> str:
    """Minúsculas, sem acentos e sem pontuação; serve para apelidos e comandos."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _loads(value: str, default: Any) -> Any:
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


@dataclass
class Device:
    id: str
    name: str
    room: str = ""
    kind: str = "plug"
    adapter: str = "http"
    address: str = ""
    capabilities: list[str] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)
    trusted: bool = True
    created_at: float = 0.0
    updated_at: float = 0.0
    last_seen: float = 0.0

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Device:
        return cls(
            id=row["id"],
            name=row["name"],
            room=row["room"],
            kind=row["kind"],
            adapter=row["adapter"],
            address=row["address"],
            capabilities=_loads(row["capabilities"], []),
            config=_loads(row["config"], {}),
            state=_loads(row["state"], {}),
            trusted=bool(row["trusted"]),
            created_at=float(row["created_at"] or 0),
            updated_at=float(row["updated_at"] or 0),
            last_seen=float(row["last_seen"] or 0),
        )

    @property
    def critical(self) -> bool:
        return self.kind in CRITICAL_KINDS

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "room": self.room,
            "kind": self.kind,
            "adapter": self.adapter,
            "address": self.address,
            "capabilities": list(self.capabilities),
            "state": dict(self.state),
            "trusted": self.trusted,
            "last_seen": self.last_seen,
        }


class Registry:
    """SQLite simples, sem ORM, com apelidos e histórico de ações."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._init()
        self.ensure_default_scene()

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init(self) -> None:
        with self._db() as conn:
            conn.executescript(SCHEMA)

    # ------------------------------------------------------------- dispositivos

    def add_device(
        self,
        name: str,
        room: str = "",
        kind: str = "plug",
        adapter: str = "http",
        address: str = "",
        capabilities: list[str] | None = None,
        config: dict[str, Any] | None = None,
        aliases: list[str] | None = None,
        trusted: bool = True,
    ) -> Device:
        name = " ".join((name or "").split())
        if not name:
            raise ValueError("o dispositivo precisa de um nome")
        device_id = uuid.uuid4().hex[:10]
        now = time.time()
        caps = list(capabilities) if capabilities is not None else list(
            CAPABILITIES_BY_KIND.get(kind, ["on_off"])
        )
        device = Device(
            id=device_id,
            name=name,
            room=" ".join((room or "").split()),
            kind=kind or "plug",
            adapter=adapter or "http",
            address=(address or "").strip().rstrip("/"),
            capabilities=caps,
            config=dict(config or {}),
            state={},
            trusted=bool(trusted),
            created_at=now,
            updated_at=now,
        )
        with self._db() as conn:
            conn.execute(
                "INSERT INTO devices (id, name, room, kind, adapter, address, "
                "capabilities, config, state, trusted, created_at, updated_at, last_seen) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    device.id,
                    device.name,
                    device.room,
                    device.kind,
                    device.adapter,
                    device.address,
                    json.dumps(device.capabilities, ensure_ascii=False),
                    json.dumps(device.config, ensure_ascii=False),
                    "{}",
                    1 if device.trusted else 0,
                    now,
                    now,
                    0.0,
                ),
            )
        forms = [*(aliases or []), *_alias_forms(device)]
        for alias in forms:
            self.add_alias(alias, device_id)
        return device

    def add_alias(self, alias: str, device_id: str) -> None:
        key = normalize(alias)
        if not key:
            return
        with self._db() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO aliases (alias, device_id) VALUES (?, ?)",
                (key, device_id),
            )

    def list_devices(self) -> list[Device]:
        with self._db() as conn:
            rows = conn.execute("SELECT * FROM devices ORDER BY room, name").fetchall()
        return [Device.from_row(row) for row in rows]

    def get_device(self, device_id: str) -> Device | None:
        with self._db() as conn:
            row = conn.execute(
                "SELECT * FROM devices WHERE id = ?", (device_id,)
            ).fetchone()
        return Device.from_row(row) if row else None

    def resolve(self, target: str) -> list[Device]:
        """Resolve um apelido/sala para dispositivos, do mais específico ao genérico."""
        key = normalize(target)
        if not key:
            return []
        with self._db() as conn:
            exact = conn.execute(
                "SELECT d.* FROM devices d JOIN aliases a ON a.device_id = d.id "
                "WHERE a.alias = ? ORDER BY d.name",
                (key,),
            ).fetchall()
            if exact:
                return [Device.from_row(row) for row in exact]
            rows = conn.execute(
                "SELECT a.alias, d.* FROM devices d JOIN aliases a ON a.device_id = d.id"
            ).fetchall()
        key_tokens = set(key.split())
        scored: list[tuple[int, Device]] = []
        seen: set[str] = set()
        for row in rows:
            alias = row["alias"]
            if not alias:
                continue
            device = Device.from_row(row)
            if device.id in seen:
                continue
            alias_tokens = set(alias.split())
            extra = key_tokens - alias_tokens - CONNECTORS
            # "luz do banheiro" não pode casar com o apelido genérico "luz"
            # quando o banheiro não é o cômodo do aparelho.
            if extra & ROOM_WORDS:
                continue
            if alias in key or key in alias:
                scored.append((len(alias), device))
                seen.add(device.id)
        scored.sort(key=lambda item: item[0], reverse=True)
        return [device for _, device in scored]

    def update_state(self, device_id: str, state: dict[str, Any]) -> None:
        now = time.time()
        with self._db() as conn:
            conn.execute(
                "UPDATE devices SET state = ?, last_seen = ?, updated_at = ? WHERE id = ?",
                (json.dumps(state, ensure_ascii=False), now, now, device_id),
            )

    def remove_device(self, device_id: str) -> bool:
        with self._db() as conn:
            conn.execute("DELETE FROM aliases WHERE device_id = ?", (device_id,))
            cursor = conn.execute("DELETE FROM devices WHERE id = ?", (device_id,))
        return cursor.rowcount > 0

    def rooms(self) -> list[str]:
        with self._db() as conn:
            rows = conn.execute(
                "SELECT DISTINCT room FROM devices WHERE room != '' ORDER BY room"
            ).fetchall()
        return [row["room"] for row in rows]

    # -------------------------------------------------------------------- cenas

    def add_scene(
        self, name: str, actions: list[dict[str, Any]], aliases: list[str] | None = None
    ) -> dict[str, Any]:
        scene_id = uuid.uuid4().hex[:10]
        now = time.time()
        forms = [name, *(aliases or [])]
        with self._db() as conn:
            conn.execute(
                "INSERT INTO scenes (id, name, aliases, actions, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    scene_id,
                    name,
                    json.dumps([normalize(item) for item in forms if normalize(item)], ensure_ascii=False),
                    json.dumps(actions, ensure_ascii=False),
                    now,
                ),
            )
        return {
            "id": scene_id,
            "name": name,
            "actions": actions,
            "created_at": now,
        }

    def list_scenes(self) -> list[dict[str, Any]]:
        with self._db() as conn:
            rows = conn.execute("SELECT * FROM scenes ORDER BY name").fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "aliases": _loads(row["aliases"], []),
                "actions": _loads(row["actions"], []),
                "created_at": float(row["created_at"] or 0),
            }
            for row in rows
        ]

    def get_scene(self, scene_id: str) -> dict[str, Any] | None:
        with self._db() as conn:
            row = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "name": row["name"],
            "aliases": _loads(row["aliases"], []),
            "actions": _loads(row["actions"], []),
            "created_at": float(row["created_at"] or 0),
        }

    def find_scene(self, text: str) -> dict[str, Any] | None:
        key = normalize(text)
        if not key:
            return None
        for scene in self.list_scenes():
            names = [scene["name"], *(scene.get("aliases") or [])]
            if any(normalize(name) == key for name in names):
                return scene
        return None

    def ensure_default_scene(self) -> None:
        if self.find_scene("boa noite"):
            return
        self.add_scene(
            "boa noite",
            [{"all": "off"}],
            aliases=["hora de dormir", "vamos dormir"],
        )

    # ---------------------------------------------------------------- auditoria

    def record_audit(
        self,
        device_id: str,
        action: str,
        detail: str = "",
        ok: bool = True,
        error: str = "",
    ) -> None:
        with self._db() as conn:
            conn.execute(
                "INSERT INTO audit (at, device_id, action, detail, ok, error) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    datetime.now().astimezone().isoformat(timespec="seconds"),
                    device_id,
                    action,
                    detail[:500],
                    1 if ok else 0,
                    error[:500],
                ),
            )

    def list_audit(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._db() as conn:
            rows = conn.execute(
                "SELECT * FROM audit ORDER BY id DESC LIMIT ?", (max(1, int(limit)),)
            ).fetchall()
        return [
            {
                "id": row["id"],
                "at": row["at"],
                "device_id": row["device_id"],
                "action": row["action"],
                "detail": row["detail"],
                "ok": bool(row["ok"]),
                "error": row["error"],
            }
            for row in rows
        ]


def _alias_forms(device: Device) -> list[str]:
    forms: set[str] = {device.name}
    room = device.room
    kind = device.kind
    if room:
        forms.update(
            {
                f"{device.name} {room}",
                f"{kind} {room}",
                f"{kind} da {room}",
                f"{kind} do {room}",
            }
        )
    if kind == "light":
        forms.add("luz")
        if room:
            forms.update({f"luz {room}", f"luz da {room}", f"luz do {room}"})
    elif kind == "plug":
        forms.add("tomada")
        if room:
            forms.update({f"tomada {room}", f"tomada da {room}", f"tomada do {room}"})
    elif kind == "lock":
        forms.add("fechadura")
        if room:
            forms.update({f"fechadura {room}", f"fechadura da {room}"})
    elif kind == "garage":
        forms.update({"portao", "portão"})
        if room:
            forms.add(f"portao {room}")
    return [normalize(item) for item in forms if normalize(item)]
