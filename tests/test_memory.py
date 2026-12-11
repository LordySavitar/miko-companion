from app.memory import Memory


def make_memory(tmp_path):
    return Memory(tmp_path / "memory.db")


def test_recent_turns_are_scoped_by_session(tmp_path):
    memory = make_memory(tmp_path)
    memory.add_turn("a", "user", "primeira mensagem")
    memory.add_turn("a", "assistant", "resposta")
    memory.add_turn("b", "user", "outra sessão")

    recent = memory.recent("a", 10)
    assert [turn.content for turn in recent] == ["primeira mensagem", "resposta"]


def test_recall_finds_old_turn_by_keyword(tmp_path):
    memory = make_memory(tmp_path)
    memory.add_turn("a", "user", "meu gato se chama Tofu e dorme no sofá")
    memory.add_turn("a", "user", "hoje o dia está quente")

    found = memory.recall_turns("como está o Tofu?", limit=5)
    assert found and "Tofu" in found[0].content


def test_recall_excludes_recent_ids(tmp_path):
    memory = make_memory(tmp_path)
    turn_id = memory.add_turn("a", "user", "meu gato se chama Tofu")

    assert memory.recall_turns("Tofu", limit=5, exclude_ids={turn_id}) == []


def test_facts_are_deduplicated(tmp_path):
    memory = make_memory(tmp_path)
    assert memory.add_fact("Trabalha como designer") is True
    assert memory.add_fact("  trabalha como DESIGNER ") is False
    assert memory.all_facts() == ["Trabalha como designer"]


def test_facts_recalled_by_keyword(tmp_path):
    memory = make_memory(tmp_path)
    memory.add_fact("Tem um gato chamado Tofu")
    memory.add_fact("Trabalha como designer")

    assert memory.recall_facts("fala do meu gato") == ["Tem um gato chamado Tofu"]


def test_wipe_clears_everything(tmp_path):
    memory = make_memory(tmp_path)
    memory.add_turn("a", "user", "olá")
    memory.add_fact("Gosta de café")

    memory.wipe()

    assert memory.stats() == {"turns": 0, "facts": 0}
    assert memory.all_facts() == []
