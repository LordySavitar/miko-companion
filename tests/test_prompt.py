from app.config import Settings
from app.memory import Turn
from app.prompt import build_messages, build_system


def test_persona_placeholders_are_replaced():
    settings = Settings()
    settings.user = {"name": "Lucas", "city": "Curitiba"}
    settings.persona = "config/persona.md"

    prompt = build_system(settings, [], [])
    assert "Lucas" in prompt
    assert "Curitiba" in prompt
    assert "{user_name}" not in prompt


def test_facts_and_recalled_turns_enter_the_prompt():
    settings = Settings()
    settings.user = {"name": "Lucas", "city": "Curitiba"}

    prompt = build_system(
        settings,
        ["Tem um gato chamado Tofu"],
        [Turn(1, "user", "meu aniversário é em março")],
    )
    assert "Tofu" in prompt
    assert "aniversário" in prompt


def test_messages_end_with_current_turn():
    settings = Settings()
    turns = [Turn(1, "user", "oi"), Turn(2, "assistant", "olá"), Turn(3, "user", "tudo bem?")]

    messages = build_messages(settings, turns, [], [])

    assert messages[0]["role"] == "system"
    assert messages[-1] == {"role": "user", "content": "tudo bem?"}
    assert [m["role"] for m in messages[1:]] == ["user", "assistant", "user"]


def test_tools_note_appears_when_agent_enabled():
    settings = Settings()
    settings.agent.enabled = True
    prompt = build_system(settings, [], [])
    assert "Ferramentas locais" in prompt
    assert "Nunca diga que não consegue ler" in prompt
