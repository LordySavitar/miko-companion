"""Validação e limpeza do protocolo local do Modo Gaming."""

from __future__ import annotations

import json
import math
import re
from typing import Any


class GamingError(RuntimeError):
    """Erro amigável do Modo Gaming / bridge local."""


GAME_MODES = ("narrator", "coach", "copilot", "virtual_player")
MODE_INFO: list[dict[str, str]] = [
    {
        "id": "narrator",
        "label": "Narrar",
        "note": "Só observa e comenta no painel/voz; não envia comandos ao jogo.",
    },
    {
        "id": "coach",
        "label": "Coach",
        "note": "Dá dicas e pode falar no jogo; ações de controle ficam bloqueadas.",
    },
    {
        "id": "copilot",
        "label": "Copiloto",
        "note": "Pode agir, mas cada ação de controle pede sua confirmação.",
    },
    {
        "id": "virtual_player",
        "label": "Jogador virtual",
        "note": "Ações de baixo risco são executadas direto; médias/altas pedem confirmação.",
    },
]
RISK_LEVELS = ("none", "low", "medium", "high")
RISK_LABELS = {
    "none": "sem risco",
    "low": "baixo risco",
    "medium": "risco médio",
    "high": "alto risco",
}
ACTION_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
MAX_ACTIONS = 32
MAX_STATE_CHARS = 80000
MAX_PARAMS_CHARS = 8000
MAX_EVENTS = 20


def clean_text(value: Any, limit: int = 200, *, single_line: bool = True) -> str:
    text = str(value or "")
    if single_line:
        text = " ".join(text.split())
    else:
        text = text.strip()
    return text[: max(1, int(limit))]


def clean_mode(value: Any, default: str = "coach") -> str:
    chosen = str(value or "").strip().lower()
    return chosen if chosen in GAME_MODES else default


def mode_info(mode: str) -> dict[str, str]:
    chosen = clean_mode(mode)
    for item in MODE_INFO:
        if item["id"] == chosen:
            return dict(item)
    return dict(MODE_INFO[1])


def sanitize_json(
    value: Any,
    *,
    depth: int = 0,
    max_depth: int = 6,
    max_items: int = 60,
    max_string: int = 1000,
) -> Any:
    """Cópia JSON-safe, limitada e sem objetos arbitrários vindos de mods."""
    if depth > max_depth:
        return None
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return max(-10**9, min(10**9, value))
    if isinstance(value, float):
        return round(value, 4) if math.isfinite(value) else None
    if isinstance(value, str):
        return value[:max_string]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= max_items:
                break
            cleaned[clean_text(key, 80)] = sanitize_json(
                item,
                depth=depth + 1,
                max_depth=max_depth,
                max_items=max_items,
                max_string=max_string,
            )
        return cleaned
    if isinstance(value, (list, tuple, set)):
        items = list(value)
        return [
            sanitize_json(
                item,
                depth=depth + 1,
                max_depth=max_depth,
                max_items=max_items,
                max_string=max_string,
            )
            for item in items[:max_items]
        ]
    return clean_text(value, max_string)


def clean_params(raw: Any) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise TypeError("Os parâmetros da ação precisam ser um objeto JSON.")
    cleaned = sanitize_json(raw, max_string=500)
    if not isinstance(cleaned, dict):
        raise TypeError("Os parâmetros da ação precisam ser um objeto JSON.")
    if len(json.dumps(cleaned, ensure_ascii=False)) > MAX_PARAMS_CHARS:
        raise ValueError("Os parâmetros da ação são grandes demais.")
    return cleaned


def clean_action_defs(raw: Any) -> dict[str, dict[str, str]]:
    """Valida as ações que um adaptador declara (allowlist do jogo)."""
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise TypeError("actions precisa ser uma lista de ações.")
    if len(raw) > MAX_ACTIONS:
        raise ValueError(f"O jogo declarou mais de {MAX_ACTIONS} ações.")
    actions: dict[str, dict[str, str]] = {}
    for item in raw:
        if isinstance(item, str):
            item = {"id": item}
        if not isinstance(item, dict):
            raise TypeError("Cada ação precisa ser um objeto com id e risk.")
        action_id = str(item.get("id") or "").strip().lower()
        if not ACTION_ID_RE.match(action_id):
            raise ValueError(
                f"ID de ação inválido: {action_id!r} (use minúsculas, números e _)."
            )
        risk = str(item.get("risk") or "low").strip().lower()
        if risk not in RISK_LEVELS:
            raise ValueError(f"Risco inválido para a ação {action_id}: {risk!r}.")
        description = clean_text(item.get("description") or "", 200)
        actions[action_id] = {
            "id": action_id,
            "risk": risk,
            "description": description,
        }
    return actions
