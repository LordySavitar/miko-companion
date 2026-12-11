"""Contador de tokens e custo por dia, em SQLite (leve, sem dependências)."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS usage (
    day        TEXT PRIMARY KEY,
    requests   INTEGER NOT NULL DEFAULT 0,
    prompt     INTEGER NOT NULL DEFAULT 0,
    completion INTEGER NOT NULL DEFAULT 0,
    cost       REAL    NOT NULL DEFAULT 0,
    priced     INTEGER NOT NULL DEFAULT 0,
    estimated  INTEGER NOT NULL DEFAULT 0
)
"""


class Usage:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def record(
        self,
        prompt: int = 0,
        completion: int = 0,
        cost: float | None = None,
        estimated: bool = False,
        requests: int = 1,
    ) -> None:
        """Soma uma chamada ao provedor. `cost` só vem quando o provedor informa."""
        today = date.today().isoformat()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO usage (day, requests, prompt, completion, cost, priced, estimated)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(day) DO UPDATE SET
                    requests   = requests + excluded.requests,
                    prompt     = prompt + excluded.prompt,
                    completion = completion + excluded.completion,
                    cost       = cost + excluded.cost,
                    priced     = priced + excluded.priced,
                    estimated  = estimated + excluded.estimated
                """,
                (
                    today,
                    max(0, int(requests)),
                    max(0, int(prompt)),
                    max(0, int(completion)),
                    float(cost or 0),
                    0 if cost is None else 1,
                    1 if estimated else 0,
                ),
            )

    def snapshot(self) -> dict[str, object]:
        today = date.today().isoformat()
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            today_row = db.execute("SELECT * FROM usage WHERE day = ?", (today,)).fetchone()
            total_row = db.execute(
                "SELECT SUM(requests) AS requests, SUM(prompt) AS prompt, "
                "SUM(completion) AS completion, SUM(cost) AS cost, "
                "SUM(priced) AS priced, SUM(estimated) AS estimated FROM usage"
            ).fetchone()
        return {
            "today": _row(today_row),
            "all": _row(total_row),
        }

    def reset(self) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM usage")


def _row(row: sqlite3.Row | None) -> dict[str, object]:
    if row is None or row["requests"] is None:
        return {
            "requests": 0,
            "prompt": 0,
            "completion": 0,
            "total": 0,
            "cost": None,
            "estimated": 0,
        }
    prompt = int(row["prompt"] or 0)
    completion = int(row["completion"] or 0)
    priced = int(row["priced"] or 0)
    return {
        "requests": int(row["requests"] or 0),
        "prompt": prompt,
        "completion": completion,
        "total": prompt + completion,
        "cost": round(float(row["cost"]), 6) if priced else None,
        "estimated": int(row["estimated"] or 0),
    }
