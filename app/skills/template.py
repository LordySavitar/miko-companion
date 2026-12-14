"""Interpolação segura de variáveis das habilidades.

Suporta apenas `{{inputs.nome}}` e `{{steps.id.summary}}`/`.ok`/`.error`/
`.data.chave`. Não há expressões, funções ou acesso arbitrário.
"""

from __future__ import annotations

import json
import re
from typing import Any

PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z_][\w]*(?:\.[\w]+)*)\s*\}\}")
FULL_PLACEHOLDER = re.compile(
    r"^\s*\{\{\s*([a-zA-Z_][\w]*(?:\.[\w]+)*)\s*\}\}\s*$"
)
MAX_VALUE_CHARS = 60_000


class TemplateError(ValueError):
    pass


def find_variables(value: Any) -> list[str]:
    found: list[str] = []

    def walk(item: Any) -> None:
        if isinstance(item, str):
            for match in PLACEHOLDER.finditer(item):
                path = match.group(1)
                if path not in found:
                    found.append(path)
        elif isinstance(item, dict):
            for child in item.values():
                walk(child)
        elif isinstance(item, list):
            for child in item:
                walk(child)

    walk(value)
    return found


def _lookup(context: dict[str, Any], path: str) -> Any:
    current: Any = context
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
            continue
        raise TemplateError(f"Variável não encontrada: {path}")
    return current


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    if len(text) > MAX_VALUE_CHARS:
        return text[:MAX_VALUE_CHARS] + "\n\n[… conteúdo truncado]"
    return text


def resolve(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, str):
        full = FULL_PLACEHOLDER.match(value)
        if full:
            result = _lookup(context, full.group(1))
            if isinstance(result, str) and len(result) > MAX_VALUE_CHARS:
                return result[:MAX_VALUE_CHARS] + "\n\n[… conteúdo truncado]"
            return result

        def replace(match: re.Match[str]) -> str:
            return _stringify(_lookup(context, match.group(1)))

        text = PLACEHOLDER.sub(replace, value)
        if len(text) > MAX_VALUE_CHARS:
            text = text[:MAX_VALUE_CHARS] + "\n\n[… conteúdo truncado]"
        return text
    if isinstance(value, dict):
        return {key: resolve(child, context) for key, child in value.items()}
    if isinstance(value, list):
        return [resolve(child, context) for child in value]
    return value


def has_unresolved(value: Any, context: dict[str, Any]) -> bool:
    if isinstance(value, str):
        for path in find_variables(value):
            try:
                _lookup(context, path)
            except TemplateError:
                return True
        return False
    if isinstance(value, dict):
        return any(has_unresolved(child, context) for child in value.values())
    if isinstance(value, list):
        return any(has_unresolved(child, context) for child in value)
    return False
