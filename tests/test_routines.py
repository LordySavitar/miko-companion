import time
from datetime import datetime

from fastapi.testclient import TestClient

from app import main
from app.config import Settings
from app.routines import RoutineService, RoutineStore


def _service(tmp_path):
    return RoutineService(RoutineStore(tmp_path / "routines.json"), Settings())


def test_parse_reminder(tmp_path):
    service = _service(tmp_path)
    parsed = service.parse("me lembre amanhã às 8h de tomar água")
    assert parsed is not None
    assert parsed.kind == "reminder"
    assert parsed.message == "tomar água"
    when = datetime.fromisoformat(parsed.at)
    assert when.hour == 8 and when.minute == 0
    assert when.date() > datetime.now().date()


def test_parse_reminder_time_first(tmp_path):
    service = _service(tmp_path)
    parsed = service.parse("me lembre às 15h de beber água")
    assert parsed is not None
    assert parsed.kind == "reminder"
    assert parsed.message == "beber água"
    assert datetime.fromisoformat(parsed.at).hour == 15


def test_parse_daily(tmp_path):
    service = _service(tmp_path)
    parsed = service.parse("todos os dias às 7h me lembre de beber água")
    assert parsed is not None
    assert parsed.kind == "daily"
    assert parsed.at == "07:00"
    assert parsed.message == "beber água"


def test_parse_interval(tmp_path):
    service = _service(tmp_path)
    parsed = service.parse("a cada 30 minutos me lembre de alongar")
    assert parsed is not None
    assert parsed.kind == "interval"
    assert parsed.interval_minutes == 30
    assert parsed.message == "alongar"


def test_parse_relative_reminder_variants(tmp_path):
    service = _service(tmp_path)
    for text in (
        "me lembre daqui a 10 minutos de beber água",
        "daqui a 10 minutos me lembre de beber água",
        "me lembre de beber água daqui a 10 minutos",
    ):
        parsed = service.parse(text)
        assert parsed is not None, text
        assert parsed.kind == "reminder", text
        assert parsed.message == "beber água", text


def test_reminder_without_time_looks_like_reminder(tmp_path):
    service = _service(tmp_path)
    assert service.parse("me lembre de beber água") is None
    assert service.looks_like_reminder("me lembre de beber água") is True
    assert service.looks_like_reminder("boa noite") is False


def test_parse_phrase(tmp_path):
    service = _service(tmp_path)
    parsed = service.parse(
        "quando eu disser 'modo trabalho', faça liste meus arquivos"
    )
    assert parsed is not None
    assert parsed.kind == "phrase"
    assert parsed.trigger == "modo trabalho"
    assert parsed.action == "liste meus arquivos"


def test_parse_skill_schedule(tmp_path):
    service = _service(tmp_path)
    daily = service.parse(
        "todos os dias às 8h execute a habilidade resumo do dia"
    )
    assert daily is not None
    assert daily.kind == "daily"
    assert daily.at == "08:00"
    assert daily.message == "resumo do dia"
    assert daily.skill_ref == "resumo do dia"

    interval = service.parse("a cada 30 minutos rode a habilidade resumo do dia")
    assert interval is not None
    assert interval.kind == "interval"
    assert interval.interval_minutes == 30
    assert interval.skill_ref == "resumo do dia"

    reminder = service.parse("todos os dias às 8h me lembre de beber água")
    assert reminder is not None
    assert reminder.skill_ref == ""
    assert reminder.message == "beber água"


def test_create_persist_and_delete(tmp_path):
    service = _service(tmp_path)
    routine, reply = service.create("me lembre amanhã às 8h de tomar água")
    assert routine is not None
    assert "tomar água" in reply
    assert service.all()[0].id == routine.id

    reloaded = RoutineService(RoutineStore(tmp_path / "routines.json"))
    assert len(reloaded.all()) == 1
    assert reloaded.all()[0].message == "tomar água"
    assert service.delete(routine.id) is True
    assert service.all() == []


def test_due_and_mark_run(tmp_path):
    service = _service(tmp_path)
    parsed = service.parse("daqui a 5 minutos me lembre de beber água")
    routine = service.add_parsed(parsed)
    assert service.due(now=time.time()) == []
    due = service.due(now=time.time() + 301)
    assert [item.id for item in due] == [routine.id]
    service.mark_run(routine, now=time.time() + 301)
    assert routine.enabled is False
    assert service.due(now=time.time() + 400) == []


def test_daily_reschedules(tmp_path):
    service = _service(tmp_path)
    parsed = service.parse("todos os dias às 7h me lembre de beber água")
    routine = service.add_parsed(parsed)
    first = routine.next_run
    assert first is not None
    service.mark_run(routine, now=first)
    assert routine.next_run is not None
    assert routine.next_run > first


def test_trigger_ignores_accents_and_case(tmp_path):
    service = _service(tmp_path)
    parsed = service.parse("quando eu disser 'modo trabalho', faça liste os arquivos")
    routine = service.add_parsed(parsed)
    matched = service.trigger("MODO TRABALHO agora")
    assert [item.id for item in matched] == [routine.id]
    assert service.trigger("modo descanso") == []


def test_toggle_routine(tmp_path):
    service = _service(tmp_path)
    routine, _ = service.create("a cada 10 minutos me lembre de alongar")
    paused = service.set_enabled(routine.id, False)
    assert paused is not None and paused.enabled is False
    active = service.set_enabled(routine.id, True)
    assert active is not None and active.enabled is True


def test_routine_api(tmp_path):
    with TestClient(main.app) as client:
        created = client.post(
            "/api/routines",
            json={"text": "me lembre amanhã às 8h de tomar água"},
        )
        assert created.status_code == 200, created.text
        item = created.json()["item"]
        assert item["kind"] == "reminder"

        listing = client.get("/api/routines")
        assert listing.status_code == 200
        assert any(entry["id"] == item["id"] for entry in listing.json()["items"])

        toggled = client.post(
            f"/api/routines/{item['id']}/toggle", json={"enabled": False}
        )
        assert toggled.status_code == 200
        assert toggled.json()["item"]["enabled"] is False

        deleted = client.delete(f"/api/routines/{item['id']}")
        assert deleted.status_code == 200
