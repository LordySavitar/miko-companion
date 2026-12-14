"""Serviço de habilidades: CRUD, validação, gatilhos e versionamento."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any

from ..config import Settings
from ..tools import ToolRegistry
from .model import Skill
from .store import SkillStore
from .validate import ValidationResult, slugify, validate_skill


def fold_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
    return " ".join(
        "".join(ch for ch in decomposed if not unicodedata.combining(ch)).split()
    )


class SkillService:
    def __init__(
        self,
        store: SkillStore,
        settings: Settings,
        registry: ToolRegistry,
    ) -> None:
        self.store = store
        self.settings = settings
        self.registry = registry

    # ------------------------------------------------------------- leitura

    def list(self) -> list[dict[str, Any]]:
        return [skill.to_dict() for skill in self.store.list()]

    def get(self, skill_id: str) -> Skill | None:
        return self.store.load(skill_id)

    def versions(self, skill_id: str) -> list[dict[str, Any]]:
        return self.store.versions(skill_id)

    def trigger(self, text: str) -> Skill | None:
        folded = fold_text(text)
        if not folded:
            return None
        matches: list[tuple[int, Skill]] = []
        for skill in self.store.list():
            if not skill.enabled or skill.trigger.get("type") != "phrase":
                continue
            for phrase in skill.trigger.get("phrases") or []:
                needle = fold_text(str(phrase))
                if needle and needle in folded:
                    matches.append((len(needle), skill))
                    break
        if not matches:
            return None
        matches.sort(key=lambda item: item[0], reverse=True)
        return matches[0][1]

    def resolve_reference(self, text: str) -> Skill | None:
        """Encontra uma habilidade habilitada citada por id, nome ou frase."""
        folded = fold_text(text)
        if not folded:
            return None
        best: Skill | None = None
        best_len = 0
        for skill in self.store.list():
            if not skill.enabled:
                continue
            needles = [skill.id, skill.name, *(skill.trigger.get("phrases") or [])]
            for needle in needles:
                folded_needle = fold_text(str(needle))
                if len(folded_needle) < 3 or folded_needle not in folded:
                    continue
                if len(folded_needle) > best_len:
                    best = skill
                    best_len = len(folded_needle)
        return best

    # ------------------------------------------------------------- normalização

    def _normalize(self, data: dict[str, Any], *, skill_id: str | None = None) -> Skill:
        payload = dict(data or {})
        if skill_id is not None:
            payload["id"] = skill_id
        skill = Skill.from_dict(payload)
        if not skill.id:
            base = (
                skill.name
                or (skill.trigger.get("phrases") or [""])[0]
                or "habilidade"
            )
            skill.id = self.store.unique_id(slugify(base))
        phrases: list[str] = []
        for item in skill.trigger.get("phrases") or []:
            phrase = " ".join(str(item).split()).strip()
            if phrase and phrase not in phrases:
                phrases.append(phrase)
        skill.trigger = {
            "type": skill.trigger.get("type") or "manual",
            "phrases": phrases,
        }
        if not skill.permissions:
            derived: set[str] = set()
            for step in skill.steps:
                tool = self.registry.get(step.tool)
                if tool is not None:
                    derived.update(tool.permissions)
            skill.permissions = sorted(derived)
        if not skill.confirm:
            skill.confirm = "on_risk"
        return skill

    def validate_data(
        self, data: dict[str, Any], *, skill_id: str | None = None
    ) -> tuple[Skill, ValidationResult]:
        skill = self._normalize(data, skill_id=skill_id)
        result = validate_skill(skill, self.registry, self.settings)
        return skill, result

    # ------------------------------------------------------------- escrita

    def create(self, data: dict[str, Any]) -> tuple[Skill | None, ValidationResult]:
        skill = self._normalize(data)
        if self.store.exists(skill.id):
            skill.id = self.store.unique_id(skill.id)
        result = validate_skill(skill, self.registry, self.settings)
        if not result.ok:
            return None, result
        skill.version = 1
        saved = self.store.save(skill)
        return saved, result

    def update(
        self, skill_id: str, data: dict[str, Any]
    ) -> tuple[Skill | None, ValidationResult]:
        existing = self.store.load(skill_id)
        if existing is None:
            return None, ValidationResult(errors=["Habilidade não encontrada."])
        payload = dict(data or {})
        if "enabled" not in payload:
            payload["enabled"] = existing.enabled
        skill = self._normalize(payload, skill_id=skill_id)
        result = validate_skill(skill, self.registry, self.settings)
        if not result.ok:
            return None, result
        skill.version = existing.version
        saved = self.store.save(skill, bump=True)
        return saved, result

    def delete(self, skill_id: str) -> bool:
        return self.store.delete(skill_id)

    def set_enabled(self, skill_id: str, enabled: bool) -> Skill | None:
        return self.store.set_enabled(skill_id, enabled)

    def duplicate(self, skill_id: str) -> Skill | None:
        return self.store.duplicate(skill_id)

    def restore(self, skill_id: str, version: int) -> Skill | None:
        return self.store.restore(skill_id, version)

    # ------------------------------------------------------------- migração

    def migrate_phrase_routines(
        self, routines_service: Any, *, agent: Any = None, ctx: Any = None
    ) -> list[str]:
        """Converte rotinas de frase antigas em habilidades, com backup."""
        from .model import SkillStep

        migrated: list[str] = []
        routines = routines_service.all()
        candidates = [
            item
            for item in routines
            if item.kind == "phrase" and item.trigger and item.steps
        ]
        if not candidates:
            return migrated
        routines_path: Path | None = getattr(
            getattr(routines_service, "store", None), "path", None
        )
        if routines_path is not None and routines_path.exists():
            backup = routines_path.with_suffix(
                routines_path.suffix + ".pre-skills.bak"
            )
            try:
                if not backup.exists():
                    backup.write_bytes(routines_path.read_bytes())
            except OSError:
                pass
        for routine in candidates:
            steps: list[SkillStep] = []
            for index, raw in enumerate(routine.steps, 1):
                if not isinstance(raw, dict) or not raw.get("tool"):
                    continue
                steps.append(
                    SkillStep(
                        id=f"passo{index}",
                        tool=str(raw.get("tool")),
                        args=dict(raw.get("args") or {}),
                    )
                )
            if not steps:
                continue
            skill = Skill(
                id=self.store.unique_id(slugify(routine.trigger)),
                name=routine.name[:80] or routine.trigger,
                description=routine.message or "",
                version=1,
                enabled=routine.enabled,
                trigger={"type": "phrase", "phrases": [routine.trigger]},
                inputs=[],
                steps=steps,
                output="",
                permissions=[],
                confirm="on_risk",
            )
            skill = self._normalize(skill.to_dict(), skill_id=skill.id)
            result = validate_skill(skill, self.registry, self.settings)
            if result.ok:
                self.store.save(skill)
                migrated.append(skill.id)
                routines_service.delete(routine.id)
        return migrated

    # ------------------------------------------------------------- execução

    def record_run(
        self,
        skill: Skill,
        *,
        ok: bool,
        status: str,
        summary: str,
        version: int | None = None,
    ) -> Skill:
        return self.store.record_run(
            skill, ok=ok, status=status, summary=summary, version=version
        )
