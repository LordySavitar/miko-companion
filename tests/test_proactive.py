import json
from datetime import datetime

from fastapi.testclient import TestClient

from app import config as config_module
from app import main
from app.config import Settings
from app.memory import Memory
from app.proactive import ProactiveService


def _service(tmp_path, **overrides):
    settings = Settings()
    settings.proactive.enabled = True
    settings.proactive.min_gap_hours = 6
    for key, value in overrides.items():
        setattr(settings.proactive, key, value)
    return settings, ProactiveService(settings, tmp_path / "proactive.json")


def test_quiet_hours_handles_day_and_overnight():
    assert ProactiveService.in_quiet_hours(datetime(2026, 1, 1, 23, 0), "22:00", "08:00")
    assert ProactiveService.in_quiet_hours(datetime(2026, 1, 1, 7, 59), "22:00", "08:00")
    assert not ProactiveService.in_quiet_hours(datetime(2026, 1, 1, 12, 0), "22:00", "08:00")
    assert ProactiveService.in_quiet_hours(datetime(2026, 1, 1, 13, 0), "12:00", "14:00")
    assert not ProactiveService.in_quiet_hours(datetime(2026, 1, 1, 15, 0), "12:00", "14:00")
    assert not ProactiveService.in_quiet_hours(datetime(2026, 1, 1, 12, 0), "12:00", "12:00")


def test_opt_in_limits_and_persistence(tmp_path):
    settings, service = _service(tmp_path, max_per_day=2)
    now = datetime(2026, 1, 1, 10, 0)
    assert service.allowed(now) is True
    service.record_sent(now, note_id=None)
    assert service.allowed(now) is False  # intervalo mínimo
    assert service.allowed(datetime(2026, 1, 1, 16, 1)) is True
    service.record_sent(datetime(2026, 1, 1, 16, 1), note_id=None)
    assert service.allowed(datetime(2026, 1, 1, 23, 0)) is False  # limite diário
    assert service.allowed(datetime(2026, 1, 2, 10, 0)) is True  # novo dia

    reloaded = ProactiveService(settings, tmp_path / "proactive.json")
    described = reloaded.describe(datetime(2026, 1, 1, 18, 0))
    assert described["today_count"] == 2
    assert described["last_sent"] > 0

    settings.proactive.enabled = False
    assert service.allowed(datetime(2026, 1, 2, 10, 0)) is False
    settings.proactive.enabled = True
    settings.proactive.quiet_start = "09:00"
    settings.proactive.quiet_end = "11:00"
    settings.proactive.max_per_day = 5
    assert service.allowed(datetime(2026, 1, 2, 10, 0)) is False  # silêncio


def test_compose_prefers_open_loops_and_avoids_repeat(tmp_path):
    settings, service = _service(tmp_path, level="media")
    memory = Memory(tmp_path / "memory.db")
    now = datetime(2026, 1, 1, 10, 0)

    # nível médio sem notas ainda faz um check-in
    first = service.compose(memory, now)
    assert first is not None and first[1] is None
    assert "Oi!" in first[0]

    loop1 = memory.add_note("como foi a reunião", kind="open_loop")
    loop2 = memory.add_note("entrevista de sexta", kind="open_loop")
    picked = service.compose(memory, now)
    assert picked is not None
    assert picked[1] == loop2["id"]
    assert "entrevista de sexta" in picked[0]
    service.record_sent(now, picked[1])
    next_pick = service.compose(memory, now)
    assert next_pick is not None and next_pick[1] == loop1["id"]

    settings.proactive.level = "leve"
    settings.proactive.open_loop_followup = False
    assert service.compose(memory, now) is None


