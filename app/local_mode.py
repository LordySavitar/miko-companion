"""Cérebro local: intenções de arquivo, aprendizado e respostas sem LLM.

A ideia é simples: as funções de arquivo são executadas por código Python
(openpyxl, pypdf, python-docx, faster-whisper) e nunca dependem do modelo.
Quando há LLM, o resultado entra como contexto para uma resposta mais natural;
quando não há internet (ou o modo local está ligado), a própria Miko responde
com um texto determinístico montado aqui.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import files
from .config import Settings
from .learning import Learning
from .memory import NOTE_LABELS, Memory

MAX_CONTEXT = 12_000
MAX_PREVIEW = 1_500

ACK = [
    "certo",
    "ok",
    "okay",
    "beleza",
    "entendi",
    "valeu",
    "obrigado",
    "obrigada",
    "bom dia",
    "boa tarde",
    "boa noite",
    "oi",
    "olá",
    "ola",
    "e aí",
    "e ai",
]

_FILE_WORDS = {
    "arquivo",
    "arquivos",
    "pasta",
    "pastas",
    "diretório",
    "diretorio",
    "planilha",
    "documento",
    "pdf",
    "docx",
    "csv",
    "xlsx",
    "xlsm",
    "áudio",
    "audio",
    "texto",
    "código",
    "codigo",
    "relatório",
    "relatorio",
}

_READ_RE = re.compile(
    r"^(?:miko[,\s]+)?(?:por\s+favor[,\s]+)?"
    r"(?:leia|ler|abra|abrir|mostre|mostra|exiba|exibe|resuma|resumir|"
    r"analise|analisa|analisar|transcreva|transcrever|descreva|descrever)\s+"
    r"(?:(?:o|a|os|as|um|uma)\s+)?"
    r"(?:(arquivos?|pastas?|diretório|diretorio|planilhas?|documentos?|pdf|docx|"
    r"csv|xlsx|xlsm|áudio|audio|texto|código|codigo|relatório|relatorio)\s+)?"
    r"(.+)$",
    re.IGNORECASE,
)

_LIST_RE = re.compile(
    r"^(?:miko[,\s]+)?(?:liste|lista|listar|mostre|mostra|exiba|exibe)\s+"
    r"(?:os\s+|as\s+)?(?:arquivos|pastas|conteúdo|conteudo)\s*"
    r"(?:(?:d[ao]|de|em)\s+)?(.+)?$",
    re.IGNORECASE,
)

_SEARCH_RE = re.compile(
    r"^(?:miko[,\s]+)?(?:procure|procura|pesquise|pesquisa|busque|busca|"
    r"encontre|encontra)\s+(?:por\s+)?(.+?)"
    r"(?:\s+(?:em|na|no|dentro\s+de)\s+(.+))?$",
    re.IGNORECASE,
)

_WRITE_RE = re.compile(
    r"^(?:miko[,\s]+)?(?:salve|salva|grave|grava|escreva|escreve|crie|cria)\s+"
    r"(?:o\s+arquivo\s+|um\s+arquivo\s+)?(.+?)\s+"
    r"(?:com|contendo|dizendo|assim)\s*:?\s*(.+)$",
    re.IGNORECASE,
)

_LEARN_RE = re.compile(
    r"^(?:miko[,\s]+)?(?:lembre(?:-se)?|lembra|anote|anota|guarde|guarda|"
    r"registre|registra|aprenda|aprende)\s+(?:que\s+|isso:?\s*)?(.+)$",
    re.IGNORECASE,
)

_FORGET_RE = re.compile(
    r"^(?:miko[,\s]+)?(?:esque[çc]a|esquece|apague|apaga|remova|remove|delete)\s+"
    r"(?:da\s+mem[óo]ria\s+|do\s+aprendizado\s+)?(?:que\s+|o\s+que\s+)?(.+)$",
    re.IGNORECASE,
)

_KNOWLEDGE_RE = re.compile(
    r"o\s+que\s+(?:voc[êe]\s+)?(?:sabe|aprendeu|lembra|guardou)|"
    r"(?:meus|seus)\s+aprendizados|"
    r"o\s+que\s+tem\s+na\s+(?:sua\s+)?mem[óo]ria|"
    r"quais\s+s[ãa]o\s+suas\s+lembran[çc]as",
    re.IGNORECASE,
)

_REL_NOTE_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (
        re.compile(
            r"^(?:miko[,\s]+)?(?:piada interna|guarda (?:essa|esta) piada|"
            r"anota (?:essa|esta) piada)\s*[:\-]\s*(.+)$",
            re.IGNORECASE,
        ),
        "joke",
        "Piada interna",
    ),
    (
        re.compile(
            r"^(?:miko[,\s]+)?(?:assunto sens[ií]vel|ponto sens[ií]vel)\s*[:\-]\s*(.+)$",
            re.IGNORECASE,
        ),
        "sensitive",
        "Assunto sensível",
    ),
    (
        re.compile(
            r"^(?:miko[,\s]+)?(?:promessa|prometi que|combinamos que)\s*[:\-]?\s*(.+)$",
            re.IGNORECASE,
        ),
        "promise",
        "Promessa",
    ),
    (
        re.compile(
            r"^(?:miko[,\s]+)?(?:assunto em aberto|para retomar|"
            r"me pergunta depois sobre|me cobra depois sobre)\s*[:\-]?\s*(.+)$",
            re.IGNORECASE,
        ),
        "open_loop",
        "Assunto em aberto",
    ),
]


@dataclass
class Action:
    kind: str
    reply: str
    context: str = ""
    local: bool = False
    items: list[dict[str, Any]] = field(default_factory=list)


def _human_size(size: int) -> str:
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def _clean_path(raw: str) -> str:
    return raw.strip().strip("\"'“”‘’").strip().strip(":;,. ").strip("\"'").strip()


def _explicit_file_word(word: str | None) -> bool:
    return bool(word and word.lower().strip() in _FILE_WORDS)


def _looks_like_path(target: str, explicit: bool) -> bool:
    if not target:
        return False
    if explicit:
        return True
    if re.search(r"[\\/]", target):
        return True
    return bool(
        re.search(
            r"\.(?:txt|md|markdown|json|ya?ml|toml|ini|cfg|py|js|mjs|ts|tsx|jsx|"
            r"html?|css|scss|xml|log|sql|csv|tsv|xlsx|xlsm|pdf|docx|mp3|wav|m4a|"
            r"ogg|opus|flac|aac|wma|webm)\b",
            target,
            re.IGNORECASE,
        )
    )


def _truncate(text: str, limit: int) -> tuple[str, bool]:
    text = text or ""
    if len(text) <= limit:
        return text, False
    return text[:limit].rstrip() + "\n\n[…]", True


def _list_reply(result: dict[str, Any]) -> str:
    entries = result.get("entries") or []
    if not entries:
        return f"A pasta `{result.get('path', '.')}` está vazia."
    lines = [f"Conteúdo de `{result.get('path', '.')}`:"]
    for entry in entries[:60]:
        if entry.get("is_dir"):
            lines.append(f"- 📁 {entry['name']}/")
        else:
            size = _human_size(int(entry.get("size") or 0))
            lines.append(f"- 📄 {entry['name']} ({entry.get('kind', '?')}, {size})")
    if len(entries) > 60:
        lines.append(f"… e mais {len(entries) - 60} item(ns).")
    return "\n".join(lines)


def _read_reply(result: files.FileResult) -> str:
    label = Path(result.path).name
    if result.kind == "audio":
        preview, cut = _truncate(result.text or "", MAX_PREVIEW)
        body = preview if preview else "(não encontrei fala no áudio)"
        return f"{result.summary}\n\n{body}" + ("\n\n[transcrição parcial]" if cut else "")
    preview, cut = _truncate(result.text or "", MAX_PREVIEW)
    suffix = "\n\n[mostrei só o começo; posso resumir ou procurar algo específico]" if cut else ""
    return f"Li `{label}` ({result.kind}).\n\n{preview}{suffix}"


def _context_from(result: files.FileResult) -> str:
    text, cut = _truncate(result.text or "", MAX_CONTEXT)
    notes = [f"Ferramenta local leu `{result.path}` ({result.kind})."]
    if result.summary and result.kind == "audio":
        notes.append(result.summary)
    if cut:
        notes.append("[conteúdo truncado]")
    return "\n".join(notes) + "\n\n" + text


def _verbosity(style: Any) -> str:
    profile = getattr(style, "profile", None)
    return getattr(profile, "verbosity", "media") if profile else "media"


def _emoji(style: Any) -> str:
    try:
        return style.emoji() if style is not None else ""
    except Exception:  # noqa: BLE001 - estilo é opcional
        return ""


def _call_name(settings: Settings, style: Any) -> str:
    if style is not None and hasattr(style, "call_name"):
        return style.call_name()
    return settings.user.get("name") or "você"


def _knowledge_reply(memory: Memory, learning: Learning, style: Any = None) -> str:
    limit = {"curta": 5, "media": 12, "longa": 40}.get(_verbosity(style), 12)
    facts = memory.all_facts(limit)
    items = learning.all(limit=limit)
    notes = memory.all_notes(limit=limit)
    parts: list[str] = []
    if items:
        parts.append("Aprendizados que guardei:")
        for item in reversed(items):
            parts.append(f"- {item['content']}")
    if facts:
        parts.append("\nFatos da nossa memória:")
        for fact in facts:
            parts.append(f"- {fact}")
    if notes:
        parts.append("\nMemórias de relacionamento:")
        for note in reversed(notes):
            label = NOTE_LABELS.get(str(note["kind"]), str(note["kind"]))
            parts.append(f"- {label}: {note['content']}")
    if not parts:
        return (
            "Ainda não aprendi nada específico sobre você. Se quiser, diga coisas como "
            "“lembre que eu gosto de café” ou “prefiro que você fale mais devagar”."
        )
    if _verbosity(style) != "curta":
        parts.append(
            "\nPosso esquecer algo se você pedir: “esqueça que eu gosto de café”."
        )
    return "\n".join(parts) + _emoji(style)


def _format_matches(query: str, matches: list[dict[str, Any]]) -> str:
    if not matches:
        return f"Não encontrei “{query}” nos arquivos de texto."
    lines = [f"Encontrei {len(matches)} ocorrência(s) para “{query}”:"]
    for match in matches[:25]:
        lines.append(f"- {match['path']}:{match['line']} — {match['text']}")
    if len(matches) > 25:
        lines.append(f"… e mais {len(matches) - 25}.")
    return "\n".join(lines)


def handle(
    settings: Settings,
    memory: Memory,
    learning: Learning,
    text: str,
    style: Any = None,
) -> Action | None:
    """Executa uma intenção local explícita. Retorna None para conversa normal."""
    raw = " ".join((text or "").split()).strip()
    if not raw or len(raw) > 2000:
        return None
    low = raw.lower()

    # ---------------------------------------------------------- memória local
    if _KNOWLEDGE_RE.search(low):
        return Action(
            kind="knowledge",
            reply=_knowledge_reply(memory, learning, style),
            local=True,
        )

    forget = _FORGET_RE.match(raw)
    if forget and ("mem" in low or "aprend" in low or "lembran" in low or low.startswith(("esque", "apague"))):
        query = _clean_path(forget.group(1))
        if not query:
            return Action(kind="forget", reply="Diga o que devo esquecer.", local=True)
        if re.search(r"\b(?:tudo|todos|todas|aprendizados)\b", query, re.IGNORECASE):
            learning.wipe()
            return Action(kind="forget", reply="Apaguei todos os aprendizados que eu tinha.", local=True)
        removed = learning.forget(query)
        if removed:
            return Action(
                kind="forget",
                reply=f"Pronto, esqueci {removed} item(ns) relacionado(s) a “{query}”.",
                local=True,
            )
        return Action(
            kind="forget",
            reply=f"Não achei nada guardado sobre “{query}”.",
            local=True,
        )

    for pattern, kind, label in _REL_NOTE_PATTERNS:
        match = pattern.match(raw)
        if not match:
            continue
        content = _clean_path(match.group(1))
        if len(content) < 4:
            return Action(
                kind="memory_note",
                reply="Me conta um pouquinho mais para eu guardar direito.",
                local=True,
            )
        try:
            item = memory.add_note(content, kind=kind, source="user")
        except ValueError:
            item = None
        if item is None:
            return Action(
                kind="memory_note",
                reply="Isso eu já tinha guardado. 🙂",
                local=True,
            )
        return Action(
            kind="memory_note",
            reply=f"Guardei em {label}: {content}",
            local=True,
            items=[item],
        )

    learn = _LEARN_RE.match(raw)
    if learn:
        content = _clean_path(learn.group(1))
        if len(content) >= 4:
            captured = learning.capture(
                content, max_items=settings.learning.max_items
            )
            if captured:
                summary = "; ".join(item["content"] for item in captured)
                return Action(
                    kind="learn",
                    reply=f"Anotei: {summary}",
                    local=True,
                    items=captured,
                )
            item = learning.add(
                content,
                kind="note",
                source="user",
                max_items=settings.learning.max_items,
            )
            if item:
                return Action(
                    kind="learn",
                    reply=f"Anotei: {item['content']}",
                    local=True,
                    items=[item],
                )
            return Action(
                kind="learn",
                reply="Isso eu já tinha guardado. 😊",
                local=True,
            )

    # --------------------------------------------------------------- arquivos
    if not settings.files.enabled:
        return None

    try:
        listed = _LIST_RE.match(raw)
        if listed:
            target = _clean_path(listed.group(1) or ".")
            target = re.sub(r"^(?:d[ao]|de|em)\s+", "", target, flags=re.IGNORECASE).strip() or "."
            target = re.sub(r"^(?:pasta|diret[óo]rio)\s+", "", target, flags=re.IGNORECASE).strip() or "."
            if target.lower() in {"atual", "aqui", "local", "raiz", "principal", "trabalho"}:
                target = "."
            result = files.list_dir(settings, target)
            reply = _list_reply(result)
            return Action(
                kind="list",
                reply=reply,
                context=f"Ferramenta local listou a pasta `{result.get('path', '.')}`.\n\n{reply}",
                local=False,
            )

        searched = _SEARCH_RE.match(raw)
        if searched:
            query = _clean_path(searched.group(1))
            target = _clean_path(searched.group(2) or ".")
            if query and query.lower() not in ("arquivos", "tudo", "algo"):
                result = files.search_files(settings, query, target)
                reply = _format_matches(result["query"], result["matches"])
                context = "\n".join(
                    f"{m['path']}:{m['line']} {m['text']}" for m in result["matches"][:25]
                )
                return Action(
                    kind="search",
                    reply=reply,
                    context=f"Ferramenta local pesquisou por “{query}” em `{target}`.\n\n{context}",
                    local=False,
                )

        written = _WRITE_RE.match(raw)
        if written:
            target = _clean_path(written.group(1))
            content = written.group(2).strip()
            explicit = bool(re.search(r"\barquivo\b", raw, re.IGNORECASE))
            if _looks_like_path(target, explicit):
                result = files.write_file(settings, target, content)
                return Action(
                    kind="write",
                    reply=result.summary,
                    local=True,
                )

        read = _READ_RE.match(raw)
        if read:
            word = read.group(1)
            target = _clean_path(read.group(2))
            if _looks_like_path(target, _explicit_file_word(word)):
                result = files.read_file(settings, target)
                return Action(
                    kind="read",
                    reply=_read_reply(result),
                    context=_context_from(result),
                    local=False,
                )
    except files.FileError as exc:
        return Action(kind="file_error", reply=f"Não consegui: {exc}", local=True)

    return None


def local_reply(
    settings: Settings,
    memory: Memory,
    learning: Learning,
    text: str,
    style: Any = None,
) -> str:
    """Resposta determinística para quando não há LLM disponível."""
    low = " ".join((text or "").lower().split())
    verbosity = _verbosity(style)
    suffix = _emoji(style)
    if not low:
        return "Estou aqui." + suffix

    if re.search(r"\bque\s+horas?\b|\bhor[áa]rio\b", low):
        return f"Agora são {datetime.now().strftime('%H:%M')}."
    if re.search(r"\bque\s+dia\b|\bdata\s+de\s+hoje\b|\bhoje\s+[ée]\b", low):
        weekdays = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
        now = datetime.now()
        return f"Hoje é {weekdays[now.weekday()]}, {now.strftime('%d/%m/%Y')}."
    if re.search(r"\bquem\s+[ée]\s+voc[êe]\b|\bseu\s+nome\b", low):
        tone = getattr(getattr(style, "profile", None), "tone", "calmo")
        if tone == "direto":
            return "Sou a Miko. Neste modo, funciono sem internet."
        if tone == "animado":
            return "Sou a Miko! E sim, funciono até sem internet por aqui." + suffix
        if tone == "brincalhao":
            return "Sou a Miko, sua parceira de computador — e funciono sem internet também." + suffix
        return "Sou a Miko, sua companheira aqui no PC. Neste modo eu funciono sem internet." + suffix
    if re.search(r"\b(?:tudo\s+bem|como\s+voc[êe]\s+est[áa])\b", low):
        return "Tudo bem por aqui! E você? Estou funcionando no modo local." + suffix

    if _KNOWLEDGE_RE.search(low):
        return _knowledge_reply(memory, learning, style)

    if re.search(r"\b(?:obrigad[oa]|valeu|agradeç[oa])\b", low):
        return f"De nada, {_call_name(settings, style)}!" + suffix
    if low in ACK or any(low == word or low.startswith(word + " ") for word in ACK):
        return "Oi! Estou aqui." + suffix

    # tenta lembrar de algo relacionado ao que ele falou
    limit = {"curta": 2, "media": 4, "longa": 6}.get(verbosity, 4)
    recalls = learning.recall(text, limit)
    facts = memory.recall_facts(text, limit)
    if recalls or facts:
        lines = ["Sobre isso, eu lembro:"]
        lines.extend(f"- {item}" for item in dict.fromkeys(recalls + facts))
        if verbosity != "curta":
            lines.append(
                "Estou em modo local, então respondo com o que guardei. Se quiser, "
                "posso ler um arquivo: diga “leia o arquivo relatorio.pdf”."
            )
        return "\n".join(lines) + suffix

    stats = memory.stats()
    if verbosity == "curta":
        return "Estou no modo local (sem internet): uso o que aprendi e seus arquivos." + suffix
    if stats.get("turns"):
        if verbosity == "longa":
            return (
                "Estou no modo local (sem internet). Consigo conversar de forma básica, "
                "lembrar do que você me ensinou, listar/ler arquivos da pasta `workspace` "
                "e transcrever áudios. Para respostas mais elaboradas, configure um modelo "
                "local no Ollama ou religue a internet."
            )
        return (
            "Estou no modo local (sem internet). Uso a memória, os aprendizados e as "
            "ferramentas de arquivo. Para conversas mais ricas, ligue o modelo local."
        ) + suffix
    return (
        "Estou no modo local (sem internet). Posso listar e ler arquivos da pasta "
        "`workspace`, transcrever áudios e guardar preferências com “lembre que…”. "
        "Para conversas mais ricas, configure um modelo local no Ollama ou use a nuvem."
    ) + suffix
