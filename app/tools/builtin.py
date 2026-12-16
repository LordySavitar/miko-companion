"""Ferramentas locais disponíveis para o planejador da Miko."""

from __future__ import annotations

import difflib
from datetime import datetime
from typing import Any

from .. import files as files_service
from ..backups import BackupStore
from .base import Tool, ToolContext, ToolPreview, ToolResult

MAX_READ_CHARS = 8000
MAX_RESULT_LINES = 30
MAX_DIFF_CHARS = 4000
WRITE_MODES = ("create", "overwrite", "append")
HOME_ACTIONS = (
    "on",
    "off",
    "toggle",
    "brightness",
    "lock",
    "unlock",
    "open",
    "close",
    "play_pause",
    "next",
    "previous",
    "stop",
    "home",
    "back",
    "up",
    "down",
    "left",
    "right",
    "select",
    "volume_up",
    "volume_down",
    "mute",
    "power",
    "launch_app",
)


def _human_size(size: int) -> str:
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def _label(root: Any, target: Any) -> str:
    try:
        return target.relative_to(root).as_posix()
    except ValueError:
        return str(target)


def _write_target(settings: Any, raw: str) -> tuple[Any, Any, str]:
    text = str(raw or "").strip()
    if not text:
        raise files_service.FileError("Diga qual arquivo devo salvar.")
    root = files_service.workspace_root(settings)
    target = files_service.resolve(settings, text)
    if not target.suffix:
        target = target.with_suffix(".txt")
    if target == root or not target.is_relative_to(root):
        raise files_service.FileError("A escrita do agente fica restrita ao workspace.")
    if files_service.TRASH_NAME in target.relative_to(root).parts:
        raise files_service.FileError("Não posso alterar a lixeira.")
    kind = files_service.kind_of(target)
    if kind not in ("text", "csv"):
        raise files_service.FileError("Só escrevo arquivos de texto e CSV no workspace.")
    return root, target, kind


def _existing_target(settings: Any, raw: str) -> tuple[Any, Any]:
    text = str(raw or "").strip()
    if not text:
        raise files_service.FileError("Diga qual arquivo devo usar.")
    root = files_service.workspace_root(settings)
    target = files_service.resolve(settings, text, must_exist=True)
    if target == root or not target.is_relative_to(root):
        raise files_service.FileError("Só posso mexer em arquivos dentro do workspace.")
    if files_service.TRASH_NAME in target.relative_to(root).parts:
        raise files_service.FileError("Esse item já está na lixeira.")
    return root, target


def _diff(old: str, new: str, label: str) -> str:
    lines = list(
        difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile=label,
            tofile=label,
            lineterm="",
        )
    )
    text = "\n".join(lines)
    if len(text) > MAX_DIFF_CHARS:
        text = text[:MAX_DIFF_CHARS].rstrip() + "\n… (diff truncado)"
    return text


def _old_text(settings: Any, target: Any) -> str:
    if not target.exists() or not target.is_file():
        return ""
    try:
        data = files_service.read_raw(settings, target)
        return str(data.get("text") or "")
    except Exception:  # noqa: BLE001 - prévia é melhor esforço
        return ""


