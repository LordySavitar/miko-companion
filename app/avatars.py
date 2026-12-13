"""Descoberta e catálogo de modelos Live2D instalados em ``ui/models``.

Os arquivos dos modelos ficam fora do git (licenças próprias). Este módulo só
lê metadados: nome, expressões, grupos (boca) e um ``avatar.json`` opcional na
pasta do modelo, que sobrescreve o catálogo com nome, licença e preset de rosto.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from .config import CONFIG_DIR, UI_DIR

log = logging.getLogger("miko.avatars")

MODELS_DIR = UI_DIR / "models"
CATALOG_FILE = CONFIG_DIR / "avatars.json"
MODEL_SUFFIX = ".model3.json"
DEFAULT_FOCUS = {"zoom": 1.6, "offset_x": 0.0, "offset_y": 0.12}


def _number(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("metadados inválidos em %s: %s", path, exc)
        return {}
    return data if isinstance(data, dict) else {}


def _catalog(path: Path | None = None) -> dict[str, dict[str, Any]]:
    data = _load_json(path or CATALOG_FILE)
    models = data.get("models")
    if isinstance(models, dict):
        return {str(key): value for key, value in models.items() if isinstance(value, dict)}
    # compatibilidade: catálogo sem a chave "models"
    return {str(key): value for key, value in data.items() if isinstance(value, dict)}


def _model_url(path: Path, ui_dir: Path) -> str:
    try:
        return "/" + path.relative_to(ui_dir).as_posix()
    except ValueError:
        return ""


def _model_info(path: Path, ui_dir: Path) -> dict[str, Any]:
    data = _load_json(path)
    refs = data.get("FileReferences")
    refs = refs if isinstance(refs, dict) else {}
    groups = [item for item in (data.get("Groups") or []) if isinstance(item, dict)]
    expressions = [
        str(item.get("Name"))
        for item in (refs.get("Expressions") or [])
        if isinstance(item, dict) and item.get("Name")
    ]
    motions = list((refs.get("Motions") or {}).keys()) if isinstance(refs.get("Motions"), dict) else []
    lip = next(
        (
            [str(item) for item in (group.get("Ids") or [])]
            for group in groups
            if str(group.get("Name", "")).lower() == "lipsync"
        ),
        [],
    )
    sidecar = _load_json(path.parent / "avatar.json")
    return {
        "folder": path.parent.name,
        "model": _model_url(path, ui_dir),
        "expressions": expressions,
        "groups": [str(group.get("Name", "")) for group in groups if group.get("Name")],
        "motions": [str(name) for name in motions],
        "lip_params": lip,
        "sidecar": sidecar,
    }


def scan(models_dir: Path | None = None, ui_dir: Path | None = None) -> list[dict[str, Any]]:
    """Lista os modelos Cubism 3/4 encontrados abaixo de ``ui/models``."""
    root = Path(models_dir or MODELS_DIR)
    ui_root = Path(ui_dir or UI_DIR)
    if not root.exists():
        return []
    found: list[dict[str, Any]] = []
    for path in sorted(root.rglob(f"*{MODEL_SUFFIX}")):
        if not path.is_file():
            continue
        info = _model_info(path, ui_root)
        if not info["model"]:
            continue
        found.append(info)
    return found


def _entry_from_catalog(key: str, meta: dict[str, Any]) -> dict[str, Any]:
    focus = meta.get("focus")
    focus = focus if isinstance(focus, dict) else {}
    expressions = meta.get("expressions")
    download = meta.get("download")
    return {
        "id": key,
        "name": str(meta.get("name") or key.replace("_", " ").title()),
        "folder": str(meta.get("folder") or key),
        "license": str(meta.get("license") or ""),
        "source": str(meta.get("source") or ""),
        "note": str(meta.get("note") or ""),
        "download": download if isinstance(download, dict) else {},
        "focus": {
            "zoom": _number(focus.get("zoom"), DEFAULT_FOCUS["zoom"]),
            "offset_x": _number(focus.get("offset_x"), DEFAULT_FOCUS["offset_x"]),
            "offset_y": _number(focus.get("offset_y"), DEFAULT_FOCUS["offset_y"]),
        },
        "expressions": {
            str(mood): str(name)
            for mood, name in (expressions or {}).items()
            if isinstance(name, str)
        },
        "recommended": True,
        "installed": False,
        "model": "",
        "motions": [],
        "lip_params": [],
    }


def _apply_sidecar(entry: dict[str, Any], sidecar: dict[str, Any]) -> None:
    if not sidecar:
        return
    if sidecar.get("name"):
        entry["name"] = str(sidecar["name"])
    if sidecar.get("license"):
        entry["license"] = str(sidecar["license"])
    if sidecar.get("source"):
        entry["source"] = str(sidecar["source"])
    focus = sidecar.get("focus")
    if isinstance(focus, dict):
        entry["focus"] = {**entry["focus"], **focus}
    expressions = sidecar.get("expressions")
    if isinstance(expressions, dict):
        entry["expressions"] = {
            str(mood): str(name) for mood, name in expressions.items() if isinstance(name, str)
        }


def describe(
    settings: Any,
    *,
    models_dir: Path | None = None,
    catalog_path: Path | None = None,
    ui_dir: Path | None = None,
) -> dict[str, Any]:
    """Modelos instalados + recomendados, já com o avatar ativo."""
    root = Path(models_dir or MODELS_DIR)
    installed = scan(root, ui_dir)
    by_folder = {item["folder"].lower(): item for item in installed}
    catalog = _catalog(catalog_path)
    models: list[dict[str, Any]] = []
    used: set[str] = set()

    for key, meta in catalog.items():
        entry = _entry_from_catalog(key, meta)
        match = by_folder.get(entry["folder"].lower())
        if match:
            entry.update(
                {
                    "installed": True,
                    "model": match["model"],
                    "motions": match["motions"],
                    "lip_params": match["lip_params"],
                }
            )
            entry["expressions"] = {**entry["expressions"], **_sidecar_expressions(match)}
            _apply_sidecar(entry, match["sidecar"])
            used.add(match["folder"].lower())
        models.append(entry)

    for match in installed:
        if match["folder"].lower() in used:
            continue
        entry = {
            "id": match["folder"].lower(),
            "name": match["folder"],
            "folder": match["folder"],
            "license": "",
            "source": "",
            "note": "",
            "download": {},
            "focus": dict(DEFAULT_FOCUS),
            "expressions": _sidecar_expressions(match),
            "recommended": False,
            "installed": True,
            "model": match["model"],
            "motions": match["motions"],
            "lip_params": match["lip_params"],
        }
        _apply_sidecar(entry, match["sidecar"])
        models.append(entry)

    return {
        "models": models,
        "models_dir": str(root),
        "active": active(settings),
    }


def _sidecar_expressions(match: dict[str, Any]) -> dict[str, str]:
    expressions = (match.get("sidecar") or {}).get("expressions")
    if not isinstance(expressions, dict):
        return {}
    return {str(mood): str(name) for mood, name in expressions.items() if isinstance(name, str)}


def active(settings: Any) -> dict[str, Any]:
    avatar = settings.avatar
    return {
        "mode": avatar.mode,
        "model": avatar.model,
        "zoom": avatar.zoom,
        "offset_x": avatar.offset_x,
        "offset_y": avatar.offset_y,
        "focus": avatar.focus,
        "mouth_gain": avatar.mouth_gain,
        "expressions": dict(avatar.expressions),
    }


def resolve_model(
    settings: Any,
    model: str,
    *,
    models_dir: Path | None = None,
) -> Path | None:
    """Valida que ``/models/...`` aponta para um .model3.json dentro da pasta."""
    del settings  # reservado para futuras raízes configuráveis
    if not model.startswith("/models/"):
        return None
    root = Path(models_dir or MODELS_DIR).resolve()
    target = (root / model[len("/models/") :]).resolve()
    if root != target and root not in target.parents:
        return None
    if not target.is_file() or not target.name.endswith(MODEL_SUFFIX):
        return None
    return target
