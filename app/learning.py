"""Aprendizado local: preferências, estilo e correções que a Miko guarda do usuário.

Funciona 100% offline (SQLite + FTS5) e não depende de LLM. O que é aprendido
entra no prompt como um bloco curto e pode ser consultado/apagado pela interface.
"""

from __future__ import annotations

import re
import sqlite3
import time
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .config import DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS learnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL DEFAULT 'preference',
    content TEXT NOT NULL,
    norm TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL DEFAULT 'auto',
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS learnings_kind ON learnings(kind, id);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS learnings_fts USING fts5(
    content, content='learnings', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS learnings_ai AFTER INSERT ON learnings BEGIN
    INSERT INTO learnings_fts(rowid, content) VALUES (new.id, new.content);
END;
CREATE TRIGGER IF NOT EXISTS learnings_ad AFTER DELETE ON learnings BEGIN
    INSERT INTO learnings_fts(learnings_fts, rowid, content)
        VALUES('delete', old.id, old.content);
END;
"""

KIND_LABEL = {
    "preference": "gosto",
    "dislike": "não gosto",
    "name": "como chamar",
    "style": "estilo",
    "note": "lembrete",
    "fact": "fato",
}

STYLE_HINT = (
    "Use esses aprendizados para adaptar seu jeito de falar e suas escolhas. "
    "Não recite a lista nem diga 'anotei' a cada mensagem; apenas aja de acordo."
)

_TRIM = re.compile(r"\s*(?:,|;|\.|!|\?|\bmas\b|\bporque\b|\bporém\b|\bso[óo]\s+que\b).*$", re.IGNORECASE)
_TRAILING = " .,;:!?…-–—\"'“”‘’"

# (regex, tipo, montador do conteúdo canônico)
_CAPTURES: list[tuple[re.Pattern[str], str, Any]] = [
    (
        re.compile(
            r"\b(?:lembre(?:-se)?|lembra|anote|anota|guarde|guarda|registre|registra|"
            r"aprenda|aprende)\s+(?:que\s+|isso:\s*)?(.{4,300})",
            re.IGNORECASE,
        ),
        "note",
        lambda tail: tail,
    ),
    (
        re.compile(
            r"\b(?:me\s+chama|me\s+chame|pode\s+me\s+chamar|quero\s+ser\s+chamad[oa])\s+"
            r"(?:de\s+|como\s+)(.{2,60})",
            re.IGNORECASE,
        ),
        "name",
        lambda tail: f"Prefere ser chamado de {tail}",
    ),
    (
        re.compile(
            r"\b(?:eu\s+)?(?:n[ãa]o\s+gosto|odeio|detesto|n[ãa]o\s+suporto)\s+"
            r"(?:muito\s+)?(?:de\s+|por\s+)?(.{3,200})",
            re.IGNORECASE,
        ),
        "dislike",
        lambda tail: f"Não gosta de {tail}",
    ),
    (
        re.compile(
            r"\b(?:eu\s+)?(?:gosto|adoro|amo|curto)\s+(?:muito\s+)?(?:de\s+)?(.{3,200})",
            re.IGNORECASE,
        ),
        "preference",
        lambda tail: f"Gosta de {tail}",
    ),
    (
        re.compile(r"\b(?:eu\s+)?prefiro\s+(.{3,200})", re.IGNORECASE),
        "preference",
        lambda tail: f"Prefere {tail}",
    ),
    (
        re.compile(
            r"\b(?:fale|fala|responda|responde|seja|sejamos)\s+(mais\s+.{3,140})",
            re.IGNORECASE,
        ),
        "style",
        lambda tail: f"Prefere que eu {tail}",
    ),
    (
        re.compile(r"\b(?:n[ãa]o\s+seja|n[ãa]o\s+fale)\s+(.{3,140})", re.IGNORECASE),
        "style",
        lambda tail: f"Prefere que eu não seja {tail}",
    ),
    (
        re.compile(
            r"\b(?:meu|minha)\s+(anivers[áa]rio|cachorro|gato|trabalho|emprego|rotina|"
            r"casa|cidade|fam[íi]lia)\b(.{0,180})",
            re.IGNORECASE,
        ),
        "fact",
        lambda tail: tail,
    ),
]


def _norm(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text[:800]


def _fold(text: str) -> str:
    """Minúsculas e sem acentos, para comparar “café” com “cafe”."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


_FORGET_STOP = {
    "que",
    "o",
    "a",
    "os",
    "as",
    "de",
    "do",
    "da",
    "dos",
    "das",
    "eu",
    "me",
    "meu",
    "minha",
    "gosto",
    "gosta",
    "odeio",
    "detesto",
    "prefiro",
    "prefere",
    "nao",
    "muito",
    "mais",
    "sobre",
    "isso",
    "aquilo",
}


def _clean(text: str) -> str:
    text = text.strip().strip(_TRAILING)
    text = _TRIM.sub("", text)
    text = re.sub(r"\s+", " ", text).strip().strip(_TRAILING)
    return text[:200]


def _capitalize(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _normalize_fact(match: re.Match[str]) -> str:
    subject = _clean(match.group(1))
    rest = _clean(match.group(2))
    if not rest:
        return ""
    return _capitalize(f"{subject} {rest}")


class Learning:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or DATA_DIR / "learning.db"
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

    # ------------------------------------------------------------------ CRUD

    def add(
        self,
        content: str,
        kind: str = "preference",
        source: str = "user",
        max_items: int = 200,
    ) -> dict[str, Any] | None:
        content = _clean(content)
        if len(content) < 4:
            return None
        norm = _norm(content)
        try:
            with self._conn() as conn:
                cur = conn.execute(
                    "INSERT INTO learnings(kind, content, norm, source, ts) VALUES (?, ?, ?, ?, ?)",
                    (kind, content, norm, source, time.time()),
                )
                item_id = int(cur.lastrowid)
                # mantém a base pequena: remove os mais antigos além do limite
                if max_items > 0:
                    conn.execute(
                        "DELETE FROM learnings WHERE id NOT IN "
                        "(SELECT id FROM learnings ORDER BY id DESC LIMIT ?)",
                        (max_items,),
                    )
        except sqlite3.IntegrityError:
            return None
        return {"id": item_id, "kind": kind, "content": content, "source": source}

    def all(self, kind: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        sql = "SELECT id, kind, content, source, ts FROM learnings"
        args: list[Any] = []
        if kind:
            sql += " WHERE kind = ?"
            args.append(kind)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._conn() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [dict(row) for row in rows]

    def recall(self, query: str, limit: int = 10) -> list[str]:
        terms = [t for t in re.findall(r"[\wÀ-ÿ]{3,}", query.lower())][:8]
        if not terms:
            return [item["content"] for item in self.all(limit=limit)]
        if self.fts:
            match = " OR ".join(f'"{t}"' for t in terms)
            try:
                with self._conn() as conn:
                    rows = conn.execute(
                        "SELECT l.content FROM learnings_fts f "
                        "JOIN learnings l ON l.id = f.rowid "
                        "WHERE learnings_fts MATCH ? ORDER BY bm25(learnings_fts) LIMIT ?",
                        (match, limit),
                    ).fetchall()
                if rows:
                    return [row["content"] for row in rows]
            except sqlite3.OperationalError:
                pass
        like = " OR ".join(["norm LIKE ?"] * len(terms))
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT content FROM learnings WHERE {like} ORDER BY id DESC LIMIT ?",
                (*[f"%{t}%" for t in terms], limit),
            ).fetchall()
        return [row["content"] for row in rows]

    def remove(self, item_id: int) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM learnings WHERE id = ?", (item_id,))
        return cur.rowcount > 0

    def forget(self, query: str) -> int:
        query = _clean(query)
        if len(query) < 3:
            return 0
        folded = _fold(query)
        terms = [
            term
            for term in re.findall(r"[\wÀ-ÿ]{3,}", folded)
            if term not in _FORGET_STOP
        ]
        if not terms:
            terms = [word for word in folded.split() if len(word) >= 3][:4]
        if not terms:
            return 0
        with self._conn() as conn:
            rows = conn.execute("SELECT id, content FROM learnings").fetchall()
            ids = [
                row["id"]
                for row in rows
                if all(term in _fold(row["content"]) for term in terms)
            ]
            if not ids:
                return 0
            placeholders = ",".join("?" for _ in ids)
            conn.execute(f"DELETE FROM learnings WHERE id IN ({placeholders})", ids)
        return len(ids)

    def wipe(self) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM learnings")

    def stats(self) -> dict[str, int]:
        with self._conn() as conn:
            total = conn.execute("SELECT COUNT(*) AS n FROM learnings").fetchone()["n"]
            kinds = conn.execute(
                "SELECT kind, COUNT(*) AS n FROM learnings GROUP BY kind"
            ).fetchall()
        return {"total": int(total), **{row["kind"]: int(row["n"]) for row in kinds}}

    # ------------------------------------------------------------- prompt

    def block(self, items: Sequence[str], limit: int = 14) -> str:
        """Formata uma lista já ordenada de aprendizados para o prompt."""
        unique = [item for item in dict.fromkeys(items) if item][:limit]
        if not unique:
            return ""
        lines = "\n".join(f"- {item}" for item in unique)
        return f"\n\n# Aprendizados sobre ele\n{lines}\n{STYLE_HINT}"

    def prompt_block(
        self, query: str = "", limit: int = 14, extra: Sequence[str] | None = None
    ) -> str:
        items = (
            self.recall(query, limit)
            if query
            else [item["content"] for item in self.all(limit=limit)]
        )
        if extra:
            items = list(dict.fromkeys(list(items) + [item for item in extra if item]))
        return self.block(items, limit)

    # ------------------------------------------------------------- captura

    def capture(self, text: str, max_items: int = 200) -> list[dict[str, Any]]:
        """Extrai preferências/estilo de uma fala do usuário, sem usar LLM."""
        text = text.strip()
        if not text or len(text) > 1500:
            return []
        found: list[dict[str, Any]] = []
        seen: set[str] = set()
        for pattern, kind, make in _CAPTURES:
            for match in pattern.finditer(text):
                if kind == "fact":
                    content = _normalize_fact(match)
                else:
                    tail = _clean(match.group(match.lastindex or 1))
                    content = _clean(make(tail))
                if not content or len(content) < 4:
                    continue
                norm = _norm(content)
                if norm in seen:
                    continue
                seen.add(norm)
                item = self.add(content, kind=kind, source="auto", max_items=max_items)
                if item:
                    found.append(item)
                break  # uma captura por padrão/tipo já basta
        return found
