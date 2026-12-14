"""Execução de habilidades declarativas: plano, dry-run e passos com confirmação."""

from __future__ import annotations

import asyncio
from typing import Any

from ..config import Settings
from ..tools import ToolContext, ToolPreview, ToolRegistry, ToolRunner
from .model import (
    Skill,
    SkillExecution,
    SkillPlan,
    SkillPreview,
    SkillStep,
    SkillStepOutcome,
)
from .template import TemplateError, has_unresolved, resolve
from .validate import ValidationResult, coerce_inputs, validate_skill

STEP_TIMEOUT = 30.0
MAX_CONTEXT = 12_000


class SkillExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        tool_runner: ToolRunner,
        settings: Settings,
    ) -> None:
        self.registry = registry
        self.tool_runner = tool_runner
        self.settings = settings

    # ------------------------------------------------------------- utilidades

    @staticmethod
    def _step_vars(outcomes: list[SkillStepOutcome]) -> dict[str, Any]:
        steps: dict[str, Any] = {}
        for outcome in outcomes:
            data = outcome.data if isinstance(outcome.data, dict) else {}
            steps[outcome.id] = {
                "summary": outcome.summary,
                "ok": outcome.ok,
                "error": outcome.error or "",
                "data": data,
            }
        return steps

    def _context(
        self, inputs: dict[str, Any], outcomes: list[SkillStepOutcome]
    ) -> dict[str, Any]:
        return {"inputs": inputs, "steps": self._step_vars(outcomes)}

    @staticmethod
    def _when_ok(
        when: dict[str, Any] | None,
        inputs: dict[str, Any],
        outcomes: dict[str, SkillStepOutcome],
    ) -> bool:
        if not when:
            return True
        if when.get("step"):
            ref = str(when["step"])
            outcome = outcomes.get(ref)
            if outcome is None:
                return False
            expected = bool(when.get("ok", True))
            return outcome.ok is expected
        if when.get("input"):
            name = str(when["input"])
            present = name in inputs
            if "equals" in when:
                expected = when.get("equals")
                actual = inputs.get(name)
                return actual == expected or str(actual) == str(expected)
            if "exists" in when:
                return present is bool(when.get("exists"))
            return bool(inputs.get(name))
        return True

    @staticmethod
    def _format(
        skill: Skill,
        outcomes: list[SkillStepOutcome],
        output: str = "",
    ) -> str:
        lines = [f'Habilidade "{skill.name}" (v{skill.version}):']
        for outcome in outcomes:
            if outcome.skipped:
                lines.append(f"- {outcome.id} ({outcome.tool}): pulado")
                continue
            status = "ok" if outcome.ok else "falhou"
            body = (outcome.summary or "").strip()
            if outcome.error and not body:
                body = outcome.error
            lines.append(f"- {outcome.id} ({outcome.tool}, {status}): {body}")
        if output:
            lines.append("")
            lines.append("Resultado:")
            lines.append(output)
        text = "\n".join(lines).strip()
        if len(text) > MAX_CONTEXT:
            text = text[:MAX_CONTEXT].rstrip() + "\n\n[… contexto truncado]"
        return text

    @staticmethod
    def _preview_from_tool(
        tool_name: str, step_id: str, preview: ToolPreview
    ) -> SkillPreview:
        return SkillPreview(
            tool=tool_name,
            step_id=step_id,
            title=preview.title,
            summary=preview.summary,
            diff=preview.diff,
            details=dict(preview.details or {}),
        )

    def _blocked_permissions(self, skill: Skill) -> list[str]:
        allowed = set(self.settings.agent.allowed_permissions or [])
        if "all" in allowed:
            return []
        return [perm for perm in skill.permissions if perm not in allowed]

    # ------------------------------------------------------------- plano/dry-run

    def plan(self, skill: Skill, inputs: dict[str, Any] | None, ctx: ToolContext) -> SkillPlan:
        validation: ValidationResult = validate_skill(skill, self.registry, self.settings)
        errors = list(validation.errors)
        warnings = list(validation.warnings)
        values, input_errors = coerce_inputs(skill, inputs)
        errors.extend(input_errors)
        blocked = self._blocked_permissions(skill)
        if blocked:
            errors.append(
                "Permissão bloqueada nas configurações do agente: "
                + ", ".join(blocked)
                + "."
            )
        steps_plan: list[dict[str, Any]] = []
        previews: list[SkillPreview] = []
        needs_confirmation = skill.confirm == "always"
        context = {"inputs": values, "steps": {}}
        for step in skill.steps:
            tool = self.registry.get(step.tool)
            risky = bool(
                tool and (tool.requires_confirmation or skill.confirm == "always")
            )
            if risky:
                needs_confirmation = True
            item: dict[str, Any] = {
                "id": step.id,
                "tool": step.tool,
                "args": step.args,
                "when": step.when,
                "continue_on_error": step.continue_on_error,
                "permissions": list(tool.permissions) if tool else [],
                "requires_confirmation": risky,
                "summary": tool.description if tool else "ferramenta desconhecida",
                "unresolved": False,
            }
            if tool is not None:
                if has_unresolved(step.args, context):
                    item["unresolved"] = True
                    item["summary"] = "Depende de um passo anterior."
                    if risky:
                        previews.append(
                            SkillPreview(
                                tool=step.tool,
                                step_id=step.id,
                                title=tool.name,
                                summary=(
                                    "Depende de um passo anterior; a prévia real "
                                    "aparece na execução."
                                ),
                                details={"unresolved": True},
                            )
                        )
                else:
                    try:
                        resolved = resolve(step.args, context)
                        item["args"] = resolved
                        if risky:
                            preview = self.tool_runner.policy.preview(tool, resolved, ctx)
                            previews.append(
                                self._preview_from_tool(step.tool, step.id, preview)
                            )
                            item["summary"] = preview.summary
                    except TemplateError as exc:
                        errors.append(f"Passo '{step.id}': {exc}")
            steps_plan.append(item)
        return SkillPlan(
            skill_id=skill.id,
            version=skill.version,
            inputs=values,
            steps=steps_plan,
            permissions=list(skill.permissions),
            errors=errors,
            warnings=warnings,
            needs_confirmation=needs_confirmation,
            previews=previews,
            executable=not errors and bool(skill.steps),
            dry_run=True,
        )

    # ------------------------------------------------------------- execução

    async def _execute_step(
        self,
        step: SkillStep,
        *,
        inputs: dict[str, Any],
        outcomes: list[SkillStepOutcome],
        ctx: ToolContext,
        source: str,
        confirmed: bool,
    ) -> SkillStepOutcome:
        context = self._context(inputs, outcomes)
        try:
            args = resolve(step.args, context)
        except TemplateError as exc:
            return SkillStepOutcome(
                id=step.id,
                tool=step.tool,
                args={},
                ok=False,
                summary=f"Variável não resolvida: {exc}",
                error=str(exc),
            )
        if not isinstance(args, dict):
            args = {}
        try:
            run = await asyncio.wait_for(
                self.tool_runner.execute(
                    step.tool, args, ctx, confirmed=confirmed, source=source
                ),
                timeout=STEP_TIMEOUT,
            )
        except TimeoutError:
            return SkillStepOutcome(
                id=step.id,
                tool=step.tool,
                args=args,
                ok=False,
                summary=f"Passo '{step.id}' excedeu {int(STEP_TIMEOUT)}s.",
                error="timeout",
            )
        if run.pending is not None:
            return SkillStepOutcome(
                id=step.id,
                tool=step.tool,
                args=args,
                ok=False,
                summary="Confirmação necessária.",
                error="confirmation_required",
            )
        result = run.result
        if result is None:
            return SkillStepOutcome(
                id=step.id,
                tool=step.tool,
                args=args,
                ok=False,
                summary="Ferramenta não respondeu.",
                error="no_result",
            )
        return SkillStepOutcome(
            id=step.id,
            tool=step.tool,
            args=args,
            ok=result.ok,
            summary=result.summary,
            data=result.data,
            error=result.error,
        )

    async def run(
        self,
        skill: Skill,
        inputs: dict[str, Any] | None,
        ctx: ToolContext,
        *,
        completed: list[SkillStepOutcome] | None = None,
        confirmed: bool = False,
    ) -> SkillExecution:
        validation = validate_skill(skill, self.registry, self.settings)
        errors = list(validation.errors)
        values, input_errors = coerce_inputs(skill, inputs)
        errors.extend(input_errors)
        blocked = self._blocked_permissions(skill)
        if blocked:
            errors.append(
                "Permissão bloqueada nas configurações do agente: "
                + ", ".join(blocked)
                + "."
            )
        if errors:
            return SkillExecution(
                skill_id=skill.id,
                version=skill.version,
                status="error",
                inputs=values,
                error=" ".join(errors),
                permissions=list(skill.permissions),
            )
        source = f"skill:{skill.id}@v{skill.version}"
        outcomes: list[SkillStepOutcome] = list(completed or [])
        done_ids = {item.id for item in outcomes}
        remaining = [step for step in skill.steps if step.id not in done_ids]
        confirm_needed = skill.confirm == "always" or any(
            bool(
                (tool := self.registry.get(step.tool))
                and tool.requires_confirmation
            )
            for step in skill.steps
        )

        if confirm_needed and not confirmed:
            # Executa só passos somente leitura até o primeiro passo com efeito.
            consumed = 0
            for step in remaining:
                tool = self.registry.get(step.tool)
                by_id = {item.id: item for item in outcomes}
                if not self._when_ok(step.when, values, by_id):
                    outcomes.append(
                        SkillStepOutcome(
                            id=step.id,
                            tool=step.tool,
                            args={},
                            ok=True,
                            summary="Pulado (condição não atendida).",
                            skipped=True,
                        )
                    )
                    consumed += 1
                    continue
                if (
                    tool is None
                    or not tool.read_only
                    or tool.requires_confirmation
                    or skill.confirm == "always"
                ):
                    break
                outcome = await self._execute_step(
                    step,
                    inputs=values,
                    outcomes=outcomes,
                    ctx=ctx,
                    source=source,
                    confirmed=False,
                )
                outcomes.append(outcome)
                consumed += 1
                if not outcome.ok and not step.continue_on_error:
                    return SkillExecution(
                        skill_id=skill.id,
                        version=skill.version,
                        status="error",
                        inputs=values,
                        steps=outcomes,
                        completed=outcomes,
                        context=self._format(skill, outcomes),
                        error=outcome.error or outcome.summary,
                        permissions=list(skill.permissions),
                    )
            pending = remaining[consumed:]
            if pending:
                previews: list[SkillPreview] = []
                context = self._context(values, outcomes)
                for step in pending:
                    tool = self.registry.get(step.tool)
                    if tool is None:
                        continue
                    risky = tool.requires_confirmation or skill.confirm == "always"
                    if not risky:
                        continue
                    if has_unresolved(step.args, context):
                        previews.append(
                            SkillPreview(
                                tool=step.tool,
                                step_id=step.id,
                                title=tool.name,
                                summary=(
                                    "Depende de um passo anterior; a prévia real "
                                    "aparece na execução."
                                ),
                                details={"unresolved": True},
                            )
                        )
                        continue
                    try:
                        resolved = resolve(step.args, context)
                        preview = self.tool_runner.policy.preview(tool, resolved, ctx)
                        previews.append(
                            self._preview_from_tool(step.tool, step.id, preview)
                        )
                    except TemplateError as exc:
                        previews.append(
                            SkillPreview(
                                tool=step.tool,
                                step_id=step.id,
                                title=tool.name,
                                summary=f"Variável pendente: {exc}",
                                details={"unresolved": True},
                            )
                        )
                return SkillExecution(
                    skill_id=skill.id,
                    version=skill.version,
                    status="pending",
                    inputs=values,
                    steps=outcomes,
                    completed=outcomes,
                    context=self._format(skill, outcomes),
                    pending_steps=pending,
                    previews=previews,
                    permissions=list(skill.permissions),
                )
            remaining = []
        else:
            remaining = [step for step in remaining if step.id not in done_ids]

        for step in remaining:
            by_id = {item.id: item for item in outcomes}
            if not self._when_ok(step.when, values, by_id):
                outcomes.append(
                    SkillStepOutcome(
                        id=step.id,
                        tool=step.tool,
                        args={},
                        ok=True,
                        summary="Pulado (condição não atendida).",
                        skipped=True,
                    )
                )
                continue
            tool = self.registry.get(step.tool)
            step_confirmed = bool(
                confirmed
                and tool is not None
                and (tool.requires_confirmation or skill.confirm == "always")
            )
            outcome = await self._execute_step(
                step,
                inputs=values,
                outcomes=outcomes,
                ctx=ctx,
                source=source,
                confirmed=step_confirmed,
            )
            outcomes.append(outcome)
            if not outcome.ok and not step.continue_on_error:
                return SkillExecution(
                    skill_id=skill.id,
                    version=skill.version,
                    status="error",
                    inputs=values,
                    steps=outcomes,
                    completed=outcomes,
                    context=self._format(skill, outcomes),
                    error=outcome.error or outcome.summary,
                    permissions=list(skill.permissions),
                )

        output = ""
        if skill.output:
            try:
                output = str(
                    resolve(skill.output, self._context(values, outcomes)) or ""
                )
            except TemplateError as exc:
                output = ""
                validation.warnings.append(f"Saída não resolvida: {exc}")
        if not output:
            last = next(
                (item for item in reversed(outcomes) if not item.skipped), None
            )
            output = last.summary if last is not None else ""
        return SkillExecution(
            skill_id=skill.id,
            version=skill.version,
            status="completed",
            inputs=values,
            steps=outcomes,
            completed=outcomes,
            context=self._format(skill, outcomes, output),
            output=output,
            permissions=list(skill.permissions),
        )
