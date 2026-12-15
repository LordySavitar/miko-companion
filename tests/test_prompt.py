from datetime import datetime

from app.config import Settings
from app.memory import Turn
from app.prompt import _time_of_day, build_messages, build_system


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
    assert "habilidades declarativas" in prompt


def test_persona_reflects_tools_and_natural_tone():
    settings = Settings()
    settings.user = {"name": "Lucas", "city": "Curitiba"}
    settings.persona = "config/persona.md"
    settings.agent.enabled = True

    prompt = build_system(settings, [], [])

    assert "você não tem essas ferramentas" not in prompt
    assert "Reaja antes de resolver" in prompt
    assert "Evite aberturas" in prompt
    assert "Usei a ferramenta X" in prompt
    assert "Exemplos de tom" in prompt


def test_tool_result_block_guides_natural_followup():
    settings = Settings()
    settings.agent.enabled = True
    prompt = build_system(
        settings,
        [],
        [],
        tool_context="Li o arquivo NOTA.txt: oi",
    )
    assert "Resultado de ferramenta local" in prompt
    assert "Lidere com o resultado" in prompt
    assert "pergunta" in prompt and "genérica" in prompt


def test_time_of_day_labels():
    assert _time_of_day(datetime(2026, 1, 1, 3, 0)) == "madrugada"
    assert _time_of_day(datetime(2026, 1, 1, 9, 0)) == "manhã"
    assert _time_of_day(datetime(2026, 1, 1, 15, 0)) == "tarde"
    assert _time_of_day(datetime(2026, 1, 1, 21, 0)) == "noite"
