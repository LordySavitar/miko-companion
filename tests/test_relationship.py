from fastapi.testclient import TestClient

from app import local_mode, main
from app.learning import Learning
from app.local_mode import handle
from app.memory import Memory


def test_chat_commands_capture_relationship_notes(tmp_path):
    memory = Memory(tmp_path / "memory.db")
    from app.config import Settings

    settings = Settings()
    action = handle(settings, memory, None, "piada interna: o pato de chapéu")
    assert action is not None and action.kind == "memory_note"
    assert "Piada interna" in action.reply
    notes = memory.all_notes()
    assert notes[0]["kind"] == "joke"
    assert notes[0]["content"] == "o pato de chapéu"

    duplicate = handle(settings, memory, None, "piada interna: o pato de chapéu")
    assert duplicate is not None and "já" in duplicate.reply

    for text, kind, content in (
        ("assunto sensível: trabalho do irmão", "sensitive", "trabalho do irmão"),
        ("promessa: levar café sexta", "promise", "levar café sexta"),
        ("assunto em aberto: como foi a entrevista", "open_loop", "como foi a entrevista"),
    ):
        result = handle(settings, memory, None, text)
        assert result is not None and result.kind == "memory_note", text
        assert any(
            note["kind"] == kind and content in note["content"]
            for note in memory.all_notes()
        )


def test_parse_extraction_supports_object_and_legacy_array():
    facts, notes, summary = main._parse_extraction(
        '{"facts": ["Tem um gato chamado Tofu", "Trabalha como designer"], '
        '"notes": [{"kind": "open_loop", "content": "Perguntar da entrevista"}, '
        '{"kind": "invalido", "content": "ignorar"}], '
        '"summary": "Falou sobre o gato e o trabalho."}'
    )
    assert facts == ["Tem um gato chamado Tofu", "Trabalha como designer"]
    assert notes == [("open_loop", "Perguntar da entrevista")]
    assert summary == "Falou sobre o gato e o trabalho."

    legacy_facts, legacy_notes, legacy_summary = main._parse_extraction(
        '["Gosta de café", "Mora em Curitiba"]'
    )
    assert legacy_facts == ["Gosta de café", "Mora em Curitiba"]
    assert legacy_notes == []
    assert legacy_summary == ""


def test_relationship_notes_api(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "memory", Memory(tmp_path / "memory.db"))
    with TestClient(main.app) as client:
        created = client.post(
            "/api/memory/notes",
            json={"kind": "open_loop", "content": "Perguntar da viagem"},
        )
        assert created.status_code == 200, created.text
        item = created.json()["item"]
        assert item["kind"] == "open_loop"

        listing = client.get("/api/memory/notes").json()
        assert "open_loop" in listing["kinds"]
        assert any(entry["id"] == item["id"] for entry in listing["items"])

        updated = client.put(
            f"/api/memory/notes/{item['id']}",
            json={"content": "Perguntar da viagem de fim de ano"},
        )
        assert updated.status_code == 200
        assert "fim de ano" in updated.json()["item"]["content"]

        duplicate = client.post(
            "/api/memory/notes",
            json={"kind": "open_loop", "content": "Perguntar da viagem de fim de ano"},
        )
        assert duplicate.status_code == 400

        invalid = client.post(
            "/api/memory/notes", json={"kind": "qualquer", "content": "nada"}
        )
        assert invalid.status_code == 400

        config = client.get("/api/config").json()
        assert config["relationship"]["notes"] == 1

        deleted = client.delete(f"/api/memory/notes/{item['id']}")
        assert deleted.status_code == 200
        assert deleted.json()["items"] == []
        missing = client.delete(f"/api/memory/notes/{item['id']}")
        assert missing.status_code == 404


def test_local_knowledge_lists_relationship_notes(tmp_path):
    memory = Memory(tmp_path / "memory.db")
    learning = Learning(tmp_path / "learning.db")
    memory.add_note("Piada do pato", kind="joke")
    reply = local_mode._knowledge_reply(memory, learning)
    assert "Memórias de relacionamento" in reply
    assert "Piada interna: Piada do pato" in reply
