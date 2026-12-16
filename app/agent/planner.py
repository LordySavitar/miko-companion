"""Planejador de ferramentas: escolhe passos antes da resposta normal."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from ..config import Settings
from ..llm import LLM
from ..tools import ToolContext, ToolRegistry

log = logging.getLogger("miko.agent")

PLANNER_SYSTEM = """Você é o planejador de ferramentas da Miko, uma companheira de computador.
Receba o pedido do usuário e escolha ferramentas locais para atendê-lo.
Responda SOMENTE com um objeto JSON, sem texto fora do JSON, em um destes formatos:
{"steps": [{"tool": "files_list", "args": {"path": "."}, "reason": "..."}]}
ou
{"reply": "uma pergunta curta se faltar informação, ou a resposta se não precisar de ferramenta"}

Regras:
- use no máximo __MAX_STEPS__ passos;
- use apenas as ferramentas da lista;
- não invente caminhos, nomes de arquivos ou fatos;
- se o pedido for uma continuação curta ("sim", "leia", "pode", "abra", "mostre", "resuma"), use o contexto recente e o resultado da última ferramenta para escolher a ferramenta e os argumentos;
- se o usuário confirmar uma oferta de leitura ("Quer que eu leia...?"), chame files_read com o caminho do arquivo citado;
- você consegue ler arquivos com files_read; nunca responda que não consegue ler;
- para criar, sobrescrever ou acrescentar arquivos no workspace use files_write; para mover para a lixeira use files_delete; o app pede confirmação antes;
- para a casa use home_status (estado) e home_control (ação); o app pede confirmação no controle;
- para Echo/Alexa use alexa_devices, alexa_speak, alexa_routine (o app pede confirmação), alexa_volume e alexa_stop;
- para o Modo Gaming use game_state (estado do jogo ativo), game_action (ação allowlist do jogo) e game_say (fala da Miko no jogo); ações de maior risco pedem confirmação e o modo do jogo pode bloquear controle;
- não peça permissão em texto: proponha a ferramenta, que o app cuida da confirmação;
- se o pedido for conversa normal, saudação ou opinião, use "reply";
- se faltar um dado essencial (qual arquivo, qual pasta), use "reply" pedindo;
- não peça permissão: o app decide o que está liberado.
"""


@dataclass
class PlanStep:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    reason: str = ""


@dataclass
class PlanResult:
    steps: list[PlanStep] = field(default_factory=list)
    reply: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    source: str = "none"


def _parse_plan_data(data: dict[str, Any] | None) -> PlanResult | None:
    if not isinstance(data, dict):
        return None
    raw_steps = data.get("steps")
    if isinstance(raw_steps, dict):
        raw_steps = [raw_steps]
    if raw_steps is None and data.get("tool"):
        raw_steps = [data]
    steps: list[PlanStep] = []
    if isinstance(raw_steps, list):
        for item in raw_steps:
            if not isinstance(item, dict):
                continue
            name = str(item.get("tool") or item.get("name") or "").strip()
            args = item.get("args") or item.get("arguments") or {}
            if not name or not isinstance(args, dict):
                continue
            steps.append(
                PlanStep(tool=name, args=args, reason=str(item.get("reason") or ""))
            )
    reply = str(data.get("reply") or data.get("message") or "").strip()
    if not steps and not reply:
        return None
    return PlanResult(steps=steps, reply=reply)


class ToolPlanner:
    def __init__(self, llm: LLM, registry: ToolRegistry, settings: Settings) -> None:
        self.llm = llm
        self.registry = registry
        self.settings = settings

    def _catalog(self) -> str:
        lines: list[str] = []
        for tool in self.registry.list():
            params = json.dumps(tool.parameters, ensure_ascii=False)
            lines.append(f"- {tool.name}: {tool.description} args: {params}")
        return "\n".join(lines)

    def _clean_steps(self, steps: list[PlanStep], ctx: ToolContext) -> list[PlanStep]:
        limit = max(1, int(self.settings.agent.max_steps or 3))
        cleaned: list[PlanStep] = []
        for step in steps:
            if len(cleaned) >= limit:
                break
            tool = self.registry.get(step.tool)
            if tool is None:
                log.debug("planejador escolheu ferramenta desconhecida: %s", step.tool)
                continue
            if not self.registry.allowed(tool, ctx):
                log.info("ferramenta %s bloqueada por permissão", step.tool)
                continue
            cleaned.append(step)
        return cleaned

    async def plan(
        self,
        text: str,
        ctx: ToolContext,
        *,
        history: list[dict[str, str]] | None = None,
        tool_context: str = "",
    ) -> PlanResult:
        text = (text or "").strip()
        if not text:
            return PlanResult()
        timeout = max(5.0, float(self.settings.agent.plan_timeout or 25.0))
        system = (
            PLANNER_SYSTEM.replace(
                "__MAX_STEPS__", str(max(1, int(self.settings.agent.max_steps or 3)))
            )
            + "\nFerramentas disponíveis:\n"
            + self._catalog()
        )
        messages: list[dict[str, object]] = [{"role": "system", "content": system}]
        if tool_context:
            messages.append(
                {
                    "role": "system",
                    "content": "Resultado da última ferramenta:\n" + tool_context[:8000],
                }
            )
        for item in (history or [])[-6:]:
            role = str(item.get("role") or "user")
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            messages.append(
                {
                    "role": "assistant" if role == "assistant" else "user",
                    "content": content,
                }
            )
        messages.append({"role": "user", "content": text})
        usage: dict[str, Any] = {}

        # 1) tenta function calling nativo (OpenAI/OpenRouter/Ollama)
        try:
            data = await asyncio.wait_for(
                self.llm.plan(messages, self.registry.schemas(), usage),
                timeout=timeout,
            )
            reported = data.get("usage")
            if isinstance(reported, dict):
                usage.update(reported)
            calls = data.get("calls") or []
            if calls:
                steps = [
                    PlanStep(
                        tool=str(call.get("name") or ""),
                        args=dict(call.get("args") or {}),
                    )
                    for call in calls
                    if isinstance(call, dict)
                ]
                cleaned = self._clean_steps(steps, ctx)
                if cleaned:
                    return PlanResult(
                        steps=cleaned, usage=usage, source="native"
                    )
            content = str(data.get("content") or "").strip()
            parsed = _parse_plan_data(_loads(content))
            if parsed is not None:
                parsed.steps = self._clean_steps(parsed.steps, ctx)
                parsed.usage = usage
                parsed.source = "native"
                return parsed
            if content:
                return PlanResult(reply=content, usage=usage, source="native")
        except Exception as exc:  # noqa: BLE001 - tools podem não ser suportadas
            log.debug("function calling indisponível; usando JSON: %s", exc)

        # 2) fallback JSON (funciona em modelos sem tools)
        try:
            data = await asyncio.wait_for(
                self.llm.complete_json(messages, usage),
                timeout=timeout,
            )
            parsed = _parse_plan_data(data)
            if parsed is not None:
                parsed.steps = self._clean_steps(parsed.steps, ctx)
                parsed.usage = usage
                parsed.source = "json"
                return parsed
        except Exception as exc:  # noqa: BLE001 - planejador é opcional
            log.debug("planejador JSON falhou: %s", exc)

        return PlanResult(usage=usage, source="none")


def _loads(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    if not raw:
        return None
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    if start == -1:
        return None
    body = raw[start:]
    try:
        data = json.loads(body)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass
    # Alguns modelos devolvem o JSON do plano como texto com uma chave extra
    # (ex.: "...}}]}"). Tenta remover uma chave/colchete por vez.
    for index in range(len(body) - 1, -1, -1):
        if body[index] not in "}]":
            continue
        candidate = body[:index] + body[index + 1 :]
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    return None
