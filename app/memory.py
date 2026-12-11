"""Memória de longo prazo: histórico pesquisável (SQLite FTS5) + fatos extraídos."""

from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from .config import DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS turns_session ON turns(session, id);

CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content TEXT NOT NULL,
    norm TEXT NOT NULL UNIQUE,
    source_turn INTEGER,
    ts REAL NOT NULL
);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS turns_fts USING fts5(
    content, content='turns', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS turns_ai AFTER INSERT ON turns BEGIN
    INSERT INTO turns_fts(rowid, content) VALUES (new.id, new.content);
END;
CREATE TRIGGER IF NOT EXISTS turns_ad AFTER DELETE ON turns BEGIN
    INSERT INTO turns_fts(turns_fts, rowid, content) VALUES('delete', old.id, old.content);
END;

CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
    content, content='facts', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS facts_ai AFTER INSERT ON facts BEGIN
    INSERT INTO facts_fts(rowid, content) VALUES (new.id, new.content);
END;
CREATE TRIGGER IF NOT EXISTS facts_ad AFTER DELETE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, content) VALUES('delete', old.id, old.content);
END;
"""

STOPWORDS = {
    "a", "as", "o", "os", "um", "uma", "uns", "umas", "de", "da", "das", "do", "dos",
    "em", "na", "nas", "no", "nos", "por", "para", "pra", "com", "sem", "que", "quem",
    "eu", "tu", "ele", "ela", "eles", "elas", "voce", "você", "me", "te", "se", "meu", "minha", "seu", "sua", "dele", "dela", "isso", "isto", "aquilo", "esse",
    "essa", "este", "esta", "aquele", "aquela", "e", "é", "ou", "mas", "ja",
    "já", "nao", "não", "sim", "muito", "mais", "menos", "como", "onde", "quando",
    "porque", "tem", "ter", "foi", "ser", "sou", "era", "sao", "são", "está",
    "estou", "aqui", "ali", "la", "lá", "ai", "aí", "bem", "mal", "so", "só", "tudo",
    "nada", "todo", "toda", "pode", "vou", "vai", "ver", "fazer", "fala", "falar",
}


@dataclass
class Turn:
    id: int
    role: str
    content: str


def _normalize(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text[:800]


class Memory:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or DATA_DIR / "memory.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fts = True
        with self._conn() as conn:
            conn.executescript(SCHEMA)
            try:
                conn.executescript(FTS_SCHEMA)
            except sqlite3.OperationalError:
                self.fts = False

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    # ----- histórico -------------------------------------------------------

    def add_turn(self, session: str, role: str, content: str) -> int:
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO turns(session, role, content, ts) VALUES (?, ?, ?, ?)",
                (session, role, content, time.time()),
            )
            return int(cur.lastrowid)

    def recent(self, session: str, limit: int) -> list[Turn]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, role, content FROM turns WHERE session = ? ORDER BY id DESC LIMIT ?",
                (session, limit),
            ).fetchall()
        return [Turn(r["id"], r["role"], r["content"]) for r in reversed(rows)]

    def count_turns(self, session: str, role: str = "user") -> int:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM turns WHERE session = ? AND role = ?", (session, role)
            ).fetchone()
        return int(row["n"])

    # ----- fatos -----------------------------------------------------------

    def add_fact(self, content: str, source_turn: int | None = None) -> bool:
        content = content.strip()
        norm = _normalize(content)
        if len(norm) < 4:
            return False
        try:
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO facts(content, norm, source_turn, ts) VALUES (?, ?, ?, ?)",
                    (content, norm, source_turn, time.time()),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def all_facts(self, limit: int = 200) -> list[str]:
        with self._conn() as conn:
            rows = conn.execute("SELECT content FROM facts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [r["content"] for r in rows]

    # ----- recall ----------------------------------------------------------

    @staticmethod
    def _terms(query: str) -> list[str]:
        words = re.findall(r"[\wÀ-ÿ]{3,}", query.lower())
        return [w for w in words if w not in STOPWORDS][:10]

    def recall_turns(self, query: str, limit: int, exclude_ids: set[int] | None = None) -> list[Turn]:
        terms = self._terms(query)
        if not terms:
            return []
        exclude_ids = exclude_ids or set()
        if self.fts:
            match = " OR ".join(f'"{t}"' for t in terms)
            sql = (
                "SELECT t.id, t.role, t.content FROM turns_fts f "
                "JOIN turns t ON t.id = f.rowid "
                "WHERE turns_fts MATCH ? ORDER BY bm25(turns_fts) LIMIT ?"
            )
            with self._conn() as conn:
                rows = conn.execute(sql, (match, limit + len(exclude_ids))).fetchall()
        else:
            like = " OR ".join(["content LIKE ?"] * len(terms))
            with self._conn() as conn:
                rows = conn.execute(
                    f"SELECT id, role, content FROM turns WHERE {like} ORDER BY id DESC LIMIT ?",
                    (*[f"%{t}%" for t in terms], limit + len(exclude_ids)),
                ).fetchall()
        out = [Turn(r["id"], r["role"], r["content"]) for r in rows if r["id"] not in exclude_ids]
        return out[:limit]

    def recall_facts(self, query: str, limit: int = 8) -> list[str]:
        terms = self._terms(query)
        if not terms:
            return self.all_facts(limit)
        if self.fts:
            match = " OR ".join(f'"{t}"' for t in terms)
            sql = (
                "SELECT f.content FROM facts_fts fts JOIN facts f ON f.id = fts.rowid "
                "WHERE facts_fts MATCH ? ORDER BY bm25(facts_fts) LIMIT ?"
            )
            with self._conn() as conn:
                rows = conn.execute(sql, (match, limit)).fetchall()
            if rows:
                return [r["content"] for r in rows]
        return self.all_facts(limit)

    # ----- manutenção ------------------------------------------------------

    def stats(self) -> dict[str, int]:
        with self._conn() as conn:
            turns = conn.execute("SELECT COUNT(*) AS n FROM turns").fetchone()["n"]
            facts = conn.execute("SELECT COUNT(*) AS n FROM facts").fetchone()["n"]
        return {"turns": int(turns), "facts": int(facts)}

    def wipe(self) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM turns")
            conn.execute("DELETE FROM facts")
            if self.fts:
                conn.execute("INSERT INTO turns_fts(turns_fts) VALUES('rebuild')")
                conn.execute("INSERT INTO facts_fts(facts_fts) VALUES('rebuild')")
