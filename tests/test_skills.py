import asyncio

import pytest
from fastapi.testclient import TestClient

from app import main
from app.audit import ToolAudit
from app.backups import BackupStore
from app.config import Settings
from app.memory import Memory
from app.skills import SkillExecutor, SkillService, SkillStore
from app.skills.template import TemplateError, resolve
from app.skills.validate import coerce_inputs
from app.tools import ToolContext, ToolPolicy, ToolRunner, build_registry


def _env(tmp_path, allowed=None):
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    (workspace / "NOTA.txt").write_text("conteudo de teste", encoding="utf-8")
    settings = Settings()
    settings.files.roots = [str(workspace)]
    settings.agent.allowed_permissions = allowed or [
        "read",
        "write",
        "memory",
        "time",
        "routines",
    ]
    settings.skills.enabled = True
    registry = build_registry()
    backups = BackupStore(tmp_path / "backups")
    audit = ToolAudit(tmp_path / "audit.db")
    runner = ToolRunner(registry, ToolPolicy(settings), audit, backups)
    executor = SkillExecutor(registry, runner, settings)
    store = SkillStore(tmp_path / "skills")
    service = SkillService(store, settings, registry)
    ctx = ToolContext(settings, None, None, backups=backups)
    return settings, workspace, registry, runner, executor, store, service, ctx


def _time_skill(**extra):
    data = {
        "name": "Que horas",
        "description": "Mostra a hora.",
        "trigger": {"type": "manual", "phrases": []},
        "inputs": [],
        "steps": [{"id": "hora", "tool": "time_now", "args": {}}],
        "output": "{{steps.hora.summary}}",
        "confirm": "on_risk",
    }
    data.update(extra)
    return data


def _write_skill():
    return {
        "name": "Salvar resumo",
        "trigger": {"type": "manual", "phrases": []},
        "inputs": [],
        "steps": [
            {"id": "ler", "tool": "files_read", "args": {"path": "NOTA.txt"}},
            {
                "id": "gravar",
                "tool": "files_write",
                "args": {
                    "path": "resumo.txt",
                    "mode": "overwrite",
                    "content": "{{steps.ler.data.text}}",
                },
            },
        ],
        "output": "{{steps.gravar.summary}}",
        "confirm": "on_risk",
    }


def test_service_crud_versions_restore_duplicate_delete(tmp_path):
    *_, service, _ = _env(tmp_path)
    skill, result = service.create(_time_skill())
    assert skill is not None and result.ok
    assert skill.version == 1
    assert skill.permissions == ["time"]

    updated, result = service.update(skill.id, _time_skill(name="Hora certa"))
    assert updated is not None and result.ok
    assert updated.version == 2
    assert updated.name == "Hora certa"

    versions = service.versions(skill.id)
    assert [item["version"] for item in versions] == [2, 1]
    restored = service.restore(skill.id, 1)
    assert restored is not None
    assert restored.version == 3
    assert restored.name == "Que horas"

    copy = service.duplicate(skill.id)
    assert copy is not None and copy.id != skill.id
    assert copy.enabled is False
    assert "(cópia)" in copy.name

    toggled = service.set_enabled(skill.id, False)
    assert toggled is not None and toggled.enabled is False
    assert service.delete(skill.id) is True
    assert service.get(skill.id) is None
    assert list((tmp_path / "skills" / ".trash").iterdir())


def test_validation_errors_and_warnings(tmp_path):
    *_, service, _ = _env(tmp_path)
    bad = {
        "name": "",
        "trigger": {"type": "phrase", "phrases": []},
        "steps": [
            {"id": "a", "tool": "nao_existe", "args": {}},
            {"id": "a", "tool": "files_read", "args": {}},
            {
                "id": "b",
                "tool": "time_now",
                "args": {"x": "{{inputs.nao}}"},
            },
        ],
        "permissions": ["time"],
    }
    _, result = service.validate_data(bad)
    joined = " ".join(result.errors).lower()
    assert "tipo de gatilho" in joined or "gatilho por frase" in joined
    assert "ferramenta desconhecida" in joined
    assert "passo duplicado" in joined
    assert "faltou o argumento 'path'" in joined
    assert "entrada inexistente" in joined

    missing_perm = _time_skill(
        steps=[{"id": "ler", "tool": "files_read", "args": {"path": "NOTA.txt"}}],
        permissions=["time"],
    )
    _, result = service.validate_data(missing_perm)
    assert any("permissões não declaradas" in item for item in result.errors)

    blocked = _write_skill()
    _, workspace, _, _, executor, _, service2, ctx2 = _env(
        tmp_path, allowed=["read", "memory", "time", "routines"]
    )
    skill, _ = service2.create(blocked)
    assert skill is not None
    plan = executor.plan(skill, {}, ctx2)
    assert not plan.executable
    assert any("Permissão bloqueada" in item for item in plan.errors)
    execution = asyncio.run(executor.run(skill, {}, ctx2))
    assert execution.status == "error"
    assert not (workspace / "resumo.txt").exists()


