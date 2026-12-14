import asyncio

from app.backups import BackupStore
from app.config import Settings
from app.home import HomeService
from app.home import Registry as HomeRegistry
from app.learning import Learning
from app.tools import (
    ToolContext,
    ToolPolicy,
    ToolRunner,
    build_registry,
)


def _settings(tmp_path):
    settings = Settings()
    settings.files.roots = [str(tmp_path / "workspace")]
    settings.agent.allowed_permissions = ["read", "memory", "time", "routines"]
    return settings


def _workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "nota.txt").write_text("Uma linha sobre café.\n", encoding="utf-8")
    (workspace / "sub").mkdir()
    return workspace


def test_registry_lists_and_schemas():
    registry = build_registry()
    names = registry.names()
    assert "files_list" in names
    assert "files_read" in names
    assert "memory_recall" in names
    schemas = registry.schemas()
    assert schemas and schemas[0]["type"] == "function"
    described = registry.describe()
    assert any(item["name"] == "files_list" for item in described)


def test_files_tools(tmp_path):
    _workspace(tmp_path)
    settings = _settings(tmp_path)
    learning = Learning(tmp_path / "learning.db")
    ctx = ToolContext(settings, None, learning)
    registry = build_registry()

    listed = asyncio.run(registry.execute("files_list", {}, ctx))
    assert listed.ok
    assert "nota.txt" in listed.summary

    read = asyncio.run(registry.execute("files_read", {"path": "nota.txt"}, ctx))
    assert read.ok
    assert "café" in read.summary

    searched = asyncio.run(
        registry.execute("files_search", {"query": "café"}, ctx)
    )
    assert searched.ok
    assert "nota.txt" in searched.summary


def test_memory_tools(tmp_path):
    settings = _settings(tmp_path)
    learning = Learning(tmp_path / "learning.db")
    ctx = ToolContext(settings, None, learning)
    registry = build_registry()

    saved = asyncio.run(
        registry.execute("memory_remember", {"content": "Gosta de café"}, ctx)
    )
    assert saved.ok
    recalled = asyncio.run(
        registry.execute("memory_recall", {"query": "café"}, ctx)
    )
    assert recalled.ok
    assert "café" in recalled.summary


def test_time_tool(tmp_path):
    settings = _settings(tmp_path)
    ctx = ToolContext(settings, None, Learning(tmp_path / "learning.db"))
    result = asyncio.run(build_registry().execute("time_now", {}, ctx))
    assert result.ok
    assert "Hoje é" in result.summary


def test_unknown_and_invalid_arguments(tmp_path):
    settings = _settings(tmp_path)
    ctx = ToolContext(settings, None, Learning(tmp_path / "learning.db"))
    registry = build_registry()

    unknown = asyncio.run(registry.execute("nao_existe", {}, ctx))
    assert not unknown.ok
    assert unknown.error == "unknown_tool"

    missing = asyncio.run(registry.execute("files_read", {}, ctx))
    assert not missing.ok
    assert missing.error == "invalid_arguments"


def test_permission_denied(tmp_path):
    settings = _settings(tmp_path)
    settings.agent.allowed_permissions = ["time"]
    ctx = ToolContext(settings, None, Learning(tmp_path / "learning.db"))
    result = asyncio.run(build_registry().execute("files_list", {}, ctx))
    assert not result.ok
    assert result.error == "permission_denied"


def test_files_write_confirm_backup_and_restore(tmp_path):
    workspace = _workspace(tmp_path)
    settings = _settings(tmp_path)
    settings.agent.allowed_permissions = ["read", "write", "memory", "time", "routines"]
    backups = BackupStore(tmp_path / "backups")
    ctx = ToolContext(
        settings,
        None,
        Learning(tmp_path / "learning.db"),
        backups=backups,
    )
    registry = build_registry()
    runner = ToolRunner(registry, ToolPolicy(settings), backups=backups)

    pending = asyncio.run(
        runner.execute("files_write", {"path": "novo.txt", "content": "oi"}, ctx)
    )
    assert pending.pending is not None
    assert not (workspace / "novo.txt").exists()

    created = asyncio.run(
        runner.execute(
            "files_write",
            {"path": "novo.txt", "content": "oi"},
            ctx,
            confirmed=True,
        )
    )
    assert created.result is not None and created.result.ok
    assert (workspace / "novo.txt").read_text(encoding="utf-8") == "oi"

    again = asyncio.run(
        registry.execute(
            "files_write",
            {"path": "novo.txt", "content": "x", "mode": "create"},
            ctx,
        )
    )
    assert not again.ok

    overwritten = asyncio.run(
        registry.execute(
            "files_write",
            {"path": "novo.txt", "content": "novo", "mode": "overwrite"},
            ctx,
        )
    )
    assert overwritten.ok
    backup_id = overwritten.data["backup_id"]
    assert backup_id
    assert (workspace / "novo.txt").read_text(encoding="utf-8") == "novo"
    backups.restore(backup_id, allowed_root=workspace)
    assert (workspace / "novo.txt").read_text(encoding="utf-8") == "oi"


