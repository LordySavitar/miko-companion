import numpy as np
import pytest

from app.config import Settings
from app.embeddings import Embeddings, rrf
from app.learning import Learning
from app.memory import Memory


class FakeModel:
    """Embedder determinístico: café, pizza e gato em eixos diferentes."""

    def __init__(self):
        self.calls = 0
        self.texts: list[str] = []

    def embed(self, texts):
        self.calls += 1
        for text in texts:
            self.texts.append(text)
            low = text.lower()
            if "caf" in low:
                yield [1.0, 0.0, 0.0]
            elif "pizza" in low:
                yield [0.0, 1.0, 0.0]
            elif "gato" in low or "tofu" in low:
                yield [0.0, 0.0, 1.0]
            else:
                yield [0.5, 0.5, 0.5]


@pytest.fixture()
def env(tmp_path):
    settings = Settings()
    settings.local.embedding_model = "fake-model"
    model = FakeModel()
    embeddings = Embeddings(
        settings,
        path=tmp_path / "embeddings.db",
        model_factory=lambda: model,
    )
    learning = Learning(tmp_path / "learning.db")
    memory = Memory(tmp_path / "memory.db")
    return embeddings, model, learning, memory


def test_rrf_puts_consensus_first():
    assert rrf(["a", "b", "c"], ["b", "c", "a"])[0] in ("a", "b")
    merged = rrf(["cafe", "pizza"], ["gato", "cafe"])
    assert merged[0] == "cafe"


def test_recall_finds_learning_and_fact(env):
    embeddings, _model, learning, memory = env
    learning.add("Gosta de café", kind="preference")
    memory.add_fact("Tem um gato chamado Tofu")

    cafe = embeddings.recall(learning, memory, "café", limit=4)
    assert any("café" in item for item in cafe["learning"])
    assert not any("gato" in item for item in cafe["facts"])

    gato = embeddings.recall(learning, memory, "meu gato", limit=4)
    assert any("Tofu" in item for item in gato["facts"])


def test_sync_is_incremental(env):
    embeddings, model, learning, memory = env
    learning.add("Gosta de café")
    memory.add_fact("Tem um gato chamado Tofu")
    embeddings.recall(learning, memory, "café")
    first_calls = model.calls
    embeddings.recall(learning, memory, "café")
    assert model.calls == first_calls + 1  # só a consulta, sem reindexar


def test_rebuild_and_status(env):
    embeddings, _model, learning, memory = env
    learning.add("Gosta de café")
    memory.add_fact("Tem um gato chamado Tofu")
    assert embeddings.rebuild(learning, memory) == 2
    status = embeddings.status()
    assert status["count"] == 2
    assert status["available"] is True
    assert embeddings.search("pizza", limit=3) == []


def test_vectors_are_normalized(env):
    embeddings, _model, learning, memory = env
    learning.add("Gosta de café")
    embeddings.rebuild(learning, memory)
    vectors = embeddings.embed(["qualquer coisa"], kind="query")
    assert np.isclose(np.linalg.norm(vectors[0]), 1.0, atol=1e-5)
