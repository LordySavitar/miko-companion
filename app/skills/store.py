"""Armazenamento versionado de habilidades em data/skills/."""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from ..config import DATA_DIR
from .model import Skill

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def _slug(text: str) -> str:
    import unicodedata

    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return (slug or "habilidade")[:48].strip("-") or "habilidade"


def _config_dict(skill: Skill) -> dict[str, Any]:
    data = skill.to_dict()
    for key in ("last_run", "last_status", "last_summary", "runs"):
        data.pop(key, None)
    return data


def _meta_dict(skill: Skill) -> dict[str, Any]:
    return {
        "last_run": skill.last_run,
        "last_status": skill.last_status,
        "last_summary": skill.last_summary,
        "runs": list(skill.runs[-20:]),
    }


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = path.with_suffix(path.suffix + ".tmp")
    staging.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    staging.replace(path)


class SkillStore:
    def __init__(self, root: Path | None = None, max_versions: int = 20) -> None:
        self.root = root or (DATA_DIR / "skills")
        self.max_versions = max(1, int(max_versions or 20))
        self._lock = threading.RLock()

    # ------------------------------------------------------------- caminhos

    def _skill_dir(self, skill_id: str) -> Path:
        if not ID_RE.match(skill_id or ""):
            raise ValueError("Id de habilidade inválido.")
        path = (self.root / skill_id).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise ValueError("Id de habilidade inválido.")
        return path

    def exists(self, skill_id: str) -> bool:
        try:
            return (self._skill_dir(skill_id) / "skill.json").is_file()
        except ValueError:
            return False

    def unique_id(self, base: str) -> str:
        base = _slug(base)
        if not self.exists(base):
            return base
        for index in range(2, 1000):
            suffix = f"-{index}"
            candidate = (base[: 64 - len(suffix)] + suffix).strip("-")
            if not self.exists(candidate):
                return candidate
        raise ValueError("Não consegui gerar um id único.")

    # ------------------------------------------------------------- leitura

    def load(self, skill_id: str) -> Skill | None:
        try:
            folder = self._skill_dir(skill_id)
        except ValueError:
            return None
        config_path = folder / "skill.json"
        if not config_path.is_file():
            return None
        try:
            data = json.loads(config_path.read_text(encoding="utf-8-sig"))
            skill = Skill.from_dict(data)
        except (OSError, json.JSONDecodeError):
            return None
        meta_path = folder / "meta.json"
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
                skill.last_run = (
                    float(meta["last_run"])
                    if meta.get("last_run") is not None
                    else None
                )
                skill.last_status = str(meta.get("last_status") or "")
                skill.last_summary = str(meta.get("last_summary") or "")
                runs = meta.get("runs")
                if isinstance(runs, list):
                    skill.runs = [item for item in runs if isinstance(item, dict)]
            except (OSError, json.JSONDecodeError, ValueError):
                pass
        return skill

    def list(self) -> list[Skill]:
        if not self.root.is_dir():
            return []
        items: list[Skill] = []
        for folder in sorted(self.root.iterdir(), key=lambda p: p.name.lower()):
            if not folder.is_dir() or folder.name == ".trash":
                continue
            if not ID_RE.match(folder.name):
                continue
            skill = self.load(folder.name)
            if skill is not None:
                items.append(skill)
        return items

    def versions(self, skill_id: str) -> list[dict[str, Any]]:
        try:
            folder = self._skill_dir(skill_id) / "versions"
        except ValueError:
            return []
        if not folder.is_dir():
            return []
        versions: list[dict[str, Any]] = []
        for path in folder.glob("*.json"):
            try:
                number = int(path.stem)
                data = json.loads(path.read_text(encoding="utf-8-sig"))
            except (ValueError, OSError, json.JSONDecodeError):
                continue
            versions.append(
                {
                    "version": number,
                    "updated_at": data.get("updated_at"),
                    "name": data.get("name"),
                    "description": data.get("description"),
                    "steps": len(data.get("steps") or []),
                    "inputs": len(data.get("inputs") or []),
                }
            )
        versions.sort(key=lambda item: item["version"], reverse=True)
        return versions

    def get_version(self, skill_id: str, version: int) -> Skill | None:
        try:
            path = self._skill_dir(skill_id) / "versions" / f"{int(version)}.json"
        except (ValueError, TypeError):
            return None
        if not path.is_file():
            return None
        try:
            return Skill.from_dict(
                json.loads(path.read_text(encoding="utf-8-sig"))
            )
        except (OSError, json.JSONDecodeError):
            return None

    # ------------------------------------------------------------- escrita

    def save(self, skill: Skill, *, bump: bool = True) -> Skill:
        with self._lock:
            folder = self._skill_dir(skill.id)
            existing = self.load(skill.id)
            now = time.time()
            if existing is not None:
                if bump:
                    skill.version = existing.version + 1
                    skill.updated_at = now
                else:
                    skill.version = existing.version
                    skill.updated_at = existing.updated_at
                skill.created_at = existing.created_at
                if skill.last_run is None:
                    skill.last_run = existing.last_run
                if not skill.last_status:
                    skill.last_status = existing.last_status
                if not skill.last_summary:
                    skill.last_summary = existing.last_summary
                if not skill.runs:
                    skill.runs = existing.runs
            else:
                skill.version = max(1, int(skill.version or 1))
                skill.created_at = skill.created_at or now
                skill.updated_at = now
                skill.enabled = bool(skill.enabled)
            folder.mkdir(parents=True, exist_ok=True)
            config = _config_dict(skill)
            _atomic_write_json(folder / "skill.json", config)
            _atomic_write_json(folder / "meta.json", _meta_dict(skill))
            versions_dir = folder / "versions"
            versions_dir.mkdir(parents=True, exist_ok=True)
            if existing is not None and not (
                versions_dir / f"{existing.version}.json"
            ).is_file():
                _atomic_write_json(
                    versions_dir / f"{existing.version}.json",
                    _config_dict(existing),
                )
            _atomic_write_json(
                versions_dir / f"{skill.version}.json", config
            )
            self._prune_versions(versions_dir)
            return skill

    def _prune_versions(self, versions_dir: Path) -> None:
        files: list[tuple[int, Path]] = []
        for path in versions_dir.glob("*.json"):
            try:
                files.append((int(path.stem), path))
            except ValueError:
                continue
        files.sort(key=lambda item: item[0])
        while len(files) > self.max_versions:
            _number, victim = files.pop(0)
            victim.unlink(missing_ok=True)

    def set_enabled(self, skill_id: str, enabled: bool) -> Skill | None:
        with self._lock:
            skill = self.load(skill_id)
            if skill is None:
                return None
            skill.enabled = bool(enabled)
            return self.save(skill, bump=False)

    def save_meta(self, skill: Skill) -> None:
        try:
            folder = self._skill_dir(skill.id)
        except ValueError:
            return
        if not (folder / "skill.json").is_file():
            return
        with self._lock:
            _atomic_write_json(folder / "meta.json", _meta_dict(skill))

    def record_run(
        self,
        skill: Skill,
        *,
        ok: bool,
        status: str,
        summary: str,
        version: int | None = None,
    ) -> Skill:
        with self._lock:
            current = self.load(skill.id) or skill
            now = time.time()
            current.last_run = now
            current.last_status = status
            current.last_summary = (summary or "")[:300]
            current.runs.append(
                {
                    "ts": now,
                    "ok": bool(ok),
                    "status": status,
                    "summary": (summary or "")[:300],
                    "version": int(version or current.version),
                }
            )
            current.runs = current.runs[-20:]
            self.save_meta(current)
            return current

    def delete(self, skill_id: str) -> bool:
        with self._lock:
            folder = self._skill_dir(skill_id)
            if not folder.is_dir():
                return False
            trash = self.root / ".trash"
            trash.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            target = trash / f"{skill_id}-{stamp}"
            counter = 1
            while target.exists():
                counter += 1
                target = trash / f"{skill_id}-{stamp}-{counter}"
            shutil.move(str(folder), str(target))
            return True

    def duplicate(self, skill_id: str) -> Skill | None:
        with self._lock:
            source = self.load(skill_id)
            if source is None:
                return None
            new_id = self.unique_id(source.id + "-copia")
            copy = Skill.from_dict(source.to_dict())
            copy.id = new_id
            copy.name = (source.name + " (cópia)")[:80]
            copy.version = 1
            copy.enabled = False
            copy.created_at = time.time()
            copy.updated_at = copy.created_at
            copy.last_run = None
            copy.last_status = ""
            copy.last_summary = ""
            copy.runs = []
            return self.save(copy)

    def restore(self, skill_id: str, version: int) -> Skill | None:
        with self._lock:
            current = self.load(skill_id)
            old = self.get_version(skill_id, version)
            if current is None or old is None:
                return None
            restored = Skill.from_dict(old.to_dict())
            restored.id = current.id
            restored.enabled = current.enabled
            restored.version = current.version
            restored.created_at = current.created_at
            restored.last_run = current.last_run
            restored.last_status = current.last_status
            restored.last_summary = current.last_summary
            restored.runs = current.runs
            return self.save(restored, bump=True)