def test_files_write_restricted_to_workspace(tmp_path):
    workspace = _workspace(tmp_path)
    other = tmp_path / "outra"
    other.mkdir()
    settings = _settings(tmp_path)
    settings.files.roots = [str(workspace), str(other)]
    settings.agent.allowed_permissions = ["read", "write", "memory", "time", "routines"]
    ctx = ToolContext(settings, None, Learning(tmp_path / "learning.db"))
    result = asyncio.run(
        build_registry().execute(
            "files_write",
            {"path": str(other / "fora.txt"), "content": "x"},
            ctx,
        )
    )
    assert not result.ok
    assert result.error == "file_error"
    assert not (other / "fora.txt").exists()


def test_files_delete_moves_to_trash(tmp_path):
    workspace = _workspace(tmp_path)
    settings = _settings(tmp_path)
    settings.agent.allowed_permissions = ["read", "write", "memory", "time", "routines"]
    ctx = ToolContext(settings, None, Learning(tmp_path / "learning.db"))
    result = asyncio.run(
        build_registry().execute("files_delete", {"path": "nota.txt"}, ctx)
    )
    assert result.ok
    assert not (workspace / "nota.txt").exists()
    assert (workspace / ".trash").is_dir()
    assert result.data["trash"]


class FakeHomeAdapter:
    def __init__(self) -> None:
        self.states: dict[str, dict] = {}

    async def status(self, device) -> dict:
        return dict(self.states.get(device.id, {}))

    async def execute(self, device, action: str, value=None) -> None:
        state = self.states.setdefault(device.id, {"online": True})
        if action == "on":
            state["on"] = True
        elif action == "off":
            state["on"] = False
        elif action == "lock":
            state["locked"] = True


def _home(tmp_path):
    service = HomeService(
        Settings(),
        registry=HomeRegistry(tmp_path / "home.db"),
        adapter=FakeHomeAdapter(),
    )
    light = service.registry.add_device(
        name="Luz da sala", room="Sala", kind="light", adapter="fake"
    )
    service.adapter.states[light.id] = {"online": True, "on": False}
    lock = service.registry.add_device(
        name="Porta da frente", room="Entrada", kind="lock", adapter="fake"
    )
    service.adapter.states[lock.id] = {"online": True, "locked": True}
    return service


def test_home_tools(tmp_path):
    home = _home(tmp_path)
    settings = _settings(tmp_path)
    settings.agent.allowed_permissions = ["read", "home", "memory", "time", "routines"]
    ctx = ToolContext(settings, None, Learning(tmp_path / "learning.db"), home=home)
    registry = build_registry()
    runner = ToolRunner(registry, ToolPolicy(settings))

    status = asyncio.run(registry.execute("home_status", {}, ctx))
    assert status.ok
    assert "Luz da sala" in status.summary

    pending = asyncio.run(
        runner.execute(
            "home_control",
            {"device": "luz da sala", "action": "on"},
            ctx,
        )
    )
    assert pending.pending is not None
    light_id = next(iter(home.adapter.states))
    assert not home.adapter.states[light_id]["on"]

    on = asyncio.run(
        runner.execute(
            "home_control",
            {"device": "luz da sala", "action": "on"},
            ctx,
            confirmed=True,
        )
    )
    assert on.result is not None and on.result.ok
    light_id = next(iter(home.adapter.states))
    assert home.adapter.states[light_id]["on"] is True

    critical = asyncio.run(
        runner.execute(
            "home_control",
            {"device": "porta da frente", "action": "unlock"},
            ctx,
        )
    )
    assert critical.pending is not None
    assert critical.pending.preview.details["critical"] is True


def test_home_tools_permission_denied(tmp_path):
    home = _home(tmp_path)
    settings = _settings(tmp_path)
    ctx = ToolContext(settings, None, Learning(tmp_path / "learning.db"), home=home)
    result = asyncio.run(build_registry().execute("home_status", {}, ctx))
    assert not result.ok
    assert result.error == "permission_denied"
