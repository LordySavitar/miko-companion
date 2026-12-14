from pathlib import Path

import pytest

from app import local_mode
from app.config import Settings
from app.learning import Learning
from app.memory import Memory


@pytest.fixture()
def env(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "nota.txt").write_text(
        "Linha sobre pizza.\nOutra linha sobre café.\n", encoding="utf-8"
    )
    (workspace / "docs").mkdir()
    cfg = Settings()
    cfg.files.roots = [str(workspace)]
    memory = Memory(tmp_path / "memory.db")
    learning = Learning(tmp_path / "learning.db")
    return cfg, memory, learning


def test_list_read_and_search(env):
    cfg, memory, learning = env

    listed = local_mode.handle(cfg, memory, learning, "liste os arquivos")
    assert listed and listed.kind == "list"
    assert "nota.txt" in listed.reply
    assert "docs" in listed.reply

    listed_atual = local_mode.handle(
        cfg, memory, learning, "liste os arquivos da pasta atual"
    )
    assert listed_atual and listed_atual.kind == "list"
    assert "nota.txt" in listed_atual.reply

    read = local_mode.handle(cfg, memory, learning, "leia o arquivo nota.txt")
    assert read and read.kind == "read"
    assert "pizza" in read.reply
    assert "pizza" in read.context

    found = local_mode.handle(cfg, memory, learning, "procure café em .")
    assert found and found.kind == "search"
    assert "nota.txt" in found.reply


def test_learn_knowledge_and_forget(env):
    cfg, memory, learning = env

    learned = local_mode.handle(cfg, memory, learning, "lembre que eu gosto de café")
    assert learned and learned.kind == "learn"
    assert learning.stats()["total"] == 1
    assert any("café" in item for item in learning.recall("café"))

    knowledge = local_mode.handle(cfg, memory, learning, "o que você sabe sobre mim?")
    assert knowledge and knowledge.kind == "knowledge"
    assert "café" in knowledge.reply

    forgotten = local_mode.handle(cfg, memory, learning, "esqueça que eu gosto de café")
    assert forgotten and forgotten.kind == "forget"
    assert learning.stats()["total"] == 0


def test_write_file_by_voice(env):
    cfg, memory, learning = env
    action = local_mode.handle(
        cfg, memory, learning, "salve o arquivo recado.txt com: bom dia, Miko"
    )
    assert action and action.kind == "write"
    assert (Path(cfg.files.roots[0]) / "recado.txt").read_text(encoding="utf-8") == "bom dia, Miko"


def test_unknown_chat_is_not_a_tool(env):
    cfg, memory, learning = env
    assert local_mode.handle(cfg, memory, learning, "como você está hoje?") is None
    assert local_mode.handle(cfg, memory, learning, "me conta uma história") is None


def test_local_reply_works_without_llm(env):
    cfg, memory, learning = env
    assert "agora são" in local_mode.local_reply(cfg, memory, learning, "que horas são?").lower()
    assert "Miko" in local_mode.local_reply(cfg, memory, learning, "quem é você?")
    assert "modo local" in local_mode.local_reply(cfg, memory, learning, "conte uma piada")