def preview_files_write(args: dict[str, Any], ctx: ToolContext) -> ToolPreview:
    raw = str(args.get("path") or "")
    content = str(args.get("content") or "")
    mode = str(args.get("mode") or "create").strip().lower()
    if mode not in WRITE_MODES:
        mode = "create"
    try:
        root, target, _kind = _write_target(ctx.settings, raw)
    except files_service.FileError as exc:
        return ToolPreview(title="Salvar arquivo", summary=str(exc))
    label = _label(root, target)
    exists = target.exists()
    old = _old_text(ctx.settings, target) if exists else ""
    new = (old + content) if (mode == "append" and exists) else content
    old_size = len(old.encode("utf-8")) if exists else 0
    new_size = len(new.encode("utf-8"))
    backup = exists and mode in ("overwrite", "append")
    if mode == "create" and exists:
        summary = f"{label} já existe (use overwrite para substituir)."
    elif mode == "create":
        summary = f"Criar {label} ({new_size} bytes)"
    elif mode == "overwrite":
        summary = f"Sobrescrever {label} ({old_size} → {new_size} bytes"
        summary += ", com backup)" if backup else ")"
    else:
        summary = f"Acrescentar em {label} ({old_size} → {new_size} bytes"
        summary += ", com backup)" if backup else ")"
    return ToolPreview(
        title="Salvar arquivo" if mode != "append" else "Acrescentar arquivo",
        summary=summary,
        details={
            "path": label,
            "mode": mode,
            "exists": exists,
            "old_size": old_size,
            "new_size": new_size,
            "backup": backup,
        },
        diff=_diff(old, new, label),
    )


def preview_files_delete(args: dict[str, Any], ctx: ToolContext) -> ToolPreview:
    raw = str(args.get("path") or "")
    try:
        root, target = _existing_target(ctx.settings, raw)
    except files_service.FileError as exc:
        return ToolPreview(title="Mover para lixeira", summary=str(exc))
    label = _label(root, target)
    kind = "pasta" if target.is_dir() else files_service.kind_of(target)
    size = 0 if target.is_dir() else int(target.stat().st_size)
    return ToolPreview(
        title="Mover para lixeira",
        summary=f"Mover {label} ({kind}, {_human_size(size)}) para a lixeira",
        details={"path": label, "kind": kind, "size": size, "trash": True},
    )


def _home_device(ctx: ToolContext, raw: str) -> Any:
    if ctx.home is None:
        raise LookupError("Casa indisponível.")
    name = str(raw or "").strip()
    if not name:
        raise LookupError("Diga qual aparelho.")
    devices = ctx.home.registry.resolve(name)
    if not devices:
        raise LookupError(f"Não encontrei o aparelho “{name}”.")
    if len(devices) > 1:
        names = ", ".join(device.name for device in devices[:5])
        raise LookupError(f"Tem mais de um aparelho com esse nome: {names}.")
    return devices[0]


def _home_preview(args: dict[str, Any], ctx: ToolContext) -> ToolPreview:
    action = str(args.get("action") or "").strip().lower()
    value = args.get("value")
    try:
        device = _home_device(ctx, str(args.get("device") or ""))
    except LookupError as exc:
        return ToolPreview(title="Controlar aparelho", summary=str(exc))
    critical = ctx.home._is_critical(device, action)
    label = f"{action} {value}" if value is not None else action
    summary = f"{device.name}"
    if device.room:
        summary += f" ({device.room})"
    summary += f": {label}" + (" — ação crítica" if critical else "")
    return ToolPreview(
        title="Controlar aparelho",
        summary=summary,
        details={
            "device": device.name,
            "room": device.room,
            "action": action,
            "value": value,
            "critical": critical,
        },
    )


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