def test_coerce_inputs_and_template(tmp_path):
    *_, service, _ = _env(tmp_path)
    data = _time_skill(
        inputs=[
            {"name": "texto", "type": "string", "required": True},
            {"name": "n", "type": "integer"},
            {"name": "ok", "type": "boolean"},
            {"name": "modo", "type": "choice", "options": ["a", "b"]},
        ]
    )
    skill, result = service.validate_data(data)
    assert result.ok
    values, errors = coerce_inputs(
        skill, {"texto": "oi", "n": "3", "ok": "sim", "modo": "b"}
    )
    assert errors == []
    assert values == {"texto": "oi", "n": 3, "ok": True, "modo": "b"}
    _, errors = coerce_inputs(skill, {"n": "x", "modo": "c"})
    assert any("obrigatória" in item for item in errors)
    assert any("inteiro" in item for item in errors)
    assert any("uma de" in item for item in errors)

    context = {
        "inputs": {"nome": "Ana", "numero": 4},
        "steps": {"ler": {"summary": "li", "ok": True, "error": "", "data": {"text": "abc"}}},
    }
    assert resolve("{{inputs.nome}}", context) == "Ana"
    assert resolve("{{inputs.numero}}", context) == 4
    assert resolve("Oi {{inputs.nome}}", context) == "Oi Ana"
    assert resolve("{{steps.ler.data.text}}", context) == "abc"
    with pytest.raises(TemplateError):
        resolve("{{inputs.faltando}}", context)


def test_dry_run_and_readonly_execution(tmp_path):
    *_, executor, _, service, ctx = _env(tmp_path)
    data = {
        "name": "Ler nota",
        "trigger": {"type": "manual"},
        "steps": [{"id": "ler", "tool": "files_read", "args": {"path": "NOTA.txt"}}],
        "output": "{{steps.ler.summary}}",
    }
    skill, result = service.create(data)
    assert skill is not None and result.ok
    plan = executor.plan(skill, {}, ctx)
    assert plan.executable and not plan.needs_confirmation
    assert plan.steps[0]["args"]["path"] == "NOTA.txt"
    execution = asyncio.run(executor.run(skill, {}, ctx))
    assert execution.status == "completed"
    assert execution.steps[0].ok is True
    assert "conteudo de teste" in execution.output
    assert "Habilidade" in execution.context


def test_write_skill_pending_then_confirmed(tmp_path):
    *_, executor, _, service, ctx = _env(tmp_path)
    workspace = tmp_path / "workspace"
    (workspace / "resumo.txt").write_text("antigo", encoding="utf-8")
    skill, result = service.create(_write_skill())
    assert skill is not None and result.ok
    assert set(skill.permissions) == {"read", "write"}

    pending = asyncio.run(executor.run(skill, {}, ctx))
    assert pending.status == "pending"
    assert [step.id for step in pending.completed] == ["ler"]
    assert [step.id for step in pending.pending_steps] == ["gravar"]
    assert pending.previews and "conteudo de teste" in pending.previews[0].diff
    assert "antigo" in pending.previews[0].diff
    assert (workspace / "resumo.txt").read_text(encoding="utf-8") == "antigo"

    done = asyncio.run(
        executor.run(skill, {}, ctx, completed=pending.completed, confirmed=True)
    )
    assert done.status == "completed"
    assert (workspace / "resumo.txt").read_text(encoding="utf-8") == "conteudo de teste"
    assert done.steps[-1].data["backup_id"]


def test_denied_skill_does_not_write(tmp_path):
    *_, executor, _, service, ctx = _env(tmp_path)
    workspace = tmp_path / "workspace"
    skill, _ = service.create(_write_skill())
    pending = asyncio.run(executor.run(skill, {}, ctx))
    assert pending.status == "pending"
    assert not (workspace / "resumo.txt").exists()


def test_failure_stops_and_when_skips(tmp_path):
    *_, executor, _, service, ctx = _env(tmp_path)
    failing = {
        "name": "Falha",
        "trigger": {"type": "manual"},
        "steps": [
            {"id": "ler", "tool": "files_read", "args": {"path": "nao_existe.txt"}},
            {"id": "hora", "tool": "time_now", "args": {}},
        ],
    }
    skill, _ = service.create(failing)
    execution = asyncio.run(executor.run(skill, {}, ctx))
    assert execution.status == "error"
    assert [step.id for step in execution.steps] == ["ler"]

    continuing = dict(failing)
    continuing["name"] = "Continua"
    continuing["steps"] = [
        {
            "id": "ler",
            "tool": "files_read",
            "args": {"path": "nao_existe.txt"},
            "continue_on_error": True,
        },
        {"id": "hora", "tool": "time_now", "args": {}},
    ]
    skill2, _ = service.create(continuing)
    execution2 = asyncio.run(executor.run(skill2, {}, ctx))
    assert execution2.status == "completed"
    assert [step.id for step in execution2.steps] == ["ler", "hora"]
    assert execution2.steps[0].ok is False
    assert execution2.steps[1].ok is True

    conditional = {
        "name": "Condicional",
        "trigger": {"type": "manual"},
        "inputs": [{"name": "fazer", "type": "boolean", "required": False}],
        "steps": [
            {
                "id": "hora",
                "tool": "time_now",
                "args": {},
                "when": {"input": "fazer", "equals": True},
            }
        ],
    }
    skill3, _ = service.create(conditional)
    execution3 = asyncio.run(executor.run(skill3, {"fazer": False}, ctx))
    assert execution3.status == "completed"
    assert execution3.steps[0].skipped is True


