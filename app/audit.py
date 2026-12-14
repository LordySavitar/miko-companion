"""Auditoria de execuções de ferramentas da Miko."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .config import DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS tool_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    session TEXT,
    source TEXT,
    tool TEXT NOT NULL,
    args_json TEXT,
    summary TEXT,
    permissions TEXT,
    decision TEXT,
    ok INTEGER,
    error TEXT,
    duration_ms INTEGER,
    backup_id TEXT,
    trash_path TEXT
);
CREATE INDEX IF NOT EXISTS tool_audit_ts ON tool_audit(ts);
"""

SENSITIVE_KEYS = {"content", "text", "password", "token", "secret"}


def redact_args(tool: str, args: dict[str, Any] | None) -> dict[str, Any]:
    """Guarda só metadados de campos sensíveis (nunca o conteúdo do arquivo)."""
    out: dict[str, Any] = {}
    for key, value in (args or {}).items():
        lowered = str(key).lower()
        if lowered in SENSITIVE_KEYS or any(
            part in lowered for part in ("password", "token", "secret")
        ):
            text = str(value or "")
            out[key + "_len"] = len(text)
            out[key + "_sha"] = hashlib.sha256(
                text.encode("utf-8", "replace")
            ).hexdigest()[:12]
        elif isinstance(value, str) and len(value) > 300:
            out[key] = value[:300] + "…"
        else:
            out[key] = value
    return out


class ToolAudit:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (DATA_DIR / "audit.db")
        self._lock = threading.RLock()
        self._init()

    def _init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, sqlite3.connect(self.path) as conn:
            conn.executescript(SCHEMA)

    def log(
        self,
        *,
        tool: str,
        args: dict[str, Any] | None = None,
        session: str = "",
        source: str = "agent",
        summary: str = "",
        permissions: tuple[str, ...] | list[str] = (),
        decision: str = "allowed",
        ok: bool = True,
        error: str | None = None,
        duration_ms: int = 0,
        backup_id: str | None = None,
        trash_path: str | None = None,
    ) -> int:
        with self._lock, sqlite3.connect(self.path) as conn:
            cur = conn.execute(
                "INSERT INTO tool_audit(ts, session, source, tool, args_json, summary, "
                "permissions, decision, ok, error, duration_ms, backup_id, trash_path) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    time.time(),
                    session,
                    source,
                    tool,
                    json.dumps(redact_args(tool, args), ensure_ascii=False),
                    (summary or "")[:500],
                    ",".join(permissions or ()),
                    decision,
                    1 if ok else 0,
                    (error or "")[:500] or None,
                    int(duration_ms),
                    backup_id,
                    trash_path,
                ),
            )
            return int(cur.lastrowid)

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(500, int(limit or 50)))
        with self._lock, sqlite3.connect(self.path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM tool_audit ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            try:
                item["args"] = json.loads(item.pop("args_json") or "{}")
            except json.JSONDecodeError:
                item["args"] = {}
            item["ok"] = bool(item.get("ok"))
            items.append(item)
        return items

    def prune(self, keep: int = 1000) -> int:
        keep = max(10, int(keep or 1000))
        with self._lock, sqlite3.connect(self.path) as conn:
            cur = conn.execute(
                "DELETE FROM tool_audit WHERE id NOT IN "
                "(SELECT id FROM tool_audit ORDER BY id DESC LIMIT ?)",
                (keep,),
            )
            return int(cur.rowcount or 0)
