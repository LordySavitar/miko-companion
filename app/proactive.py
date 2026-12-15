"""Proatividade opt-in da Miko: retomada de assuntos em aberto e check-ins leves.

O estado (quantos envios hoje, último envio) fica em `data/proactive.json`, fora
do git. Nada é enviado se a opção estiver desligada, dentro do horário silencioso
ou acima do limite diário.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import DATA_DIR, Settings
from .memory import Memory


def _parse_hhmm(value: str, fallback: tuple[int, int]) -> tuple[int, int]:
    try:
        hour, minute = (int(part) for part in str(value).split(":", 1))
    except (ValueError, TypeError):
        return fallback
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour, minute
    return fallback


class ProactiveService:
    def __init__(self, settings: Settings, path: Path | None = None) -> None:
        self.settings = settings
        self.path = path or DATA_DIR / "proactive.json"
        self._lock = threading.RLock()
        self._state: dict[str, Any] | None = None

    # ------------------------------------------------------------------ estado

    def _load(self) -> dict[str, Any]:
        if self._state is not None:
            return self._state
        state: dict[str, Any] = {
            "date": "",
            "count": 0,
            "last_sent": 0.0,
            "last_note_id": None,
        }
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    state.update(raw)
        except (OSError, json.JSONDecodeError):
            pass
        self._state = state
        return state

    def _save(self) -> None:
        with self._lock:
            state = self._load()
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                staging = self.path.with_suffix(self.path.suffix + ".tmp")
                staging.write_text(
                    json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                staging.replace(self.path)
            except OSError:
                pass

    @staticmethod
    def _day(now: datetime) -> str:
        return now.strftime("%Y-%m-%d")

    def _today_count(self, now: datetime) -> int:
        state = self._load()
        if state.get("date") != self._day(now):
            state["date"] = self._day(now)
            state["count"] = 0
        return int(state.get("count") or 0)

    # ------------------------------------------------------------------ regras

    @staticmethod
    def in_quiet_hours(now: datetime, start: str, end: str) -> bool:
        start_t = _parse_hhmm(start, (22, 0))
        end_t = _parse_hhmm(end, (8, 0))
        if start_t == end_t:
            return False
        current = (now.hour, now.minute)
        if start_t < end_t:
            return start_t <= current < end_t
        return current >= start_t or current < end_t

    def allowed(self, now: datetime | None = None) -> bool:
        cfg = self.settings.proactive
        if not cfg.enabled:
            return False
        now = now or datetime.now()
        if self.in_quiet_hours(now, cfg.quiet_start, cfg.quiet_end):
            return False
        if self._today_count(now) >= max(1, int(cfg.max_per_day)):
            return False
        state = self._load()
        last_sent = float(state.get("last_sent") or 0.0)
        min_gap = max(0, int(cfg.min_gap_hours)) * 3600
        return not (last_sent and now.timestamp() - last_sent < min_gap)

    def compose(
        self, memory: Memory, now: datetime | None = None
    ) -> tuple[str, int | None] | None:
        """Escolhe o que dizer; retorna (texto, id da nota) ou None."""
        cfg = self.settings.proactive
        now = now or datetime.now()
        state = self._load()
        if cfg.open_loop_followup:
            loops = memory.open_loops(limit=5)
            if loops:
                chosen = next(
                    (item for item in loops if item["id"] != state.get("last_note_id")),
                    loops[0],
                )
                content = str(chosen["content"]).strip().rstrip(".!?")
                text = f"Oi! Lembrei daquele assunto: {content}. Como foi?"
                return text, int(chosen["id"])
        if cfg.level == "media":
            hour = now.hour
            if hour < 12:
                text = "Oi! Bom dia. Como você está hoje?"
            elif hour < 18:
                text = "Oi! Como tá o seu dia?"
            else:
                text = "Oi! Como foi o seu dia?"
            return text, None
        return None

    def record_sent(
        self, now: datetime | None = None, note_id: int | None = None
    ) -> None:
        with self._lock:
            now = now or datetime.now()
            state = self._load()
            state["date"] = self._day(now)
            state["count"] = self._today_count(now) + 1
            state["last_sent"] = now.timestamp()
            if note_id is not None:
                state["last_note_id"] = int(note_id)
            self._save()

    def describe(self, now: datetime | None = None) -> dict[str, Any]:
        cfg = self.settings.proactive
        now = now or datetime.now()
        state = self._load()
        return {
            "enabled": bool(cfg.enabled),
            "level": cfg.level,
            "quiet_start": cfg.quiet_start,
            "quiet_end": cfg.quiet_end,
            "max_per_day": int(cfg.max_per_day),
            "min_gap_hours": int(cfg.min_gap_hours),
            "open_loop_followup": bool(cfg.open_loop_followup),
            "today_count": self._today_count(now),
            "last_sent": float(state.get("last_sent") or 0.0),
            "allowed_now": self.allowed(now),
        }
