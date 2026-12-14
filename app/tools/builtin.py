"""Ferramentas locais disponíveis para o planejador da Miko."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .. import files as files_service
from .base import Tool, ToolContext, ToolResult

MAX_READ_CHARS = 8000
MAX_RESULT_LINES = 30


def _human_size(size: int) -> str:
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


async def files_list(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    path = str(args.get("path") or ".")
    if not ctx.settings.files.enabled:
        return ToolResult(False, "As ferramentas de arquivo estão desativadas.")
    result = files_service.list_dir(ctx.settings, path)
    entries = result.get("entries") or []
    lines = [f"Pasta: {result.get('path', path)}"]
    for entry in entries[:MAX_RESULT_LINES]:
        if entry.get("is_dir"):
            lines.append(f"- 📁 {entry['name']}/")
        else:
            size = _human_size(int(entry.get("size") or 0))
            lines.append(f"- 📄 {entry['name']} ({entry.get('kind', '?')}, {size})")
    if len(entries) > MAX_RESULT_LINES:
        lines.append(f"… e mais {len(entries) - MAX_RESULT_LINES} item(ns).")
    if len(lines) == 1:
        lines.append("(pasta vazia)")
    return ToolResult(True, "\n".join(lines), data=result)


async def files_read(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    path = str(args.get("path") or "").strip()
    if not path:
        return ToolResult(False, "Diga qual arquivo devo ler.", error="missing_path")
    if not ctx.settings.files.enabled:
        return ToolResult(False, "As ferramentas de arquivo estão desativadas.")
    result = files_service.read_file(ctx.settings, path)
    if not result.ok:
        return ToolResult(False, result.summary, error="read_failed")
    text = (result.text or "")[:MAX_READ_CHARS]
    note = result.summary
    if len(result.text or "") > MAX_READ_CHARS or result.truncated:
        note += " (mostrei só o começo)"
    return ToolResult(
        True,
        note + ("\n\n" + text if text else ""),
        data={
            "path": result.path,
            "kind": result.kind,
            "text": text,
            "truncated": result.truncated or len(result.text or "") > MAX_READ_CHARS,
        },
    )


async def files_search(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    query = str(args.get("query") or "").strip()
    path = str(args.get("path") or ".")
    if not query:
        return ToolResult(False, "Diga o que devo procurar.", error="missing_query")
    if not ctx.settings.files.enabled:
        return ToolResult(False, "As ferramentas de arquivo estão desativadas.")
    result = files_service.search_files(ctx.settings, query, path, limit=20)
    matches = result.get("matches") or []
    if not matches:
        return ToolResult(True, f"Não encontrei “{query}” em {path}.")
    lines = [f"Encontrei {len(matches)} ocorrência(s) para “{query}”:"]
    for match in matches[:20]:
        lines.append(f"- {match['path']}:{match['line']} — {match['text']}")
    return ToolResult(True, "\n".join(lines), data={"query": query, "matches": matches})


async def memory_remember(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    content = str(args.get("content") or "").strip()
    kind = str(args.get("kind") or "note").strip().lower()
    if len(content) < 4:
        return ToolResult(False, "Não há nada útil para guardar.", error="empty")
    if kind not in ("note", "preference", "fact", "style", "dislike", "name"):
        kind = "note"
    item = ctx.learning.add(
        content,
        kind=kind,
        source="agent",
        max_items=ctx.settings.learning.max_items,
    )
    if item is None:
        return ToolResult(True, "Isso eu já tinha guardado.", data={"content": content})
    return ToolResult(
        True,
        f"Anotei: {item['content']}",
        data=item,
    )


async def memory_recall(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    query = str(args.get("query") or "").strip()
    if not query:
        return ToolResult(False, "Diga o que devo lembrar.", error="missing_query")
    limit = 6
    learnings = ctx.learning.recall(query, limit=limit) if ctx.learning else []
    facts = ctx.memory.recall_facts(query, limit=limit) if ctx.memory else []
    values = list(dict.fromkeys(list(learnings) + list(facts)))
    if not values:
        return ToolResult(True, f"Não encontrei nada guardado sobre “{query}”.", data=[])
    return ToolResult(
        True,
        "Lembro de:\n" + "\n".join(f"- {value}" for value in values),
        data=values,
    )


async def time_now(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    now = datetime.now()
    weekdays = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
    text = (
        f"Hoje é {weekdays[now.weekday()]}, {now.strftime('%d/%m/%Y')}, "
        f"e agora são {now.strftime('%H:%M')}."
    )
    return ToolResult(
        True,
        text,
        data={"iso": now.isoformat(timespec="seconds"), "weekday": now.weekday()},
    )


def builtin_tools() -> list[Tool]:
    return [
        Tool(
            name="files_list",
            description="Lista os arquivos e pastas dentro da pasta de trabalho.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Pasta relativa à raiz (padrão: .).",
                    }
                },
                "required": [],
            },
            permissions=("read",),
            handler=files_list,
        ),
        Tool(
            name="files_read",
            description="Lê o conteúdo de um arquivo de texto, CSV, PDF, DOCX ou planilha.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Caminho do arquivo dentro da pasta de trabalho.",
                    }
                },
                "required": ["path"],
            },
            permissions=("read",),
            handler=files_read,
        ),
        Tool(
            name="files_search",
            description="Procura um texto dentro dos arquivos da pasta de trabalho.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Texto a procurar."},
                    "path": {
                        "type": "string",
                        "description": "Pasta onde procurar (padrão: .).",
                    },
                },
                "required": ["query"],
            },
            permissions=("read",),
            handler=files_search,
        ),
        Tool(
            name="memory_remember",
            description="Guarda um fato, preferência ou lembrete durável sobre o usuário.",
            parameters={
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "O que guardar."},
                    "kind": {
                        "type": "string",
                        "description": "note, preference, fact, style, dislike ou name.",
                    },
                },
                "required": ["content"],
            },
            permissions=("memory",),
            handler=memory_remember,
        ),
        Tool(
            name="memory_recall",
            description="Busca fatos e aprendizados já guardados sobre o usuário.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Assunto a lembrar."}
                },
                "required": ["query"],
            },
            permissions=("memory",),
            handler=memory_recall,
        ),
        Tool(
            name="time_now",
            description="Diz a data e a hora atuais do computador.",
            parameters={"type": "object", "properties": {}, "required": []},
            permissions=("time",),
            handler=time_now,
        ),
    ]
