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


def test_notes_crud_recall_and_relationship_block(tmp_path):
    memory = make_memory(tmp_path)
    joke = memory.add_note("Piada do pato de chapéu", kind="joke")
    assert joke is not None and joke["kind"] == "joke"
    assert memory.add_note("  piada do PATO de chapéu ", kind="joke") is None
    assert memory.add_note("x", kind="joke") is None
    try:
        memory.add_note("ok", kind="invalido")
    except ValueError:
        pass
    else:
        raise AssertionError("tipo inválido deveria falhar")

    loop = memory.add_note("Perguntar como foi a reunião de terça", kind="open_loop")
    assert loop is not None
    assert [item["id"] for item in memory.open_loops()] == [loop["id"]]

    updated = memory.update_note(loop["id"], content="Perguntar como foi a entrevista")
    assert updated is not None and "entrevista" in updated["content"]
    assert memory.get_note(99999) is None

    recall = memory.recall_notes("chapéu", limit=5)
    assert recall and recall[0]["id"] == joke["id"]
    block = memory.relationship_block("entrevista", session="a")
    assert "Memória de relacionamento" in block
    assert "Assunto em aberto" in block
    assert memory.delete_note(joke["id"]) is True
    assert memory.delete_note(joke["id"]) is False


def test_digests_are_kept_per_session_and_limited(tmp_path):
    memory = make_memory(tmp_path)
    memory.add_digest("a", "Conversa sobre café")
    memory.add_digest("a", "Conversa sobre gatos")
    memory.add_digest("b", "Outra sessão")
    assert memory.recent_digests("a") == ["Conversa sobre café", "Conversa sobre gatos"]
    assert memory.latest_digests(2) == ["Conversa sobre gatos", "Outra sessão"]
    block = memory.relationship_block("", session="a")
    assert "Resumo recente da convivência" in block
    assert "Conversa sobre café" in block


def test_wipe_clears_everything(tmp_path):
    memory = make_memory(tmp_path)
    memory.add_turn("a", "user", "olá")
    memory.add_fact("Gosta de café")
    memory.add_note("Piada interna", kind="joke")
    memory.add_digest("a", "Resumo do dia")

    memory.wipe()

    assert memory.stats() == {"turns": 0, "facts": 0}
    assert memory.all_facts() == []
    assert memory.all_notes() == []
    assert memory.latest_digests() == []
