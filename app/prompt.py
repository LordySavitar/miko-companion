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


def _summary_block(summary: str) -> str:
    text = (summary or "").strip()
    if not text:
        return ""
    return (
        "\n\n# Resumo da conversa anterior\n"
        "Use para lembrar do que foi conversado antes das falas recentes; "
        "não recite o resumo, apenas use com naturalidade:\n"
        f"{text}"
    )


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


def _header() -> str:
    now = datetime.now()
    weekday = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"][now.weekday()]
    return (
        f"\n\n# Agora\nHoje é {weekday}, {now.strftime('%d/%m/%Y')}, {now.strftime('%H:%M')} "
        f"({_time_of_day(now)}). "
        "Responda como Miko, em português do Brasil; se fizer sentido, ajuste a "
        "saudação ao horário sem forçar."
    )


def _context_blocks(
    settings: Settings,
    facts: list[str],
    recalled: list[Turn],
    learnings: str,
    tool_context: str,
    style: str,
    relationship: str,
    conversation_summary: str,
    gaming_context: str = "",
) -> list[tuple[str, bool]]:
    return [
        (settings.persona_text(), False),
        (style, False),
        (_tools_block(settings), False),
        (gaming_context, True),
        (relationship, True),
        (_summary_block(conversation_summary), True),
        (_facts_block(facts), True),
        (_recalled_block(recalled), True),
        (learnings, True),
        (_tool_block(tool_context), True),
        (_header(), False),
    ]


def estimate_tokens(text: str) -> int:
    """Aproximação local (~4 caracteres por token) para orçamento de contexto."""
    return max(1, (len(str(text or "")) + 3) // 4)


def _clip_text(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    marker = "\n[… truncado …]\n"
    if limit <= len(marker) + 24:
        return text[: max(0, limit - 1)] + "…"
    room = limit - len(marker)
    head = max(12, int(room * 0.65))
    tail = max(0, room - head)
    clipped = text[:head].rstrip() + marker
    if tail:
        clipped += text[-tail:].lstrip()
    return clipped[:limit]


def build_system(
    settings: Settings,
    facts: list[str],
    recalled: list[Turn],
    learnings: str = "",
    tool_context: str = "",
    style: str = "",
    relationship: str = "",
    conversation_summary: str = "",
    gaming_context: str = "",
) -> str:
    blocks = _context_blocks(
        settings,
        facts,
        recalled,
        learnings,
        tool_context,
        style,
        relationship,
        conversation_summary,
        gaming_context,
    )
    return "".join(text for text, _optional in blocks if text)


def build_messages(
    settings: Settings,
    turns: list[Turn],
    facts: list[str],
    recalled: list[Turn],
    learnings: str = "",
    tool_context: str = "",
    style: str = "",
    relationship: str = "",
    conversation_summary: str = "",
    context_budget_tokens: int | None = None,
    gaming_context: str = "",
) -> list[dict[str, str]]:
    messages = [
        {"role": "user" if turn.role == "user" else "assistant", "content": turn.content}
        for turn in turns
    ]
    if context_budget_tokens is None:
        system = build_system(
            settings,
            facts,
            recalled,
            learnings,
            tool_context,
            style,
            relationship,
            conversation_summary,
            gaming_context,
        )
        return [{"role": "system", "content": system}] + messages

    budget = max(256, int(context_budget_tokens))
    blocks = _context_blocks(
        settings,
        facts,
        recalled,
        learnings,
        tool_context,
        style,
        relationship,
        conversation_summary,
        gaming_context,
    )

    def total_tokens() -> int:
        system = "".join(text for text, _optional in blocks if text)
        return estimate_tokens(system) + sum(
            estimate_tokens(item["content"]) + 4 for item in messages
        )

    # 1) Descarta primeiro as falas mais antigas, preservando a atual (última).
    while total_tokens() > budget and len(messages) > 1:
        messages.pop(0)

    # 2) Depois comprime os blocos opcionais, do maior para o menor.
    while total_tokens() > budget:
        candidates = [
            index
            for index, (text, optional) in enumerate(blocks)
            if optional and text
        ]
        if not candidates:
            break
        largest = max(candidates, key=lambda index: len(blocks[index][0]))
        text = blocks[largest][0]
        before = total_tokens()
        if len(text) <= 120:
            blocks[largest] = ("", True)
        else:
            blocks[largest] = (_clip_text(text, max(80, int(len(text) * 0.65))), True)
        if total_tokens() >= before:
            break

    system = "".join(text for text, _optional in blocks if text)
    return [{"role": "system", "content": system}] + messages