async def files_write(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if not ctx.settings.files.allow_write:
        return ToolResult(False, "Escrita desativada nas configurações.")
    mode = str(args.get("mode") or "create").strip().lower()
    if mode not in WRITE_MODES:
        return ToolResult(
            False,
            "Modo inválido. Use create, overwrite ou append.",
            error="invalid_mode",
        )
    content = args.get("content")
    if not isinstance(content, str):
        return ToolResult(False, "O conteúdo precisa ser texto.", error="invalid_content")
    try:
        root, target, _kind = _write_target(ctx.settings, str(args.get("path") or ""))
    except files_service.FileError as exc:
        return ToolResult(False, str(exc), error="file_error")
    label = _label(root, target)
    exists = target.exists()
    if mode == "create" and exists:
        return ToolResult(
            False,
            f"Já existe {label}. Use overwrite para substituir ou append para acrescentar.",
            error="exists",
        )
    backup_id = None
    if exists and mode in ("overwrite", "append"):
        store = ctx.backups or BackupStore()
        try:
            meta = store.save(target, label=label)
            backup_id = meta["id"]
        except OSError as exc:
            return ToolResult(False, f"Não consegui criar backup: {exc}", error="backup_failed")
    try:
        result = files_service.write_file(
            ctx.settings, target, content, append=(mode == "append")
        )
    except files_service.FileError as exc:
        return ToolResult(False, str(exc), error="write_failed")
    summary = result.summary
    if backup_id:
        summary += f" Backup: {backup_id}."
    return ToolResult(
        True,
        summary,
        data={
            "path": label,
            "bytes": len(content.encode("utf-8")),
            "mode": mode,
            "created": not exists,
            "backup_id": backup_id,
        },
    )


async def files_delete(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if not ctx.settings.files.allow_write:
        return ToolResult(False, "Escrita desativada nas configurações.")
    try:
        root, target = _existing_target(ctx.settings, str(args.get("path") or ""))
    except files_service.FileError as exc:
        return ToolResult(False, str(exc), error="file_error")
    label = _label(root, target)
    kind = "dir" if target.is_dir() else files_service.kind_of(target)
    size = 0 if target.is_dir() else int(target.stat().st_size)
    try:
        result = files_service.delete_entry(ctx.settings, target)
    except files_service.FileError as exc:
        return ToolResult(False, str(exc), error="delete_failed")
    return ToolResult(
        True,
        f"Movi {label} para a lixeira.",
        data={
            "path": label,
            "trash": result.get("trash") or "",
            "kind": kind,
            "size": size,
        },
    )


async def home_status(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if ctx.home is None:
        return ToolResult(False, "Casa indisponível.", error="home_unavailable")
    devices = ctx.home.registry.list_devices()
    if not devices:
        return ToolResult(True, "Nenhum aparelho cadastrado.", data={"devices": []})
    lines: list[str] = []
    data: list[dict[str, Any]] = []
    for device in devices:
        room = f"[{device.room}] " if getattr(device, "room", "") else ""
        lines.append(f"- {room}{ctx.home._format_status(device)}")
        data.append(
            {
                "name": device.name,
                "room": device.room,
                "kind": device.kind,
                "state": dict(device.state or {}),
            }
        )
    return ToolResult(True, "Casa:\n" + "\n".join(lines), data={"devices": data})


async def home_control(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    action = str(args.get("action") or "").strip().lower()
    if action not in HOME_ACTIONS:
        return ToolResult(False, f"Ação inválida: {action}.", error="invalid_action")
    value = args.get("value")
    if action == "brightness":
        if not isinstance(value, int) or not (0 <= value <= 100):
            return ToolResult(
                False, "Para brilho, informe um valor de 0 a 100.", error="invalid_value"
            )
    elif action == "launch_app":
        if not isinstance(value, str) or not value.strip():
            return ToolResult(
                False,
                "Para abrir um app, informe o nome permitido (ex.: YouTube).",
                error="invalid_value",
            )
        value = value.strip()
    elif value is not None and not isinstance(value, (int, str)):
        return ToolResult(
            False, "O valor precisa ser um número inteiro ou texto.", error="invalid_value"
        )
    try:
        device = _home_device(ctx, str(args.get("device") or ""))
    except LookupError as exc:
        return ToolResult(False, str(exc), error="home_error")
    result = await ctx.home.action(device.id, action, value, confirmed=True)
    if result.kind == "error":
        return ToolResult(False, result.reply, error="home_error")
    return ToolResult(
        True,
        result.reply,
        data={
            "device": device.name,
            "device_id": device.id,
            "action": action,
            "value": value,
            "home_changed": True,
            "state": result.state,
        },
    )


async def alexa_devices(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if ctx.alexa is None:
        return ToolResult(False, "Integração Echo/Alexa indisponível.", error="alexa_unavailable")
    state = ctx.alexa.snapshot()
    if not state.get("ready"):
        return ToolResult(
            False,
            state.get("message") or "Integração Echo/Alexa não configurada.",
            error="alexa_unavailable",
        )
    devices = list(state.get("devices") or [])
    if not devices:
        try:
            devices = await ctx.alexa.list_devices(refresh=True)
        except Exception as exc:  # noqa: BLE001 - erro vira resultado
            return ToolResult(False, str(exc), error="alexa_error")
    if not devices:
        return ToolResult(True, "Nenhum Echo/Alexa encontrado na conta.", data={"devices": []})
    lines = [f"- {item.get('name')} ({item.get('serial')})" for item in devices]
    return ToolResult(True, "Echo/Alexa:\n" + "\n".join(lines), data={"devices": devices})


async def alexa_speak(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if ctx.alexa is None:
        return ToolResult(False, "Integração Echo/Alexa indisponível.", error="alexa_unavailable")
    message = str(args.get("message") or "").strip()
    device = str(args.get("device") or "").strip()
    try:
        reply = await ctx.alexa.speak(message, device)
    except Exception as exc:  # noqa: BLE001 - erro vira resultado
        return ToolResult(False, f"Não consegui falar no Echo: {exc}", error="alexa_error")
    return ToolResult(
        True,
        reply,
        data={"alexa_action": "speak", "message": message, "device": device},
    )


async def alexa_routine(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if ctx.alexa is None:
        return ToolResult(False, "Integração Echo/Alexa indisponível.", error="alexa_unavailable")
    utterance = str(args.get("utterance") or "").strip()
    try:
        reply = await ctx.alexa.run_routine(utterance)
    except Exception as exc:  # noqa: BLE001 - erro vira resultado
        return ToolResult(False, f"Não consegui executar a rotina: {exc}", error="alexa_error")
    return ToolResult(
        True,
        reply,
        data={"alexa_action": "routine", "utterance": utterance},
    )


def _alexa_routine_preview(args: dict[str, Any], ctx: ToolContext) -> ToolPreview:
    utterance = str(args.get("utterance") or "").strip()
    return ToolPreview(
        "Executar rotina no Echo/Alexa",
        f"Executar a rotina “{utterance}” no Echo/Alexa.",
        {"utterance": utterance},
    )


async def alexa_volume(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if ctx.alexa is None:
        return ToolResult(False, "Integração Echo/Alexa indisponível.", error="alexa_unavailable")
    level = args.get("level")
    if not isinstance(level, int):
        return ToolResult(False, "Informe o volume como inteiro de 0 a 100.", error="invalid_value")
    try:
        reply = await ctx.alexa.set_volume(level)
    except Exception as exc:  # noqa: BLE001 - erro vira resultado
        return ToolResult(False, f"Não consegui ajustar o volume: {exc}", error="alexa_error")
    return ToolResult(True, reply, data={"alexa_action": "volume", "level": level})


async def alexa_stop(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if ctx.alexa is None:
        return ToolResult(False, "Integração Echo/Alexa indisponível.", error="alexa_unavailable")
    try:
        reply = await ctx.alexa.stop()
    except Exception as exc:  # noqa: BLE001 - erro vira resultado
        return ToolResult(False, f"Não consegui parar o Echo: {exc}", error="alexa_error")
    return ToolResult(True, reply, data={"alexa_action": "stop"})


def _game_outcome_result(outcome: Any) -> ToolResult:
    data = {
        "outcome": outcome.to_dict(),
        "session_id": outcome.session_id,
        "action": outcome.action,
    }
    if outcome.status == "needs_confirmation":
        return ToolResult(
            True,
            outcome.reply,
            data={
                **data,
                "status": "needs_confirmation",
                "pending_id": outcome.pending_id,
            },
        )
    if not outcome.ok:
        return ToolResult(False, outcome.reply, data=data, error="game_action_rejected")
    return ToolResult(True, outcome.reply, data=data)


async def game_state(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if ctx.gaming is None:
        return ToolResult(False, "Modo Gaming indisponível.", error="gaming_unavailable")
    snapshot = ctx.gaming.snapshot()
    if not snapshot.get("enabled"):
        return ToolResult(
            False,
            snapshot.get("message") or "Modo Gaming desligado.",
            error="gaming_disabled",
        )
    active = snapshot.get("active")
    if active is None:
        return ToolResult(
            False,
            snapshot.get("message") or "Nenhum jogo conectado.",
            error="no_game",
        )
    session_id = str(args.get("session_id") or active.get("id") or "").strip()
    summary = ctx.gaming.state_summary(session_id)
    return ToolResult(
        True,
        summary,
        data={
            "session_id": session_id,
            "game": active.get("game"),
            "mode": active.get("mode"),
            "state": active.get("state"),
        },
    )


async def game_action(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if ctx.gaming is None:
        return ToolResult(False, "Modo Gaming indisponível.", error="gaming_unavailable")
    action = str(args.get("action") or "").strip().lower()
    if not action:
        return ToolResult(False, "Informe a ação do jogo.", error="invalid_value")
    params = args.get("params") if isinstance(args.get("params"), dict) else {}
    session_id = str(args.get("session_id") or "").strip() or None
    outcome = ctx.gaming.request_action(
        action, params, session_id=session_id, source="agent"
    )
    return _game_outcome_result(outcome)


async def game_say(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    if ctx.gaming is None:
        return ToolResult(False, "Modo Gaming indisponível.", error="gaming_unavailable")
    message = str(args.get("message") or "").strip()
    if not message:
        return ToolResult(False, "Escreva o que a Miko deve falar no jogo.", error="invalid_value")
    session_id = str(args.get("session_id") or "").strip() or None
    outcome = ctx.gaming.request_action(
        "say", {"text": message}, session_id=session_id, source="agent"
    )
    return _game_outcome_result(outcome)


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
            read_only=True,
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
            read_only=True,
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
            read_only=True,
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
            read_only=True,
        ),
        Tool(
            name="time_now",
            description="Diz a data e a hora atuais do computador.",
            parameters={"type": "object", "properties": {}, "required": []},
            permissions=("time",),
            handler=time_now,
            read_only=True,
        ),
        Tool(
            name="files_write",
            description=(
                "Cria, sobrescreve ou acrescenta texto em um arquivo dentro do workspace. "
                "O app pede confirmação antes de escrever."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Arquivo relativo ao workspace (ex.: resumo.txt).",
                    },
                    "content": {
                        "type": "string",
                        "description": "Conteúdo de texto a gravar.",
                    },
                    "mode": {
                        "type": "string",
                        "description": "create (novo), overwrite (substituir) ou append (acrescentar).",
                    },
                },
                "required": ["path", "content"],
            },
            permissions=("write",),
            handler=files_write,
            requires_confirmation=True,
            preview=preview_files_write,
        ),
        Tool(
            name="files_delete",
            description=(
                "Move um arquivo ou pasta do workspace para a lixeira. "
                "O app pede confirmação antes."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Arquivo ou pasta relativo ao workspace.",
                    }
                },
                "required": ["path"],
            },
            permissions=("write",),
            handler=files_delete,
            requires_confirmation=True,
            preview=preview_files_delete,
        ),
        Tool(
            name="home_status",
            description="Mostra o estado dos aparelhos da casa inteligente.",
            parameters={"type": "object", "properties": {}, "required": []},
            permissions=("home",),
            handler=home_status,
            read_only=True,
        ),
        Tool(
            name="home_control",
            description=(
                "Liga, desliga, ajusta brilho ou controla fechadura/portão de um aparelho "
                "da casa inteligente. O app pede confirmação antes."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "device": {
                        "type": "string",
                        "description": "Nome, apelido ou sala do aparelho.",
                    },
                    "action": {
                        "type": "string",
                        "description": (
                            "on, off, toggle, brightness, lock, unlock, open, close, "
                            "ou ações de TV: play_pause, next, previous, stop, home, "
                            "back, up, down, left, right, select, volume_up, "
                            "volume_down, mute, power, launch_app."
                        ),
                    },
                    "value": {
                        "description": (
                            "Valor opcional: brilho 0–100, ou nome do app para launch_app."
                        )
                    },
                },
                "required": ["device", "action"],
            },
            permissions=("home",),
            handler=home_control,
            requires_confirmation=True,
            preview=_home_preview,
        ),
        Tool(
            name="alexa_devices",
            description="Lista os dispositivos Echo/Alexa conectados na conta Amazon.",
            parameters={"type": "object", "properties": {}, "required": []},
            permissions=("home",),
            handler=alexa_devices,
            read_only=True,
        ),
        Tool(
            name="alexa_speak",
            description=(
                "Faz o Echo Dot/Alexa falar uma mensagem em voz alta pela conta "
                "Amazon configurada (integração opcional na nuvem)."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "message": {
                        "type": "string",
                        "description": "Mensagem curta que o Echo deve falar.",
                    },
                    "device": {
                        "type": "string",
                        "description": "Serial ou nome opcional do Echo; vazio usa o padrão/todos.",
                    },
                },
                "required": ["message"],
            },
            permissions=("home",),
            handler=alexa_speak,
        ),
        Tool(
            name="alexa_routine",
            description=(
                "Executa uma rotina da Alexa pelo nome. O app pede confirmação antes, "
                "porque rotinas podem controlar outros aparelhos."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "utterance": {
                        "type": "string",
                        "description": "Nome da rotina Alexa.",
                    }
                },
                "required": ["utterance"],
            },
            permissions=("home",),
            handler=alexa_routine,
            requires_confirmation=True,
            preview=_alexa_routine_preview,
        ),
        Tool(
            name="alexa_volume",
            description="Ajusta o volume do Echo/Alexa padrão (0 a 100).",
            parameters={
                "type": "object",
                "properties": {
                    "level": {
                        "type": "integer",
                        "description": "Volume de 0 a 100.",
                    }
                },
                "required": ["level"],
            },
            permissions=("home",),
            handler=alexa_volume,
        ),
        Tool(
            name="alexa_stop",
            description="Para o áudio/reprodução no Echo/Alexa.",
            parameters={"type": "object", "properties": {}, "required": []},
            permissions=("home",),
            handler=alexa_stop,
        ),
        Tool(
            name="game_state",
            description=(
                "Mostra o estado do jogo ativo no Modo Gaming (vida, inventário, "
                "entidades por perto, eventos recentes)."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        "description": "Sessão opcional; vazio usa a ativa.",
                    }
                },
                "required": [],
            },
            permissions=("game",),
            handler=game_state,
            read_only=True,
        ),
        Tool(
            name="game_action",
            description=(
                "Envia uma ação da allowlist do jogo ativo para a Miko (ex.: follow_player, "
                "come_here, stop, guard_area, collect_nearby_items, attack_hostile, use_item, "
                "place_block, break_block, say). O modo do jogo e o risco podem bloquear ou "
                "pedir confirmação."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "ID da ação allowlist do jogo (veja game_state).",
                    },
                    "params": {
                        "type": "object",
                        "description": "Parâmetros da ação (ex.: {\"item\":\"maçã\"}).",
                    },
                    "session_id": {
                        "type": "string",
                        "description": "Sessão opcional; vazio usa a ativa.",
                    },
                },
                "required": ["action"],
            },
            permissions=("game",),
            handler=game_action,
        ),
        Tool(
            name="game_say",
            description="Faz a Miko falar uma mensagem no chat do jogo ativo.",
            parameters={
                "type": "object",
                "properties": {
                    "message": {
                        "type": "string",
                        "description": "Mensagem curta para o chat do jogo.",
                    },
                    "session_id": {
                        "type": "string",
                        "description": "Sessão opcional; vazio usa a ativa.",
                    },
                },
                "required": ["message"],
            },
            permissions=("game",),
            handler=game_say,
        ),
    ]
