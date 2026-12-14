"""Backups de arquivos sobrescritos pelo agente (fora do workspace)."""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from .config import DATA_DIR

ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")


class BackupStore:
    def __init__(self, root: Path | None = None, max_items: int = 100) -> None:
        self.root = root or (DATA_DIR / "backups")
        self.max_items = max(1, int(max_items or 100))

    def save(self, path: Path, *, label: str = "") -> dict[str, Any]:
        self.root.mkdir(parents=True, exist_ok=True)
        backup_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
        folder = self.root / backup_id
        folder.mkdir(parents=True, exist_ok=False)
        shutil.copy2(path, folder / "content")
        meta = {
            "id": backup_id,
            "original": str(path),
            "label": label or path.name,
            "created_at": time.time(),
            "size": path.stat().st_size,
        }
        (folder / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self._prune()
        return meta

    def restore(self, backup_id: str, *, allowed_root: Path) -> dict[str, Any]:
        if not ID_RE.match(backup_id or ""):
            raise ValueError("Backup inválido.")
        folder = self.root / backup_id
        meta_path = folder / "meta.json"
        content = folder / "content"
        if not meta_path.is_file() or not content.is_file():
            raise FileNotFoundError("Backup não encontrado.")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        original = Path(str(meta.get("original") or "")).resolve()
        root = allowed_root.resolve()
        if original == root or not original.is_relative_to(root):
            raise PermissionError("O backup não pertence ao workspace.")
        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(content, original)
        return {
            "ok": True,
            "path": meta.get("label") or original.name,
            "absolute": str(original),
        }

    def list(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.root.is_dir():
            return []
        items: list[dict[str, Any]] = []
        for folder in self.root.iterdir():
            if not folder.is_dir() or not ID_RE.match(folder.name):
                continue
            try:
                meta = json.loads(
                    (folder / "meta.json").read_text(encoding="utf-8")
                )
            except (OSError, json.JSONDecodeError):
                continue
            item = {
                "id": str(meta.get("id") or folder.name),
                "label": str(meta.get("label") or ""),
                "created_at": float(meta.get("created_at") or 0),
                "size": int(meta.get("size") or 0),
            }
            items.append(item)
        items.sort(key=lambda item: item["created_at"], reverse=True)
        return items[: max(1, int(limit or 20))]

    def _prune(self) -> None:
        if not self.root.is_dir():
            return
        folders = [
            folder
            for folder in self.root.iterdir()
            if folder.is_dir() and ID_RE.match(folder.name)
        ]
        folders.sort(key=lambda folder: folder.name)
        while len(folders) > self.max_items:
            victim = folders.pop(0)
            shutil.rmtree(victim, ignore_errors=True)
