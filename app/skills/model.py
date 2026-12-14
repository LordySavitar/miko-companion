"""Modelo de habilidades declarativas (receitas) da Miko.

Uma habilidade é um JSON versionado com gatilho, entradas, passos de
ferramenta e permissões. Não há execução de código arbitrário.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

INPUT_TYPES = ("string", "integer", "number", "boolean", "choice")
TRIGGER_TYPES = ("manual", "phrase")
CONFIRM_MODES = ("on_risk", "always")


@dataclass
class SkillInput:
    name: str
    label: str = ""
    type: str = "string"
    required: bool = False
    default: Any = None
    options: list[str] = field(default_factory=list)
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "label": self.label or self.name,
            "type": self.type,
            "required": bool(self.required),
            "description": self.description,
        }
        if self.default is not None:
            data["default"] = self.default
        if self.options:
            data["options"] = list(self.options)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SkillInput:
        options = data.get("options") or []
        return cls(
            name=str(data.get("name") or "").strip(),
            label=str(data.get("label") or "").strip(),
            type=str(data.get("type") or "string").strip().lower(),
            required=bool(data.get("required", False)),
            default=data.get("default"),
            options=[str(item) for item in options] if isinstance(options, list) else [],
            description=str(data.get("description") or "").strip(),
        )


@dataclass
class SkillStep:
    id: str
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    when: dict[str, Any] | None = None
    continue_on_error: bool = False

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"id": self.id, "tool": self.tool, "args": dict(self.args)}
        if self.when:
            data["when"] = dict(self.when)
        if self.continue_on_error:
            data["continue_on_error"] = True
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SkillStep:
        args = data.get("args") or {}
        when = data.get("when")
        return cls(
            id=str(data.get("id") or "").strip(),
            tool=str(data.get("tool") or "").strip(),
            args=dict(args) if isinstance(args, dict) else {},
            when=dict(when) if isinstance(when, dict) else None,
            continue_on_error=bool(data.get("continue_on_error", False)),
        )


@dataclass
class Skill:
    id: str
    name: str
    description: str = ""
    version: int = 1
    enabled: bool = True
    trigger: dict[str, Any] = field(
        default_factory=lambda: {"type": "manual", "phrases": []}
    )
    inputs: list[SkillInput] = field(default_factory=list)
    steps: list[SkillStep] = field(default_factory=list)
    output: str = ""
    permissions: list[str] = field(default_factory=list)
    confirm: str = "on_risk"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    last_run: float | None = None
    last_status: str = ""
    last_summary: str = ""
    runs: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "enabled": self.enabled,
            "trigger": self.trigger,
            "inputs": [item.to_dict() for item in self.inputs],
            "steps": [step.to_dict() for step in self.steps],
            "output": self.output,
            "permissions": list(self.permissions),
            "confirm": self.confirm,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_run": self.last_run,
            "last_status": self.last_status,
            "last_summary": self.last_summary,
            "runs": list(self.runs[-20:]),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Skill:
        trigger = data.get("trigger")
        if not isinstance(trigger, dict):
            trigger = {"type": "manual", "phrases": []}
        phrases = trigger.get("phrases") or []
        trigger = {
            "type": str(trigger.get("type") or "manual").strip().lower(),
            "phrases": [str(item) for item in phrases] if isinstance(phrases, list) else [],
        }
        inputs = data.get("inputs") or []
        steps = data.get("steps") or []
        permissions = data.get("permissions") or []
        return cls(
            id=str(data.get("id") or "").strip().lower(),
            name=str(data.get("name") or "").strip(),
            description=str(data.get("description") or "").strip(),
            version=int(data.get("version") or 1),
            enabled=bool(data.get("enabled", True)),
            trigger=trigger,
            inputs=[
                SkillInput.from_dict(item)
                for item in inputs
                if isinstance(item, dict)
            ],
            steps=[
                SkillStep.from_dict(item) for item in steps if isinstance(item, dict)
            ],
            output=str(data.get("output") or ""),
            permissions=[str(item) for item in permissions]
            if isinstance(permissions, list)
            else [],
            confirm=str(data.get("confirm") or "on_risk").strip().lower(),
            created_at=float(data.get("created_at") or time.time()),
            updated_at=float(data.get("updated_at") or time.time()),
            last_run=(
                float(data["last_run"]) if data.get("last_run") is not None else None
            ),
            last_status=str(data.get("last_status") or ""),
            last_summary=str(data.get("last_summary") or ""),
            runs=list(data.get("runs") or []) if isinstance(data.get("runs"), list) else [],
        )


@dataclass
class SkillStepOutcome:
    id: str
    tool: str
    args: dict[str, Any]
    ok: bool
    summary: str
    data: Any = None
    error: str | None = None
    skipped: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tool": self.tool,
            "args": self.args,
            "ok": self.ok,
            "summary": self.summary,
            "error": self.error,
            "skipped": self.skipped,
        }


@dataclass
class SkillPreview:
    tool: str
    step_id: str
    title: str
    summary: str
    diff: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = dict(self.details)
        if self.diff:
            data["diff"] = self.diff
        return {
            "tool": self.tool,
            "step_id": self.step_id,
            "title": self.title,
            "summary": self.summary,
            "diff": self.diff,
            "details": data,
        }


@dataclass
class SkillPlan:
    skill_id: str
    version: int
    inputs: dict[str, Any] = field(default_factory=dict)
    steps: list[dict[str, Any]] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    needs_confirmation: bool = False
    previews: list[SkillPreview] = field(default_factory=list)
    executable: bool = False
    dry_run: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "version": self.version,
            "inputs": self.inputs,
            "steps": self.steps,
            "permissions": self.permissions,
            "errors": self.errors,
            "warnings": self.warnings,
            "needs_confirmation": self.needs_confirmation,
            "previews": [item.to_dict() for item in self.previews],
            "executable": self.executable,
            "dry_run": self.dry_run,
        }


@dataclass
class SkillExecution:
    skill_id: str
    version: int
    status: str = "error"  # completed | pending | error
    inputs: dict[str, Any] = field(default_factory=dict)
    steps: list[SkillStepOutcome] = field(default_factory=list)
    context: str = ""
    output: str = ""
    error: str = ""
    completed: list[SkillStepOutcome] = field(default_factory=list)
    pending_steps: list[SkillStep] = field(default_factory=list)
    previews: list[SkillPreview] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "version": self.version,
            "status": self.status,
            "inputs": self.inputs,
            "steps": [item.to_dict() for item in self.steps],
            "context": self.context,
            "output": self.output,
            "error": self.error,
            "completed": [item.to_dict() for item in self.completed],
            "pending_steps": [item.to_dict() for item in self.pending_steps],
            "previews": [item.to_dict() for item in self.previews],
            "permissions": self.permissions,
        }
