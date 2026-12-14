"""Validação de habilidades e de entradas."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from ..tools import ToolRegistry
from .model import CONFIRM_MODES, INPUT_TYPES, TRIGGER_TYPES, Skill
from .template import find_variables

SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
KNOWN_PERMISSIONS = {"read", "memory", "time", "routines", "write", "home"}


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def slugify(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return (slug or "habilidade")[:48].strip("-") or "habilidade"


def required_inputs(skill: Skill) -> list[str]:
    return [
        item.name
        for item in skill.inputs
        if item.required and item.default is None
    ]


def _to_number(text: str) -> float | None:
    cleaned = str(text).strip().replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def coerce_inputs(
    skill: Skill, provided: dict[str, Any] | None
) -> tuple[dict[str, Any], list[str]]:
    provided = provided or {}
    values: dict[str, Any] = {}
    errors: list[str] = []
    for item in skill.inputs:
        raw = provided.get(item.name, item.default)
        missing = raw is None or (isinstance(raw, str) and not raw.strip())
        if item.required and missing:
            errors.append(f"Falta a entrada obrigatória “{item.label or item.name}”.")
            continue
        if missing:
            continue
        if item.type == "string":
            if isinstance(raw, (dict, list)):
                errors.append(f"A entrada “{item.name}” precisa ser texto.")
                continue
            values[item.name] = str(raw)
        elif item.type == "integer":
            if isinstance(raw, bool):
                errors.append(f"A entrada “{item.name}” precisa ser inteiro.")
                continue
            if isinstance(raw, int):
                values[item.name] = raw
            else:
                number = _to_number(str(raw))
                if number is None or not number.is_integer():
                    errors.append(f"A entrada “{item.name}” precisa ser inteiro.")
                    continue
                values[item.name] = int(number)
        elif item.type == "number":
            if isinstance(raw, bool):
                errors.append(f"A entrada “{item.name}” precisa ser número.")
                continue
            if isinstance(raw, (int, float)):
                values[item.name] = float(raw)
            else:
                number = _to_number(str(raw))
                if number is None:
                    errors.append(f"A entrada “{item.name}” precisa ser número.")
                    continue
                values[item.name] = number
        elif item.type == "boolean":
            if isinstance(raw, bool):
                values[item.name] = raw
            elif isinstance(raw, (int, float)) and raw in (0, 1):
                values[item.name] = bool(raw)
            elif str(raw).strip().lower() in ("true", "sim", "s", "1", "yes", "on"):
                values[item.name] = True
            elif str(raw).strip().lower() in ("false", "nao", "não", "n", "0", "no", "off"):
                values[item.name] = False
            else:
                errors.append(f"A entrada “{item.name}” precisa ser verdadeiro/falso.")
        elif item.type == "choice":
            value = str(raw)
            if item.options and value not in item.options:
                errors.append(
                    f"A entrada “{item.name}” precisa ser uma de: "
                    + ", ".join(item.options)
                )
                continue
            values[item.name] = value
        else:
            errors.append(f"Tipo de entrada desconhecido em “{item.name}”: {item.type}.")
    return values, errors


def _literal_type_error(key: str, expected: str | None, value: Any) -> str | None:
    if isinstance(value, str) and "{{" in value:
        return None  # resolvido em runtime
    if expected == "string" and not isinstance(value, str):
        return f"O argumento '{key}' precisa ser texto."
    if expected == "integer" and (
        isinstance(value, bool) or not isinstance(value, int)
    ):
        return f"O argumento '{key}' precisa ser um número inteiro."
    if expected == "number" and (
        isinstance(value, bool) or not isinstance(value, (int, float))
    ):
        return f"O argumento '{key}' precisa ser número."
    if expected == "boolean" and not isinstance(value, bool):
        return f"O argumento '{key}' precisa ser verdadeiro/falso."
    return None


def _check_step_vars(
    vars_: list[str],
    inputs: set[str],
    previous_steps: set[str],
    all_steps: set[str],
    *,
    allow_future: bool,
    step_id: str,
) -> list[str]:
    errors: list[str] = []
    allowed_steps = all_steps if allow_future else previous_steps
    for path in vars_:
        parts = path.split(".")
        if parts[0] == "inputs":
            if len(parts) != 2 or parts[1] not in inputs:
                errors.append(f"Passo '{step_id}': entrada inexistente em {{{{{path}}}}}.")
        elif parts[0] == "steps":
            if len(parts) < 3:
                errors.append(f"Passo '{step_id}': variável inválida {{{{{path}}}}}.")
                continue
            ref = parts[1]
            if ref not in allowed_steps:
                errors.append(
                    f"Passo '{step_id}': referência a passo inexistente ou futuro “{ref}”."
                )
                continue
            if parts[2] not in ("summary", "ok", "error", "data"):
                errors.append(
                    f"Passo '{step_id}': campo inválido “{parts[2]}” em {{{{{path}}}}}."
                )
        else:
            errors.append(f"Passo '{step_id}': variável desconhecida {{{{{path}}}}}.")
    return errors


def validate_skill(
    skill: Skill, registry: ToolRegistry, settings: Any
) -> ValidationResult:
    result = ValidationResult()
    errors = result.errors
    warnings = result.warnings
    max_steps = max(1, int(getattr(settings.skills, "max_steps", 10) or 10))
    max_inputs = max(1, int(getattr(settings.skills, "max_inputs", 8) or 8))

    if not SKILL_ID_RE.match(skill.id or ""):
        errors.append(
            "O id da habilidade deve usar letras minúsculas, números e hífen (até 64)."
        )
    if not skill.name:
        errors.append("A habilidade precisa de um nome.")
    if skill.trigger.get("type") not in TRIGGER_TYPES:
        errors.append("Tipo de gatilho inválido (use manual ou phrase).")
    if skill.trigger.get("type") == "phrase" and not skill.trigger.get("phrases"):
        errors.append("Gatilho por frase precisa de pelo menos uma frase.")
    if skill.confirm not in CONFIRM_MODES:
        errors.append("confirm deve ser 'on_risk' ou 'always'.")

    if len(skill.inputs) > max_inputs:
        errors.append(f"Máximo de {max_inputs} entradas por habilidade.")
    input_names: set[str] = set()
    for item in skill.inputs:
        if not item.name:
            errors.append("Entrada sem nome.")
            continue
        if item.name in input_names:
            errors.append(f"Entrada duplicada: {item.name}.")
        input_names.add(item.name)
        if item.type not in INPUT_TYPES:
            errors.append(f"Entrada '{item.name}': tipo inválido “{item.type}”.")
        if item.type == "choice" and not item.options:
            errors.append(f"Entrada '{item.name}': choice precisa de options.")

    if not skill.steps:
        errors.append("A habilidade precisa de pelo menos um passo.")
    if len(skill.steps) > max_steps:
        errors.append(f"Máximo de {max_steps} passos por habilidade.")

    tool_permissions: set[str] = set()
    seen_steps: set[str] = set()
    all_steps = {step.id for step in skill.steps if step.id}
    for index, step in enumerate(skill.steps):
        if not step.id:
            errors.append(f"Passo {index + 1} sem id.")
            continue
        if step.id in seen_steps:
            errors.append(f"Passo duplicado: {step.id}.")
        seen_steps.add(step.id)
        tool = registry.get(step.tool)
        if tool is None:
            errors.append(f"Passo '{step.id}': ferramenta desconhecida “{step.tool}”.")
            continue
        tool_permissions.update(tool.permissions)
        if not isinstance(step.args, dict):
            errors.append(f"Passo '{step.id}': args precisa ser um objeto JSON.")
            continue
        schema = tool.parameters or {}
        required = schema.get("required") or []
        for key in required:
            if key not in step.args:
                errors.append(f"Passo '{step.id}': faltou o argumento '{key}'.")
        properties = schema.get("properties") or {}
        for key, value in step.args.items():
            spec = properties.get(key) or {}
            problem = _literal_type_error(key, spec.get("type"), value)
            if problem:
                errors.append(f"Passo '{step.id}': {problem}")
        vars_ = find_variables(step.args)
        previous = {s.id for s in skill.steps[:index] if s.id}
        errors.extend(
            _check_step_vars(
                vars_,
                input_names,
                previous,
                all_steps,
                allow_future=False,
                step_id=step.id,
            )
        )
        when = step.when or {}
        if when.get("step") and str(when["step"]) not in previous:
            errors.append(
                f"Passo '{step.id}': when aponta para passo inexistente ou futuro."
            )
        if when.get("input") and str(when["input"]) not in input_names:
            errors.append(f"Passo '{step.id}': when aponta para entrada inexistente.")

    output_vars = find_variables(skill.output)
    if output_vars:
        errors.extend(
            _check_step_vars(
                output_vars,
                input_names,
                set(seen_steps),
                set(seen_steps),
                allow_future=True,
                step_id="output",
            )
        )

    declared = set(skill.permissions)
    unknown = declared - KNOWN_PERMISSIONS
    if unknown:
        errors.append("Permissões desconhecidas: " + ", ".join(sorted(unknown)) + ".")
    missing = tool_permissions - declared
    if missing:
        errors.append(
            "A habilidade usa ferramentas que exigem permissões não declaradas: "
            + ", ".join(sorted(missing))
            + "."
        )
    allowed = set(
        getattr(getattr(settings, "agent", None), "allowed_permissions", []) or []
    )
    blocked = sorted(declared - allowed)
    if blocked and "all" not in allowed:
        warnings.append(
            "Permissão bloqueada nas configurações do agente: "
            + ", ".join(blocked)
            + ". Ative em Habilidades → Permissões do agente."
        )
    return result
