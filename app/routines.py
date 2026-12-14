"""Rotinas e lembretes locais.

Uma rotina é um lembrete único, um hábito diário, um intervalo ou um gatilho
por frase. A criação é determinística (regex em português) e o agendador roda
no próprio servidor, sem depender de LLM.
"""

from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .config import DATA_DIR, Settings
from .tools import ToolContext, ToolRegistry

KINDS = ("reminder", "daily", "interval", "phrase")
WEEKDAYS = {
    "segunda": 0,
    "terca": 1,
    "terça": 1,
    "quarta": 2,
    "quinta": 3,
    "sexta": 4,
    "sabado": 5,
    "sábado": 5,
    "domingo": 6,
}

REMINDER_WORD = re.compile(r"\blembr", re.IGNORECASE)
RELATIVE_SUFFIX = re.compile(
    r"^(?:me\s+)?(?:lembre|avise|diga|mande)\s+"
    r"(?:daqui\s+a|em)\s+(\d+)\s+(minutos?|min|horas?|h)\s+"
    r"(?:de\s+|que\s+|para\s+)?(.+)$",
    re.IGNORECASE,
)
RELATIVE_POST = re.compile(
    r"^(?:daqui\s+a|em)\s+(\d+)\s+(minutos?|min|horas?|h)\s+"
    r"(?:me\s+)?(?:lembre|avise|diga|mande)\s*"
    r"(?:de\s+|que\s+|para\s+)?(.+)$",
    re.IGNORECASE,
)
RELATIVE_PREFIX = re.compile(
    r"^(?:me\s+)?(?:lembre|avise|diga|mande)\s+(?:de\s+|que\s+|para\s+)?"
    r"(.+?)\s+(?:daqui\s+a|em)\s+(\d+)\s+(minutos?|min|horas?|h)\b",
    re.IGNORECASE,
)
DAILY = re.compile(
    r"\b(?:todos\s+os\s+dias|todas\s+as\s+noites|toda\s+(?:manh[ãa]|tarde|noite|"
    r"segunda|ter[çc]a|quarta|quinta|sexta|s[áa]bado|domingo))\b",
    re.IGNORECASE,
)
TIME = re.compile(
    r"(?:às|as|a\s+partir\s+das)\s+(\d{1,2})(?::(\d{2}))?\s*(?:h|hs|horas?)?",
    re.IGNORECASE,
)
TIME_H = re.compile(r"\b(\d{1,2})h(?:\s*(\d{2}))?\b", re.IGNORECASE)
INTERVAL = re.compile(
    r"\ba\s+cada\s+(\d+)\s+(minutos?|min|horas?|h)\s*,?\s*"
    r"(?:me\s+)?(?:lembre|avise|diga|mande|execute|executa|rode|roda|use|usa|"
    r"fa[çc]a|realize|realiza)\s*(?:de\s+|que\s+|para\s+)?(.+)$",
    re.IGNORECASE,
)
PHRASE = re.compile(
    r"(?:quando|sempre\s+que|toda\s+vez\s+que)\s+eu\s+"
    r"(?:disser|falar|pedir|mandar)\s+[\"“']?(.+?)[\"”']?\s*,?\s*"
    r"(?:fa[çc]a|faz|execute|executa|me\s+diga|diga|responda|responda\s+com)\s+(.+)$",
    re.IGNORECASE,
)
PHRASE_SIMPLE = re.compile(
    r"(?:quando|sempre\s+que|toda\s+vez\s+que)\s+eu\s+"
    r"(?:disser|falar|pedir|mandar)\s+[\"“']?(.+?)[\"”']?\s*,\s*(.+)$",
    re.IGNORECASE,
)