def test_proactive_tick_delivers_open_loop_and_skips_busy(monkeypatch, tmp_path):
    import asyncio

    settings = Settings()
    settings.proactive.enabled = True
    settings.proactive.quiet_start = "00:00"
    settings.proactive.quiet_end = "00:00"
    memory = Memory(tmp_path / "memory.db")
    loop = memory.add_note("como foi a entrevista", kind="open_loop")
    service = ProactiveService(settings, tmp_path / "proactive.json")

    class Conn:
        def __init__(self, busy=False):
            self.task = None
            self.pending_run = None
            self.pending_inputs = None
            self.busy = busy
            self.sent = []

        async def notify(self, text, label=""):
            self.sent.append((text, label))

        def is_busy(self):
            if self.busy:
                class PendingTask:
                    def done(self):
                        return False

                self.task = PendingTask()
            return self.busy

    monkeypatch.setattr(main, "settings", settings)
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setattr(main, "proactive_service", service)
    now = datetime(2026, 1, 1, 10, 0)

    busy = Conn(busy=True)
    busy.is_busy()
    monkeypatch.setattr(main, "CONNECTIONS", {busy})
    assert asyncio.run(main._proactive_tick(now)) is False
    assert busy.sent == []

    conn = Conn()
    monkeypatch.setattr(main, "CONNECTIONS", {conn})
    assert asyncio.run(main._proactive_tick(now)) is True
    assert len(conn.sent) == 1
    assert "entrevista" in conn.sent[0][0]
    assert service.describe(now)["today_count"] == 1
    assert service.describe(now)["last_sent"] == now.timestamp()
    assert loop is not None and loop["id"] == service._load()["last_note_id"]


def test_save_proactive_persists(monkeypatch, tmp_path):
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(
        json.dumps({"tts": {"backend": "kokoro"}, "llm": {"model": "teste"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config_module, "SETTINGS_FILE", settings_file)
    settings = Settings()

    settings.save_proactive(
        enabled=True,
        level="media",
        quiet_start="23:30",
        quiet_end="07:15",
        max_per_day=99,
        open_loop_followup=False,
    )

    data = json.loads(settings_file.read_text(encoding="utf-8"))
    assert data["proactive"]["enabled"] is True
    assert data["proactive"]["level"] == "media"
    assert data["proactive"]["quiet_start"] == "23:30"
    assert data["proactive"]["quiet_end"] == "07:15"
    assert data["proactive"]["max_per_day"] == 10
    assert data["proactive"]["open_loop_followup"] is False
    assert data["tts"]["backend"] == "kokoro"
    assert data["llm"]["model"] == "teste"
    settings.save_proactive(quiet_start="invalido")
    assert settings.proactive.quiet_start == "23:30"


def test_proactive_api(monkeypatch):
    saved = {}
    monkeypatch.setattr(main.settings.proactive, "enabled", False)
    monkeypatch.setattr(main.settings.proactive, "level", "leve")
    monkeypatch.setattr(main.settings.proactive, "quiet_start", "22:00")
    monkeypatch.setattr(main.settings.proactive, "quiet_end", "08:00")
    monkeypatch.setattr(main.settings.proactive, "max_per_day", 2)
    monkeypatch.setattr(main.settings.proactive, "open_loop_followup", True)

    def fake_save(**kwargs):
        saved.update(kwargs)
        main.settings.proactive.enabled = bool(kwargs.get("enabled"))
        main.settings.proactive.level = kwargs.get("level") or "leve"
        main.settings.proactive.max_per_day = kwargs.get("max_per_day") or 2

    monkeypatch.setattr(main.settings, "save_proactive", fake_save)
    with TestClient(main.app) as client:
        response = client.post(
            "/api/proactive",
            json={
                "enabled": True,
                "level": "media",
                "quiet_start": "23:00",
                "quiet_end": "07:00",
                "max_per_day": 3,
                "open_loop_followup": True,
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["ok"] is True
        assert body["proactive"]["enabled"] is True
        assert body["proactive"]["max_per_day"] == 3
        assert saved["level"] == "media"
        cfg = client.get("/api/config").json()
        assert cfg["proactive"]["enabled"] is True