def test_trigger_phrase_and_migration(tmp_path):
    *_, service, _ = _env(tmp_path)
    phrase_skill = {
        "name": "Resumo do dia",
        "trigger": {"type": "phrase", "phrases": ["resumo do dia"]},
        "steps": [{"id": "hora", "tool": "time_now", "args": {}}],
    }
    skill, _ = service.create(phrase_skill)
    assert service.trigger("quero o RESUMO DO DIA agora").id == skill.id
    assert service.trigger("outra coisa") is None

    routines = main.RoutineService(
        main.RoutineStore(tmp_path / "routines.json"), main.settings
    )
    parsed = routines.parse(
        "quando eu disser 'modo trabalho', faça liste os arquivos"
    )
    parsed.steps = [{"tool": "files_list", "args": {}}]
    routine = routines.add_parsed(parsed)
    reminder, _ = routines.create("me lembre amanhã às 8h de tomar água")
    migrated = service.migrate_phrase_routines(routines)
    assert migrated
    assert service.trigger("modo trabalho") is not None
    remaining = routines.all()
    assert all(item.kind != "phrase" for item in remaining)
    assert any(item.id == reminder.id for item in remaining)
    assert not any(item.id == routine.id for item in remaining)
    assert (tmp_path / "routines.json.pre-skills.bak").exists()


def test_skills_api(tmp_path):
    with TestClient(main.app) as client:
        validate = client.post(
            "/api/skills/validate",
            json={"definition": _time_skill(), "inputs": {}},
        )
        assert validate.status_code == 200, validate.text
        body = validate.json()
        assert body["ok"] is True
        assert body["plan"]["executable"] is True

        created = client.post("/api/skills", json={"definition": _time_skill()})
        assert created.status_code == 200, created.text
        item = created.json()["item"]
        skill_id = item["id"]

        listing = client.get("/api/skills")
        assert any(entry["id"] == skill_id for entry in listing.json()["items"])

        dry = client.post(f"/api/skills/{skill_id}/dry-run", json={"inputs": {}})
        assert dry.status_code == 200 and dry.json()["ok"] is True

        updated = client.put(
            f"/api/skills/{skill_id}",
            json={"definition": _time_skill(name="Hora atualizada")},
        )
        assert updated.status_code == 200
        assert updated.json()["item"]["version"] == 2

        versions = client.get(f"/api/skills/{skill_id}/versions")
        assert len(versions.json()["items"]) == 2
        restored = client.post(f"/api/skills/{skill_id}/versions/1/restore")
        assert restored.status_code == 200
        assert restored.json()["item"]["version"] == 3

        toggled = client.post(
            f"/api/skills/{skill_id}/toggle", json={"enabled": False}
        )
        assert toggled.status_code == 200
        assert toggled.json()["item"]["enabled"] is False

        duplicated = client.post(f"/api/skills/{skill_id}/duplicate")
        assert duplicated.status_code == 200
        assert duplicated.json()["item"]["id"] != skill_id

        deleted = client.delete(f"/api/skills/{skill_id}")
        assert deleted.status_code == 200


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)


def test_connection_run_skill_with_confirmation(monkeypatch, tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "NOTA.txt").write_text("texto real", encoding="utf-8")
    monkeypatch.setattr(main.settings.files, "roots", [str(workspace)])
    monkeypatch.setattr(
        main.settings.agent,
        "allowed_permissions",
        ["read", "write", "memory", "time", "routines"],
    )
    monkeypatch.setattr(main.settings.offline, "force_local", False)
    monkeypatch.setattr(main, "memory", Memory(tmp_path / "memory.db"))
    skill, _ = main.skill_service.create(_write_skill())
    assert skill is not None

    conn = main.Connection(_FakeWS(), "sess-skill")
    calls: dict = {}

    async def fake_turn(*args, **kwargs):
        calls["args"] = args
        calls["kwargs"] = kwargs

    monkeypatch.setattr(conn, "_turn", fake_turn)

    async def scenario():
        await conn.run_skill(skill.id, {})
        assert conn.pending_run is not None
        assert conn.pending_run.kind == "skill"
        assert not (workspace / "resumo.txt").exists()
        await conn.confirm_tool(
            {"id": conn.pending_run.id, "allow": True}
        )
        await asyncio.sleep(0.05)

    asyncio.run(scenario())
    assert (workspace / "resumo.txt").read_text(encoding="utf-8") == "texto real"
    assert calls["kwargs"]["skip_routing"] is True
    assert "Habilidade" in calls["kwargs"]["tool_context_override"]
    assert any(item["type"] == "tool_confirm" for item in conn.ws.sent)
    assert any(item["type"] == "tools" for item in conn.ws.sent)