@dataclass
class Routine:
    id: str
    name: str
    kind: str
    message: str = ""
    trigger: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)
    at: str = ""
    interval_minutes: int = 0
    weekdays: list[int] = field(default_factory=list)
    enabled: bool = True
    created_at: float = field(default_factory=time.time)
    last_run: float | None = None
    next_run: float | None = None
    source: str = "chat"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "message": self.message,
            "trigger": self.trigger,
            "steps": self.steps,
            "at": self.at,
            "interval_minutes": self.interval_minutes,
            "weekdays": self.weekdays,
            "enabled": self.enabled,
            "created_at": self.created_at,
            "last_run": self.last_run,
            "next_run": self.next_run,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Routine:
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:10]),
            name=str(data.get("name") or "Rotina"),
            kind=str(data.get("kind") or "reminder"),
            message=str(data.get("message") or ""),
            trigger=str(data.get("trigger") or ""),
            steps=list(data.get("steps") or []),
            at=str(data.get("at") or ""),
            interval_minutes=int(data.get("interval_minutes") or 0),
            weekdays=[int(day) for day in data.get("weekdays") or []],
            enabled=bool(data.get("enabled", True)),
            created_at=float(data.get("created_at") or time.time()),
            last_run=(
                float(data["last_run"]) if data.get("last_run") is not None else None
            ),
            next_run=(
                float(data["next_run"]) if data.get("next_run") is not None else None
            ),
            source=str(data.get("source") or "chat"),
        )


@dataclass
class ParsedRoutine:
    kind: str
    name: str
    message: str
    trigger: str = ""
    at: str = ""
    interval_minutes: int = 0
    weekdays: list[int] = field(default_factory=list)
    action: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)
    skill_ref: str = ""


@dataclass
class RoutineRun:
    reply: str
    context: str = ""
    steps: list[Any] = field(default_factory=list)
    needs_confirmation: bool = False


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
    return " ".join(
        "".join(ch for ch in decomposed if not unicodedata.combining(ch)).split()
    )


def _clean_message(text: str) -> str:
    value = (text or "").strip().strip(" .,;:!?-")
    value = re.sub(
        r"^(?:de|que|para|me\s+lembrar\s+de|me\s+lembre\s+de|me\s+dizer)\s+",
        "",
        value,
        flags=re.IGNORECASE,
    )
    return value.strip(" .,;:!?-")


SKILL_VERBS = (
    "execute|executa|rode|roda|inicie|inicia|chame|chama|use|usa|realize|"
    "realiza|fa[çc]a"
)
SKILL_STRONG_VERBS = (
    "execute|executa|rode|roda|inicie|inicia|chame|chama"
)
SKILL_VERB = re.compile(
    rf"^(?:{SKILL_VERBS})\s+(?:(?:a|o)\s+)?(?:habilidade|skill)\s+(.+)$",
    re.IGNORECASE,
)
SKILL_VERB_PLAIN = re.compile(
    rf"^(?:{SKILL_STRONG_VERBS})\s+(?:(?:a|o)\s+)?(.+)$", re.IGNORECASE
)
SKILL_WORD = re.compile(
    r"^(?:(?:a|o)\s+)?(?:habilidade|skill)\s+(.+)$", re.IGNORECASE
)
SKILL_PREFIX_VERB = re.compile(
    rf"\b(?:{SKILL_STRONG_VERBS})\b", re.IGNORECASE
)


def _skill_action(text: str) -> tuple[bool, str]:
    """Separa comandos do tipo “execute a habilidade X” do texto comum."""
    value = " ".join((text or "").split()).strip(" .,;:!?-")
    if not value:
        return False, ""
    match = (
        SKILL_VERB.match(value)
        or SKILL_VERB_PLAIN.match(value)
        or SKILL_WORD.match(value)
    )
    if not match:
        return False, ""
    ref = (
        match.group(1)
        .strip()
        .strip(" .,;:!?-")
        .strip("\"'“”‘’")
        .strip()
    )
    return bool(ref), ref


def _name_for(kind: str, message: str, trigger: str = "") -> str:
    base = trigger or message or "rotina"
    base = " ".join(base.split())[:48]
    if kind == "reminder":
        return base
    if kind == "daily":
        return "Diário: " + base
    if kind == "interval":
        return "Intervalo: " + base
    return "Quando: " + base


def _time_parts(text: str) -> tuple[int, int] | None:
    match = TIME.search(text) or TIME_H.search(text)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def _day_offset(text: str, now: datetime) -> int:
    low = _fold(text)
    if "depois de amanha" in low:
        return 2
    if "amanha" in low:
        return 1
    for name, index in WEEKDAYS.items():
        if re.search(rf"\b{re.escape(_fold(name))}\b", low):
            delta = (index - now.weekday()) % 7
            return delta or 7
    return 0


