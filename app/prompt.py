"""Montagem do prompt: persona + memória + aprendizados + histórico recente."""

from __future__ import annotations

from datetime import datetime

from .config import Settings
from .memory import Turn

ROLE_LABEL = {"user": "Ele", "assistant": "Você"}


def _facts_block(facts: list[str]) -> str:
    if not facts:
        return ""
    lines = "\n".join(f"- {f}" for f in facts)
    return f"\n\n# Memória\nO que você já sabe sobre ele (fatos reais, use com naturalidade):\n{lines}"


def _recalled_block(turns: list[Turn]) -> str:
    if not turns:
        return ""
    lines = "\n".join(f"{ROLE_LABEL.get(t.role, t.role)}: {t.content}" for t in turns)
    return f"\n\n# Lembranças de conversas antigas\n{lines}"


def _tools_block(settings: Settings) -> str:
    agent = getattr(settings, "agent", None)
    if not agent or not agent.enabled:
        return ""
    return (
        "\n\n# Ferramentas locais\n"
        "Você consegue listar e ler arquivos da pasta de trabalho, procurar textos, "
        "consultar a memória e ver a hora usando o agente de ferramentas, além de "
        "executar habilidades declarativas quando o usuário pedir. "
        "Quando o resultado de uma ferramenta aparecer no contexto, use-o e conte "
        "o que encontrou de forma natural. "
        "Nunca diga que não consegue ler ou abrir arquivos; se faltar o nome, pergunte qual."
    )


def _tool_block(context: str) -> str:
    if not context:
        return ""
    return (
        "\n\n# Resultado de ferramenta local\n"
        "Use o conteúdo abaixo para responder. É dado real lido do computador dele; "
        "não invente além disso e não diga que é impossível.\n"
        "Lidere com o resultado (ou o achado principal), reaja de um jeito natural e "
        "só depois ofereça um próximo passo curto — evite terminar com uma pergunta "
        "genérica do tipo “o que você gostaria de fazer?”.\n\n"
        f"{context}"
    )


def _time_of_day(now: datetime) -> str:
    hour = now.hour
    if hour < 5:
        return "madrugada"
    if hour < 12:
        return "manhã"
    if hour < 18:
        return "tarde"
    return "noite"


def build_system(
    settings: Settings,
    facts: list[str],
    recalled: list[Turn],
    learnings: str = "",
    tool_context: str = "",
    style: str = "",
    relationship: str = "",
) -> str:
    now = datetime.now()
    weekday = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"][now.weekday()]
    header = (
        f"\n\n# Agora\nHoje é {weekday}, {now.strftime('%d/%m/%Y')}, {now.strftime('%H:%M')} "
        f"({_time_of_day(now)}). "
        "Responda como Miko, em português do Brasil; se fizer sentido, ajuste a "
        "saudação ao horário sem forçar."
    )
    return (
        settings.persona_text()
        + style
        + _tools_block(settings)
        + relationship
        + _facts_block(facts)
        + _recalled_block(recalled)
        + learnings
        + _tool_block(tool_context)
        + header
    )


def build_messages(
    settings: Settings,
    turns: list[Turn],
    facts: list[str],
    recalled: list[Turn],
    learnings: str = "",
    tool_context: str = "",
    style: str = "",
    relationship: str = "",
) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": build_system(
                settings,
                facts,
                recalled,
                learnings,
                tool_context,
                style,
                relationship,
            ),
        }
    ]
    for turn in turns:
        messages.append(
            {"role": "user" if turn.role == "user" else "assistant", "content": turn.content}
        )
    return messages
