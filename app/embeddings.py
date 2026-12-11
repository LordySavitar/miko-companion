"""Busca semântica local: fastembed (ONNX) + SQLite, sem PyTorch.

O modelo é baixado uma única vez para `data/models/fastembed/`. Os vetores ficam
em `data/embeddings.db`, então consultas seguintes não dependem da internet.
Na escala atual (centenas de itens) o cosseno é calculado em numpy — sem
extensão vetorial nativa.
"""

from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from .config import DATA_DIR, Settings
from .learning import Learning
from .memory import Memory

log = logging.getLogger("miko.embeddings")

CACHE_DIR = DATA_DIR / "models" / "fastembed"
DB_PATH = DATA_DIR / "embeddings.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS vectors (
    key TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    model TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vec BLOB NOT NULL,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS vectors_model ON vectors(model);
"""


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]


def rrf(*rankings: Sequence[str], k: int = 60, limit: int | None = None) -> list[str]:
    """Reciprocal Rank Fusion: combina buscas lexical e semântica sem pesos mágicos."""
    scores: dict[str, float] = {}
    order: list[str] = []
    for ranking in rankings:
        for rank, item in enumerate(ranking):
            if item not in scores:
                scores[item] = 0.0
                order.append(item)
            scores[item] += 1.0 / (k + rank + 1)
    ordered = sorted(order, key=lambda item: scores[item], reverse=True)
    return ordered[:limit] if limit else ordered


class Embeddings:
    def __init__(
        self,
        settings: Settings,
        path: Path | None = None,
        model_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.settings = settings
        self.path = path or DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_dir = CACHE_DIR
        self._model: Any = None
        self._model_factory = model_factory
        self._lock = threading.Lock()
        self._error: str | None = None
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    # ------------------------------------------------------------- infra

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    @property
    def model_name(self) -> str:
        return self.settings.local.embedding_model

    def available(self) -> bool:
        if self._model_factory is not None:
            return True
        try:
            import fastembed  # noqa: F401
        except ImportError:
            return False
        return True

    def cached(self) -> bool:
        try:
            return self.cache_dir.exists() and any(self.cache_dir.iterdir())
        except OSError:
            return False

    def _load_model(self) -> Any:
        with self._lock:
            if self._model is not None:
                return self._model
            if self._model_factory is not None:
                self._model = self._model_factory()
                return self._model
            try:
                from fastembed import TextEmbedding

                self.cache_dir.mkdir(parents=True, exist_ok=True)
                name = self.model_name
                try:
                    self._model = TextEmbedding(
                        model_name=name, cache_dir=str(self.cache_dir)
                    )
                except Exception:  # noqa: BLE001 - tenta registrar o modelo customizado
                    # e5-small ainda não está na lista embutida do fastembed.
                    from fastembed.common.model_description import ModelSource, PoolingType

                    log.info("registrando modelo customizado %s", name)
                    TextEmbedding.add_custom_model(
                        model=name,
                        pooling=PoolingType.MEAN,
                        normalization=True,
                        sources=ModelSource(hf=name),
                        dim=384,
                        model_file="onnx/model.onnx",
                    )
                    self._model = TextEmbedding(
                        model_name=name, cache_dir=str(self.cache_dir)
                    )
            except Exception as exc:
                self._error = str(exc)
                raise
            return self._model

    def _prefix(self, text: str, kind: str) -> str:
        lowered = self.model_name.lower()
        if "e5" in lowered:
            return ("query: " if kind == "query" else "passage: ") + text
        return text

    def embed(self, texts: Sequence[str], kind: str = "passage") -> list[np.ndarray]:
        model = self._load_model()
        prepared = [self._prefix(text, kind) for text in texts]
        vectors: list[np.ndarray] = []
        for vector in model.embed(prepared):
            array = np.asarray(vector, dtype="float32").reshape(-1)
            norm = float(np.linalg.norm(array)) or 1.0
            vectors.append(array / norm)
        return vectors

    # ------------------------------------------------------------- vetores

    def count(self) -> int:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM vectors WHERE model = ?", (self.model_name,)
            ).fetchone()
        return int(row["n"]) if row else 0

    def status(self) -> dict[str, Any]:
        return {
            "available": self.available(),
            "cached": self.cached(),
            "model": self.model_name,
            "count": self.count(),
            "error": self._error,
        }

    def sync(self, items: Sequence[tuple[str, str]]) -> int:
        """Garante que cada par (chave, texto) tenha um vetor atualizado."""
        if not items:
            return 0
        model = self.model_name
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT key, text FROM vectors WHERE model = ?", (model,)
            ).fetchall()
        existing = {row["key"]: row["text"] for row in rows}
        pending = [
            (key, text)
            for key, text in items
            if text.strip() and existing.get(key) != text
        ]
        if not pending:
            return 0
        if len(pending) > 600:
            pending = pending[-600:]
        updated = 0
        for start in range(0, len(pending), 32):
            chunk = pending[start : start + 32]
            vectors = self.embed([text for _, text in chunk])
            with self._conn() as conn:
                for (key, text), vector in zip(chunk, vectors, strict=True):
                    conn.execute(
                        "INSERT INTO vectors(key, text, model, dim, vec, ts) "
                        "VALUES (?, ?, ?, ?, ?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET text=excluded.text, "
                        "model=excluded.model, dim=excluded.dim, vec=excluded.vec, ts=excluded.ts",
                        (key, text, model, int(vector.size), vector.tobytes(), time.time()),
                    )
            updated += len(chunk)
        return updated

    def search(self, query: str, limit: int = 8, min_score: float = 0.25) -> list[tuple[str, float]]:
        query = (query or "").strip()
        if not query or not self.count():
            return []
        vector = self.embed([query], kind="query")[0]
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT key, vec FROM vectors WHERE model = ?", (self.model_name,)
            ).fetchall()
        if not rows:
            return []
        matrix = np.vstack(
            [np.frombuffer(row["vec"], dtype="float32") for row in rows]
        )
        scores = matrix @ vector
        order = np.argsort(-scores)[: max(1, limit) * 3]
        hits: list[tuple[str, float]] = []
        for index in order:
            score = float(scores[index])
            if score < min_score:
                break
            hits.append((rows[int(index)]["key"], round(score, 4)))
            if len(hits) >= limit:
                break
        return hits

    # -------------------------------------------------------------- recall

    def _items(self, learning: Learning, memory: Memory) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        for item in learning.all(limit=400):
            items.append((f"learning:{item['id']}", str(item["content"])))
        for fact in memory.all_facts(300):
            items.append((f"fact:{_hash(fact)}", fact))
        return items

    def recall(
        self,
        learning: Learning,
        memory: Memory,
        query: str,
        limit: int = 6,
    ) -> dict[str, list[str]]:
        """Hits semânticos separados por origem (aprendizados x fatos).

        E5 aproxima frases em geral; para não injetar ruído no prompt, aceita
        apenas o topo do ranking (margem curta) e prefere itens com sobreposição
        lexical com a pergunta.
        """
        items = self._items(learning, memory)
        if not items or not (query or "").strip():
            return {"learning": [], "facts": []}
        self.sync(items)
        hits = self.search(query, limit=max(limit, 6), min_score=0.0)
        if not hits:
            return {"learning": [], "facts": []}
        best = hits[0][1]
        if best < 0.85:
            return {"learning": [], "facts": []}
        accepted = [(key, score) for key, score in hits if score >= best - 0.01][:2]

        tokens = [token for token in re.findall(r"[\wÀ-ÿ]{4,}", query.lower())]
        by_key = dict(items)

        def overlap(key: str) -> bool:
            text = (by_key.get(key) or "").lower()
            return any(token[:5] in text for token in tokens)

        if any(overlap(key) for key, _score in accepted):
            accepted = [(key, score) for key, score in accepted if overlap(key)]

        result: dict[str, list[str]] = {"learning": [], "facts": []}
        for key, _score in accepted:
            content = by_key.get(key)
            if not content:
                continue
            bucket = "learning" if key.startswith("learning:") else "facts"
            if content not in result[bucket]:
                result[bucket].append(content)
        return result

    def rebuild(self, learning: Learning, memory: Memory) -> int:
        with self._conn() as conn:
            conn.execute("DELETE FROM vectors")
        return self.sync(self._items(learning, memory))

    def wipe(self) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM vectors")