def _next_daily(at: str, weekdays: list[int], now: datetime) -> float:
    try:
        hour, minute = (int(part) for part in at.split(":", 1))
    except (ValueError, TypeError):
        hour, minute = 8, 0
    for offset in range(8):
        day = (now + timedelta(days=offset)).date()
        if weekdays and day.weekday() not in weekdays:
            continue
        candidate = datetime.combine(day, datetime.min.time()).replace(
            hour=hour, minute=minute
        )
        if candidate.timestamp() > now.timestamp():
            return candidate.timestamp()
    return (now + timedelta(days=1)).timestamp()


def _iso_at(text: str, hour: int, minute: int, now: datetime) -> str:
    offset = _day_offset(text, now)
    day = (now + timedelta(days=offset)).date()
    candidate = datetime.combine(day, datetime.min.time()).replace(
        hour=hour, minute=minute
    )
    if candidate.timestamp() <= now.timestamp():
        candidate += timedelta(days=1)
    return candidate.isoformat(timespec="minutes")


def _next_for(routine: Routine, now: datetime | None = None) -> float | None:
    now = now or datetime.now()
    if routine.kind == "reminder" and routine.at:
        try:
            return datetime.fromisoformat(routine.at).timestamp()
        except ValueError:
            return None
    if routine.kind == "daily" and routine.at:
        return _next_daily(routine.at, routine.weekdays, now)
    if routine.kind == "interval" and routine.interval_minutes:
        return now.timestamp() + routine.interval_minutes * 60
    return None


class RoutineStore:
    def __init__(self, path: Path | None = None, max_items: int = 100) -> None:
        self.path = path or (DATA_DIR / "routines.json")
        self.max_items = max(1, int(max_items or 100))
        self._lock = threading.RLock()
        self._items: list[Routine] | None = None

    def _load(self) -> list[Routine]:
        if self._items is not None:
            return self._items
        items: list[Routine] = []
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8-sig"))
                raw = data.get("items") if isinstance(data, dict) else data
                if isinstance(raw, list):
                    items = [
                        Routine.from_dict(item)
                        for item in raw
                        if isinstance(item, dict)
                    ]
        except (OSError, json.JSONDecodeError):
            items = []
        self._items = items
        return items

    def _save(self) -> None:
        with self._lock:
            items = self._load()
            payload = {"items": [item.to_dict() for item in items]}
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                staging = self.path.with_suffix(self.path.suffix + ".tmp")
                staging.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                staging.replace(self.path)
            except OSError:
                pass

    def all(self) -> list[Routine]:
        with self._lock:
            return list(self._load())

    def get(self, routine_id: str) -> Routine | None:
        with self._lock:
            return next(
                (item for item in self._load() if item.id == routine_id), None
            )

    def add(self, routine: Routine) -> Routine:
        with self._lock:
            items = self._load()
            items.append(routine)
            if len(items) > self.max_items:
                del items[: len(items) - self.max_items]
            self._save()
            return routine

    def update(self, routine: Routine) -> Routine:
        with self._lock:
            items = self._load()
            for index, item in enumerate(items):
                if item.id == routine.id:
                    items[index] = routine
                    break
            self._save()
            return routine

    def delete(self, routine_id: str) -> bool:
        with self._lock:
            items = self._load()
            before = len(items)
            items[:] = [item for item in items if item.id != routine_id]
            if len(items) != before:
                self._save()
                return True
            return False


