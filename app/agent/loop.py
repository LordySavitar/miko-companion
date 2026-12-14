"""Loop de ferramentas: planeja, executa e prepara o contexto da resposta."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config import Settings
from ..llm import LLM
from ..tools import ToolContext, ToolRegistry
from .planner import PlanResult, ToolPlanner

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
)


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

    @property
    def used_tools(self) -> bool:
        return bool(self.steps)


class Agent:
    def __init__(self, llm: LLM, registry: ToolRegistry, settings: Settings) -> None:
        self.registry = registry
        self.settings = settings
        self.planner = ToolPlanner(llm, registry, settings)

    def should_plan(self, text: str) -> bool:
        if not self.settings.agent.enabled:
            return False
        clean = " ".join((text or "").lower().split())
        if len(clean) < 12:
            return False
        if clean in ("bom dia", "boa tarde", "boa noite", "oi", "olá", "ola", "tudo bem"):
            return False
        return any(hint in clean for hint in TASK_HINTS)

    async def plan_text(self, text: str, ctx: ToolContext) -> PlanResult:
        """Usado ao criar uma rotina: só os passos, sem executar."""
        return await self.planner.plan(text, ctx)

    async def run(self, text: str, ctx: ToolContext) -> AgentResult:
        plan = await self.planner.plan(text, ctx)
        if not plan.steps:
            return AgentResult(
                reply=plan.reply,
                usage=plan.usage,
                planned=bool(plan.reply),
            )
        steps: list[StepResult] = []
        for step in plan.steps:
            result = await self.registry.execute(step.tool, step.args, ctx)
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
        return AgentResult(
            steps=steps,
            context=self._format(steps),
            usage=plan.usage,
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
