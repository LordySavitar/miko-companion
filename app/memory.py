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

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL DEFAULT 'memory',
    content TEXT NOT NULL,
    norm TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL DEFAULT 'user',
    ts REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS notes_kind ON notes(kind, id);

CREATE TABLE IF NOT EXISTS digests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session TEXT NOT NULL,
    content TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS digests_session ON digests(session, id);

CREATE TABLE IF NOT EXISTS summaries (
    session TEXT PRIMARY KEY,
    content TEXT NOT NULL,
    last_turn_id INTEGER NOT NULL DEFAULT 0,
    turns_covered INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL
);
"""

NOTE_KINDS = ("memory", "joke", "sensitive", "promise", "open_loop")
NOTE_LABELS = {
    "memory": "Memória",
    "joke": "Piada interna",
    "sensitive": "Assunto sensível",
    "promise": "Promessa",
    "open_loop": "Assunto em aberto",
}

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

    def count_all_turns(self, session: str) -> int:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM turns WHERE session = ?", (session,)
            ).fetchone()
        return int(row["n"])

    def count_turns_after(self, session: str, after_id: int) -> int:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM turns WHERE session = ? AND id > ?",
                (session, int(after_id)),
            ).fetchone()
        return int(row["n"])

    def summary_candidates(
        self,
        session: str,
        keep_turns: int,
        after_id: int = 0,
        limit: int = 40,
    ) -> list[Turn]:
        """Falas antigas que já saíram da janela verbatim e ainda não foram resumidas."""
        keep = max(1, int(keep_turns))
        with self._conn() as conn:
            cutoff = conn.execute(
                "SELECT id FROM turns WHERE session = ? ORDER BY id DESC LIMIT 1 OFFSET ?",
                (session, keep - 1),
            ).fetchone()
            if cutoff is None:
                return []
            rows = conn.execute(
                "SELECT id, role, content FROM turns "
                "WHERE session = ? AND id > ? AND id < ? ORDER BY id ASC LIMIT ?",
                (session, int(after_id), int(cutoff["id"]), max(1, int(limit))),
            ).fetchall()
        return [Turn(r["id"], r["role"], r["content"]) for r in rows]

    # ----- resumo rolante --------------------------------------------------

    def get_summary(self, session: str) -> dict[str, object] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT session, content, last_turn_id, turns_covered, updated_at "
                "FROM summaries WHERE session = ?",
                (session,),
            ).fetchone()
        if row is None:
            return None
        return {
            "session": str(row["session"]),
            "content": str(row["content"]),
            "last_turn_id": int(row["last_turn_id"]),
            "turns_covered": int(row["turns_covered"]),
            "updated_at": float(row["updated_at"]),
        }

    def save_summary(
        self,
        session: str,
        content: str,
        *,
        last_turn_id: int,
        turns_covered: int = 0,
    ) -> dict[str, object]:
        text = str(content or "").strip()
        now = time.time()
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO summaries(session, content, last_turn_id, turns_covered, updated_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(session) DO UPDATE SET content = excluded.content, "
                "last_turn_id = excluded.last_turn_id, turns_covered = excluded.turns_covered, "
                "updated_at = excluded.updated_at",
                (session, text, int(last_turn_id), int(turns_covered), now),
            )
        return self.get_summary(session) or {
            "session": session,
            "content": text,
            "last_turn_id": int(last_turn_id),
            "turns_covered": int(turns_covered),
            "updated_at": now,
        }

    def clear_summary(self, session: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM summaries WHERE session = ?", (session,))
            return cur.rowcount > 0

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

    # ----- memória de relacionamento --------------------------------------

    @staticmethod
    def _note_dict(row: sqlite3.Row) -> dict[str, object]:
        return {
            "id": int(row["id"]),
            "kind": str(row["kind"]),
            "content": str(row["content"]),
            "source": str(row["source"]),
            "ts": float(row["ts"]),
            "updated_at": float(row["updated_at"]),
        }

    def add_note(
        self, content: str, kind: str = "memory", source: str = "user"
    ) -> dict[str, object] | None:
        kind = (kind or "memory").strip().lower()
        if kind not in NOTE_KINDS:
            raise ValueError("Tipo de memória inválido.")
        text = " ".join((content or "").split()).strip()[:300]
        norm = _normalize(text)
        if len(norm) < 3:
            return None
        now = time.time()
        try:
            with self._conn() as conn:
                cur = conn.execute(
                    "INSERT INTO notes(kind, content, norm, source, ts, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (kind, text, norm, source, now, now),
                )
                note_id = int(cur.lastrowid)
        except sqlite3.IntegrityError:
            return None
        return self.get_note(note_id)

    def get_note(self, note_id: int) -> dict[str, object] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, kind, content, source, ts, updated_at FROM notes WHERE id = ?",
                (int(note_id),),
            ).fetchone()
        return self._note_dict(row) if row else None

    def all_notes(
        self, limit: int = 100, kind: str | None = None
    ) -> list[dict[str, object]]:
        sql = "SELECT id, kind, content, source, ts, updated_at FROM notes"
        params: list[object] = []
        if kind:
            sql += " WHERE kind = ?"
            params.append(kind)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._note_dict(row) for row in rows]

    def update_note(
        self,
        note_id: int,
        *,
        content: str | None = None,
        kind: str | None = None,
    ) -> dict[str, object] | None:
        current = self.get_note(note_id)
        if current is None:
            return None
        new_kind = current["kind"]
        if kind is not None:
            new_kind = kind.strip().lower()
            if new_kind not in NOTE_KINDS:
                raise ValueError("Tipo de memória inválido.")
        new_content = current["content"]
        if content is not None:
            new_content = " ".join(content.split()).strip()[:300]
            if len(_normalize(str(new_content))) < 3:
                return None
        try:
            with self._conn() as conn:
                conn.execute(
                    "UPDATE notes SET kind = ?, content = ?, norm = ?, updated_at = ? "
                    "WHERE id = ?",
                    (
                        new_kind,
                        new_content,
                        _normalize(str(new_content)),
                        time.time(),
                        int(note_id),
                    ),
                )
        except sqlite3.IntegrityError:
            return None
        return self.get_note(note_id)

    def delete_note(self, note_id: int) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM notes WHERE id = ?", (int(note_id),))
            return cur.rowcount > 0

    def notes_count(self) -> int:
        with self._conn() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM notes").fetchone()
        return int(row["n"])

    def open_loops(self, limit: int = 5) -> list[dict[str, object]]:
        return self.all_notes(limit=limit, kind="open_loop")

    def recall_notes(self, query: str = "", limit: int = 8) -> list[dict[str, object]]:
        notes = self.all_notes(limit=200)
        if not notes:
            return []
        terms = self._terms(query)
        if terms:
            folded = [
                (note, _normalize(str(note["content"])))
                for note in notes
            ]
            scored: list[tuple[int, dict[str, object]]] = []
            for note, text in folded:
                score = sum(1 for term in terms if term in text)
                if score:
                    scored.append((score, note))
            if scored:
                scored.sort(key=lambda item: (item[0], int(item[1]["id"])), reverse=True)
                return [item[1] for item in scored[:limit]]
        return notes[:limit]

    def relationship_block(
        self, query: str = "", limit: int = 8, session: str = ""
    ) -> str:
        notes = self.recall_notes(query, limit)
        digests = self.recent_digests(session, 2) if session else []
        if not notes and not digests:
            return ""
        lines = []
        if notes:
            lines.append("Coisas que você guardou da convivência (use com naturalidade, sem recitar):")
            for note in notes:
                label = NOTE_LABELS.get(str(note["kind"]), str(note["kind"]))
                lines.append(f"- {label}: {note['content']}")
        if digests:
            if lines:
                lines.append("")
            lines.append("Resumo recente da convivência:")
            lines.extend(f"- {item}" for item in digests)
        return "\n\n# Memória de relacionamento\n" + "\n".join(lines)

    # ----- resumo de convivência (diário) ----------------------------------

    def add_digest(self, session: str, content: str, keep: int = 14) -> None:
        text = " ".join((content or "").split()).strip()[:500]
        if len(text) < 4:
            return
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO digests(session, content, ts) VALUES (?, ?, ?)",
                (session, text, time.time()),
            )
            conn.execute(
                "DELETE FROM digests WHERE session = ? AND id NOT IN ("
                "SELECT id FROM digests WHERE session = ? ORDER BY id DESC LIMIT ?)",
                (session, session, max(1, int(keep))),
            )

    def recent_digests(self, session: str, limit: int = 3) -> list[str]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT content FROM digests WHERE session = ? ORDER BY id DESC LIMIT ?",
                (session, int(limit)),
            ).fetchall()
        return [str(row["content"]) for row in reversed(rows)]

    def latest_digests(self, limit: int = 5) -> list[str]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT content FROM digests ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [str(row["content"]) for row in reversed(rows)]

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
            conn.execute("DELETE FROM notes")
            conn.execute("DELETE FROM digests")
            conn.execute("DELETE FROM summaries")
            if self.fts:
                conn.execute("INSERT INTO turns_fts(turns_fts) VALUES('rebuild')")
                conn.execute("INSERT INTO facts_fts(facts_fts) VALUES('rebuild')")