class RoutineService:
    def __init__(
        self, store: RoutineStore | None = None, settings: Settings | None = None
    ) -> None:
        self.store = store or RoutineStore()
        self.settings = settings

    def all(self) -> list[Routine]:
        return self.store.all()

    def get(self, routine_id: str) -> Routine | None:
        return self.store.get(routine_id)

    def describe(self) -> list[dict[str, Any]]:
        return [item.to_dict() for item in self.store.all()]

    def parse(self, text: str) -> ParsedRoutine | None:
        raw = " ".join((text or "").split()).strip()
        if not raw:
            return None
        now = datetime.now()

        interval = INTERVAL.search(raw)
        if interval:
            amount = max(1, int(interval.group(1)))
            unit = _fold(interval.group(2))
            minutes = amount * (60 if unit.startswith("h") else 1)
            message = _clean_message(interval.group(3))
            skill_intent, skill_ref = _skill_action(message)
            if not skill_intent:
                prefix = raw[: interval.start(3)]
                if SKILL_PREFIX_VERB.search(prefix):
                    ref = message.strip("\"'“”‘’ .,;:!?-")
                    if ref:
                        skill_intent, skill_ref = True, ref
            if skill_intent:
                message = skill_ref
            if message:
                return ParsedRoutine(
                    kind="interval",
                    name=_name_for("interval", message),
                    message=message,
                    interval_minutes=minutes,
                    skill_ref=skill_ref if skill_intent else "",
                )

        phrase = PHRASE.search(raw) or PHRASE_SIMPLE.search(raw)
        if phrase:
            trigger = _clean_message(phrase.group(1))
            action = _clean_message(phrase.group(2))
            skill_intent, skill_ref = _skill_action(action)
            if skill_intent:
                action = skill_ref
            if trigger and action:
                return ParsedRoutine(
                    kind="phrase",
                    name=_name_for("phrase", action, trigger),
                    message=action,
                    trigger=trigger,
                    action=action,
                    skill_ref=skill_ref if skill_intent else "",
                )

        if DAILY.search(raw):
            low = _fold(raw)
            weekdays: list[int] = []
            for name, index in WEEKDAYS.items():
                if re.search(rf"\b{re.escape(_fold(name))}\b", low):
                    weekdays.append(index)
            parts = _time_parts(raw)
            if parts is None:
                if "manha" in low:
                    parts = (8, 0)
                elif "tarde" in low:
                    parts = (14, 0)
                elif "noite" in low:
                    parts = (20, 0)
            if parts is not None:
                hour, minute = parts
                message = raw
                time_match = TIME.search(raw) or TIME_H.search(raw)
                if time_match:
                    message = raw[time_match.end() :]
                message = _clean_message(message)
                message = re.sub(
                    r"^(?:todos\s+os\s+dias|todas\s+as\s+noites|toda\s+"
                    r"(?:manh[ãa]|tarde|noite|segunda|ter[çc]a|quarta|quinta|sexta|"
                    r"s[áa]bado|domingo))\s*",
                    "",
                    message,
                    flags=re.IGNORECASE,
                )
                message = re.sub(
                    r"^(?:me\s+)?(?:lembre|lembrar|diga|dizer|d[êe]|dar|fa[çc]a|fazer|"
                    r"mande|mandar|avise|avisar|resuma|resumir)\s+"
                    r"(?:de\s+|que\s+|para\s+)?",
                    "",
                    message,
                    flags=re.IGNORECASE,
                ).strip()
                skill_intent, skill_ref = _skill_action(message)
                if skill_intent:
                    message = skill_ref
                if message:
                    return ParsedRoutine(
                        kind="daily",
                        name=_name_for("daily", message),
                        message=message,
                        at=f"{hour:02d}:{minute:02d}",
                        weekdays=sorted(set(weekdays)),
                        skill_ref=skill_ref if skill_intent else "",
                    )

        if REMINDER_WORD.search(raw):
            time_match = TIME.search(raw) or TIME_H.search(raw)
            if time_match:
                hour = int(time_match.group(1))
                minute = int(time_match.group(2) or 0)
            else:
                hour = minute = -1
            if time_match and 0 <= hour <= 23 and 0 <= minute <= 59:
                before = raw[: time_match.start()]
                after = raw[time_match.end() :]
                before = re.sub(
                    r"^\s*lembrete\s+(?:para\s+)?", "", before, flags=re.IGNORECASE
                )
                before = re.sub(
                    r"^\s*(?:me\s+)?lembr(?:e|a|ar)\s+",
                    "",
                    before,
                    flags=re.IGNORECASE,
                )
                before = _clean_message(before)
                after = _clean_message(after)
                day_words = {
                    "amanha",
                    "hoje",
                    "depois de amanha",
                    "segunda",
                    "terca",
                    "quarta",
                    "quinta",
                    "sexta",
                    "sabado",
                    "domingo",
                }
                if after and (not before or _fold(before) in day_words):
                    message = after
                else:
                    message = before or after
                if message and _fold(message) not in day_words:
                    return ParsedRoutine(
                        kind="reminder",
                        name=_name_for("reminder", message),
                        message=message,
                        at=_iso_at(raw, hour, minute, now),
                    )

        for pattern, message_group, amount_group, unit_group in (
            (RELATIVE_SUFFIX, 3, 1, 2),
            (RELATIVE_POST, 3, 1, 2),
            (RELATIVE_PREFIX, 1, 2, 3),
        ):
            relative = pattern.search(raw)
            if not relative:
                continue
            amount = max(1, int(relative.group(amount_group)))
            unit = _fold(relative.group(unit_group))
            minutes = amount * (60 if unit.startswith("h") else 1)
            message = _clean_message(relative.group(message_group))
            if message:
                when = (now + timedelta(minutes=minutes)).isoformat(timespec="minutes")
                return ParsedRoutine(
                    kind="reminder",
                    name=_name_for("reminder", message),
                    message=message,
                    at=when,
                )
        return None

    @staticmethod
    def looks_like_reminder(text: str) -> bool:
        low = _fold(text)
        return "lembr" in low and (
            "me lembre" in low or "lembrete" in low or low.startswith("lembre")
        )

    def add_parsed(self, parsed: ParsedRoutine) -> Routine:
        routine = Routine(
            id=uuid.uuid4().hex[:10],
            name=parsed.name,
            kind=parsed.kind,
            message=parsed.message,
            trigger=parsed.trigger,
            at=parsed.at,
            interval_minutes=parsed.interval_minutes,
            weekdays=parsed.weekdays,
            steps=list(parsed.steps),
            source="chat",
        )
        routine.next_run = _next_for(routine)
        return self.store.add(routine)

    def create(self, text: str) -> tuple[Routine | None, str]:
        parsed = self.parse(text)
        if parsed is None:
            return None, (
                "Não entendi a rotina. Tente algo como “me lembre amanhã às 8h de "
                "tomar água”, “todos os dias às 7h me lembre de beber água” ou "
                "“a cada 30 minutos me lembre de alongar”."
            )
        routine = self.add_parsed(parsed)
        return routine, self.describe_reply(routine)

    @staticmethod
    def describe_reply(routine: Routine) -> str:
        has_skill = any(
            isinstance(step, dict) and step.get("skill") for step in routine.steps
        )
        if routine.kind == "reminder":
            try:
                when = datetime.fromisoformat(routine.at).strftime("%d/%m às %H:%M")
            except ValueError:
                when = routine.at
            return f"Pronto! Vou te lembrar de {routine.message} em {when}."
        if routine.kind == "daily":
            days = ""
            if routine.weekdays:
                names = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
                days = " (" + ", ".join(names[day] for day in routine.weekdays) + ")"
            if has_skill:
                return (
                    f"Pronto! Todos os dias às {routine.at}{days} vou executar a "
                    f"habilidade “{routine.message}”."
                )
            return (
                f"Pronto! Todos os dias às {routine.at}{days} vou te lembrar de "
                f"{routine.message}."
            )
        if routine.kind == "interval":
            if has_skill:
                return (
                    f"Pronto! A cada {routine.interval_minutes} minutos vou executar "
                    f"a habilidade “{routine.message}”."
                )
            return (
                f"Pronto! A cada {routine.interval_minutes} minutos vou te lembrar de "
                f"{routine.message}."
            )
        if has_skill:
            return (
                f"Pronto! Quando você disser “{routine.trigger}”, vou executar a "
                f"habilidade “{routine.message}”."
            )
        return (
            f"Pronto! Quando você disser “{routine.trigger}”, eu vou: "
            f"{routine.message}."
        )

    def trigger(self, text: str) -> list[Routine]:
        folded = _fold(text)
        if not folded:
            return []
        matches = [
            item
            for item in self.store.all()
            if item.enabled
            and item.kind == "phrase"
            and item.trigger
            and _fold(item.trigger) in folded
        ]
        return sorted(matches, key=lambda item: len(item.trigger), reverse=True)

    def due(self, now: float | None = None) -> list[Routine]:
        current = time.time() if now is None else now
        items = [
            item
            for item in self.store.all()
            if item.enabled
            and item.kind in ("reminder", "daily", "interval")
            and item.next_run is not None
            and item.next_run <= current
        ]
        return sorted(items, key=lambda item: item.next_run or 0)

    def mark_run(self, routine: Routine, now: float | None = None) -> Routine:
        current = time.time() if now is None else now
        routine.last_run = current
        if routine.kind == "reminder":
            routine.enabled = False
            routine.next_run = None
        elif routine.kind == "daily":
            routine.next_run = _next_daily(
                routine.at, routine.weekdays, datetime.fromtimestamp(current)
            )
        elif routine.kind == "interval":
            routine.next_run = current + routine.interval_minutes * 60
        else:
            routine.next_run = None
        return self.store.update(routine)

    def set_enabled(self, routine_id: str, enabled: bool) -> Routine | None:
        routine = self.store.get(routine_id)
        if routine is None:
            return None
        routine.enabled = bool(enabled)
        if routine.enabled and routine.kind != "phrase":
            routine.next_run = _next_for(routine)
        return self.store.update(routine)

    def delete(self, routine_id: str) -> bool:
        return self.store.delete(routine_id)

    async def run(
        self,
        routine: Routine,
        registry: ToolRegistry,
        ctx: ToolContext,
        runner: Any = None,
        skill_executor: Any = None,
        skill_service: Any = None,
    ) -> RoutineRun:
        if not routine.steps:
            return RoutineRun(reply=routine.message or routine.name)
        lines: list[str] = []
        results: list[Any] = []
        for step in routine.steps:
            if not isinstance(step, dict):
                continue
            if step.get("skill"):
                skill_id = str(step.get("skill") or "")
                if skill_executor is None or skill_service is None:
                    lines.append(f"Habilidade {skill_id}: indisponível.")
                    continue
                skill = skill_service.get(skill_id)
                if skill is None or not skill.enabled:
                    lines.append(f"Habilidade “{skill_id}” não encontrada ou pausada.")
                    continue
                execution = await skill_executor.run(
                    skill, dict(step.get("inputs") or {}), ctx
                )
                if execution.status == "pending":
                    skill_service.record_run(
                        skill,
                        ok=False,
                        status="confirmation_required",
                        summary="Precisa de confirmação manual.",
                        version=execution.version,
                    )
                    return RoutineRun(
                        reply=(
                            f"A rotina “{routine.name}” precisa de confirmação para "
                            f"executar a habilidade “{skill.name}”. Execute pelo chat "
                            "ou pelo painel Habilidades."
                        ),
                        needs_confirmation=True,
                    )
                skill_service.record_run(
                    skill,
                    ok=execution.status == "completed",
                    status=execution.status,
                    summary=execution.output or execution.error or execution.context,
                    version=execution.version,
                )
                results.append(execution)
                if execution.status == "error":
                    lines.append(
                        f"Habilidade {skill.name} falhou: "
                        + (execution.error or execution.context or "erro")
                    )
                else:
                    lines.append(
                        f"Habilidade {skill.name}: "
                        + (execution.output or execution.context)
                    )
                continue
            name = str(step.get("tool") or "")
            args = step.get("args") or {}
            if runner is not None:
                run = await runner.execute(name, args, ctx, source="routine")
                if run.pending is not None:
                    return RoutineRun(
                        reply=(
                            f"A rotina “{routine.name}” tem uma ação que precisa de "
                            "confirmação. Peça essa ação diretamente no chat."
                        ),
                        needs_confirmation=True,
                    )
                result = run.result
            else:
                tool = registry.get(name)
                if tool is not None and tool.requires_confirmation:
                    return RoutineRun(
                        reply=(
                            f"A rotina “{routine.name}” precisa de confirmação manual."
                        ),
                        needs_confirmation=True,
                    )
                result = await registry.execute(name, args, ctx)
            if result is None:
                continue
            results.append(result)
            lines.append(f"Ferramenta {name}: {result.summary}")
        reply = "\n".join(lines) if lines else routine.message or routine.name
        return RoutineRun(reply=reply, context="\n\n".join(lines), steps=results)
