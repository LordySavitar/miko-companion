"""Loop de ferramentas: planeja, executa e prepara o contexto da resposta."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from ..config import Settings
from ..llm import LLM
from ..tools import (
    ToolContext,
    ToolPolicy,
    ToolRegistry,
    ToolRequest,
    ToolRunner,
)
from .planner import PlanResult, PlanStep, ToolPlanner

MAX_CONTEXT = 12_000

# Verbos/pedidos que costumam precisar de ferramenta. Conversa normal não entra.
TASK_HINTS = (
    "liste",
    "listar",
    "listagem",
    "leia",
    "ler",
    "procure",
    "procurar",
    "pesquise",
    "busque",
    "buscar",
    "resuma",
    "resumir",
    "resumo",
    "quantos",
    "quantas",
    "quais",
    "onde",
    "organize",
    "organizar",
    "compare",
    "comparar",
    "calcule",
    "calcular",
    "verifique",
    "verificar",
    "mostre",
    "mostrar",
    "abra",
    "abrir",
    "o que tem",
    "o que há",
    "o que ha",
    "me diga",
    "me diz",
    "traga",
    "crie",
    "criar",
    "grave",
    "gravar",
    "salve",
    "salvar",
    "escreva",
    "escrever",
    "apague",
    "apagar",
    "desligue",
    "desligar",
    "ligue",
    "ligar",
    "acenda",
    "acender",
    "ajuste",
    "ajustar",
    "inventário",
    "inventario",
    "no jogo",
    "no minecraft",
    "me segue",
    "me siga",
    "vem aqui",
    "ataca",
    "zumbi",
    "hostil",
    "pega os itens",
)

# Continuações curtas depois de uma oferta da Miko ("Quer que eu leia...?").
FOLLOW_UP_WORDS = {
    "sim",
    "s",
    "pode",
    "claro",
    "quero",
    "ok",
    "okay",
    "beleza",
    "manda",
    "isso",
    "leia",
    "ler",
    "mostre",
    "mostra",
    "abra",
    "abre",
    "resuma",
    "resumir",
    "continue",
    "por favor",
    "pode ler",
    "sim por favor",
    "leia ele",
    "leia ela",
    "leia isso",
    "leia esse",
    "leia essa",
    "leia o arquivo",
    "leia o conteudo",
    "leia o conteúdo",
    "manda ver",
}
FILE_CUES = (
    "ler",
    "leia",
    "conteudo",
    "conteúdo",
    "arquivo",
    "pasta",
    "documento",
    "abrir",
    "abra",
    "resumir",
    "resuma",
    "resumo",
    "listar",
    "liste",
    "lista",
    "procurar",
    "mostrar",
    "mostre",
    "pdf",
    "txt",
    "planilha",
    "csv",
    "docx",
    "xlsx",
    "md",
)
FILE_RE = re.compile(
    r"([\wÀ-ÿ][\wÀ-ÿ\-]*\.(?:txt|md|markdown|csv|tsv|pdf|docx|xlsx|xlsm|json|"
    r"ya?ml|py|js|html?|css|log|xml|sql))\b",
    re.IGNORECASE,
)


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _norm(text: str) -> str:
    return " ".join((text or "").lower().split()).strip(" .,!?;:")


def _extract_filenames(text: str) -> list[str]:
    names: list[str] = []
    for match in FILE_RE.finditer(text or ""):
        name = match.group(1).strip().strip("\"'“”‘’")
        if name and name not in names:
            names.append(name)
    return names


def _extract_filename(text: str) -> str | None:
    names = _extract_filenames(text)
    return names[0] if len(names) == 1 else None


def is_follow_up(
    text: str, last_assistant: str = "", has_tool_context: bool = False
) -> bool:
    """Detecta 'Sim'/'Leia' depois de uma oferta de arquivo/ferramenta."""
    clean = _norm(text)
    if not clean or len(clean.split()) > 6:
        return False
    if clean not in FOLLOW_UP_WORDS and not re.match(
        r"^(sim|s|leia|ler|pode|claro|quero|ok|okay|beleza|manda|mostre|mostra|"
        r"abra|abre|resuma|resumir|continue)\b",
        clean,
    ):
        return False
    assistant = _fold(last_assistant)
    has_file = _extract_filename(last_assistant) is not None
    if not has_file and not any(term in assistant for term in FILE_CUES):
        return False
    return bool(has_tool_context or has_file)


def resolve_follow_up(
    text: str,
    last_assistant: str = "",
    last_tool_context: str = "",
    last_steps: list[Any] | None = None,
) -> list[PlanStep] | None:
    """Caminho determinístico para 'Sim'/'Leia' após listar um único arquivo."""
    if not is_follow_up(
        text,
        last_assistant,
        bool(last_tool_context) or bool(_extract_filename(last_assistant)),
    ):
        return None
    clean = _norm(text)
    if not re.match(
        r"^(sim|s|pode|claro|quero|ok|okay|beleza|manda|isso|leia|ler|mostre|"
        r"mostra|abra|abre|continue|por favor)\b",
        clean,
    ):
        return None
    for step in reversed(last_steps or []):
        if isinstance(step, dict):
            tool = step.get("tool") or ""
            data = step.get("data")
        else:
            tool = getattr(step, "tool", "")
            data = getattr(step, "data", None)
        if tool != "files_list" or not isinstance(data, dict):
            continue
        entries = data.get("entries") or []
        files = [
            entry
            for entry in entries
            if isinstance(entry, dict) and not entry.get("is_dir") and entry.get("path")
        ]
        if len(files) == 1:
            return [PlanStep("files_read", {"path": str(files[0]["path"])})]
        if len(files) > 1:
            return None
    name = _extract_filename(last_assistant)
    if name:
        return [PlanStep("files_read", {"path": name})]
    matches = re.findall(r"-\s*📄\s*(.+?)\s*\(", last_tool_context or "")
    if len(matches) == 1:
        return [PlanStep("files_read", {"path": matches[0].strip()})]
    return None


@dataclass
class StepResult:
    tool: str
    args: dict[str, Any]
    ok: bool
    summary: str
    data: Any = None
    error: str | None = None


@dataclass
class AgentResult:
    steps: list[StepResult] = field(default_factory=list)
    context: str = ""
    reply: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    planned: bool = False
    pending: ToolRequest | None = None
    remaining: list[PlanStep] = field(default_factory=list)

    @property
    def used_tools(self) -> bool:
        return bool(self.steps)


class Agent:
    def __init__(
        self,
        llm: LLM,
        registry: ToolRegistry,
        settings: Settings,
        runner: ToolRunner | None = None,
    ) -> None:
        self.registry = registry
        self.settings = settings
        self.planner = ToolPlanner(llm, registry, settings)
        self.runner = runner or ToolRunner(registry, ToolPolicy(settings))

    def should_plan(self, text: str, *, follow_up: bool = False) -> bool:
        if not self.settings.agent.enabled:
            return False
        if follow_up:
            return True
        clean = " ".join((text or "").lower().split())
        if len(clean) < 12:
            return False
        if clean in ("bom dia", "boa tarde", "boa noite", "oi", "olá", "ola", "tudo bem"):
            return False
        return any(hint in clean for hint in TASK_HINTS)

    async def plan_text(self, text: str, ctx: ToolContext) -> PlanResult:
        """Usado ao criar uma rotina: só os passos, sem executar."""
        return await self.planner.plan(text, ctx)

    async def run(
        self,
        text: str,
        ctx: ToolContext,
        *,
        history: list[dict[str, str]] | None = None,
        tool_context: str = "",
        follow_up: bool = False,
        last_assistant: str = "",
        last_steps: list[Any] | None = None,
    ) -> AgentResult:
        planned: list[PlanStep] = []
        usage: dict[str, Any] = {}
        if follow_up:
            direct = resolve_follow_up(
                text, last_assistant, tool_context, last_steps
            )
            if direct:
                planned = direct
        if not planned:
            plan = await self.planner.plan(
                text, ctx, history=history, tool_context=tool_context
            )
            usage = plan.usage
            if not plan.steps:
                return AgentResult(
                    reply=plan.reply,
                    usage=usage,
                    planned=bool(plan.reply),
                )
            planned = plan.steps
        source = "follow_up" if follow_up else "agent"
        # Tudo ou nada: se qualquer passo for negado ou exigir confirmação,
        # nenhum passo é executado antes da decisão do usuário.
        for step in planned:
            tool = self.registry.get(step.tool)
            if tool is None:
                continue
            decision = self.runner.policy.check(tool, step.args, ctx)
            if decision.action == "deny":
                run = await self.runner.execute(
                    step.tool, step.args, ctx, source=source
                )
                result = run.result
                if result is not None:
                    failed = StepResult(
                        tool=step.tool,
                        args=step.args,
                        ok=False,
                        summary=result.summary,
                        error=result.error,
                    )
                    return AgentResult(
                        steps=[failed],
                        context=self._format([failed]),
                        usage=usage,
                        planned=True,
                    )
        for step in planned:
            tool = self.registry.get(step.tool)
            if tool is None:
                continue
            decision = self.runner.policy.check(tool, step.args, ctx)
            if decision.action == "confirm":
                run = await self.runner.execute(
                    step.tool, step.args, ctx, source=source
                )
                if run.pending is not None:
                    return AgentResult(
                        pending=run.pending,
                        remaining=list(planned),
                        usage=usage,
                        planned=True,
                    )
        steps: list[StepResult] = []
        for step in planned:
            run = await self.runner.execute(step.tool, step.args, ctx, source=source)
            result = run.result
            if result is None:
                continue
            steps.append(
                StepResult(
                    tool=step.tool,
                    args=step.args,
                    ok=result.ok,
                    summary=result.summary,
                    data=result.data,
                    error=result.error,
                )
            )
            if not result.ok and result.error in ("permission_denied", "unknown_tool"):
                break
        return AgentResult(
            steps=steps,
            context=self._format(steps),
            usage=usage,
            planned=True,
        )

    @staticmethod
    def _format(steps: list[StepResult]) -> str:
        lines: list[str] = []
        for step in steps:
            status = "ok" if step.ok else "falhou"
            header = f"Ferramenta {step.tool} ({status}):"
            body = (step.summary or "").strip()
            if step.error and not body:
                body = step.error
            lines.append(header)
            lines.append(body)
            lines.append("")
        text = "\n".join(lines).strip()
        if len(text) > MAX_CONTEXT:
            text = text[:MAX_CONTEXT].rstrip() + "\n\n[… contexto truncado]"
        return text
