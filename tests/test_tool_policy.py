import asyncio

from app.audit import ToolAudit, redact_args
from app.backups import BackupStore
from app.config import Settings
from app.tools import (
    Tool,
    ToolContext,
    ToolPolicy,
    ToolPreview,
    ToolRegistry,
    ToolResult,
    ToolRunner,
)


def _registry(requires_confirmation: bool = False, permissions=("read",)) -> ToolRegistry:
    async def handler(args, ctx):
        return ToolResult(True, "feito")

    return ToolRegistry(
        [
            Tool(
                name="fake_tool",
                description="Teste.",
                parameters={
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
                permissions=tuple(permissions),
                handler=handler,
                requires_confirmation=requires_confirmation,
                preview=lambda args, ctx: ToolPreview(
                    title="Fake", summary="Resumo de " + str(args.get("path"))
                ),
            )
        ]
    )


def _ctx(allowed=None) -> ToolContext:
    settings = Settings()
    settings.agent.allowed_permissions = allowed or ["read", "memory", "time", "routines"]
    return ToolContext(settings, None, None)


def test_policy_allow_deny_confirm():
    registry = _registry(permissions=("read",))
    tool = registry.get("fake_tool")
    policy = ToolPolicy(Settings())
    ctx = _ctx()
    assert policy.check(tool, {"path": "a"}, ctx).action == "allow"

    ctx_denied = _ctx(["time"])
    assert policy.check(tool, {"path": "a"}, ctx_denied).action == "deny"

    confirm_registry = _registry(requires_confirmation=True, permissions=("write",))
    confirm_tool = confirm_registry.get("fake_tool")
    ctx_write = _ctx(["write"])
    assert policy.check(confirm_tool, {"path": "a"}, ctx_write).action == "confirm"
    assert (
        policy.check(confirm_tool, {"path": "a"}, ctx_write, confirmed=True).action
        == "allow"
    )


def test_policy_preview_fallback():
    async def handler(args, ctx):
        return ToolResult(True, "ok")

    tool = Tool(
        name="sem_preview",
        description="Teste.",
        parameters={"type": "object", "properties": {}},
        permissions=("read",),
        handler=handler,
    )
    preview = ToolPolicy.preview(tool, {"x": 1}, _ctx())
    assert "sem_preview" in preview.summary


def test_runner_pending_does_not_execute(tmp_path):
    registry = _registry(requires_confirmation=True, permissions=("write",))
    settings = Settings()
    settings.agent.allowed_permissions = ["write", "read"]
    audit = ToolAudit(tmp_path / "audit.db")
    runner = ToolRunner(registry, ToolPolicy(settings), audit)
    ctx = ToolContext(settings, None, None)
    run = asyncio.run(runner.execute("fake_tool", {"path": "a"}, ctx))
    assert run.pending is not None
    assert run.result is None
    assert run.pending.summary == "Resumo de a"
    entries = audit.list()
    assert entries[0]["decision"] == "pending"


def test_runner_confirmed_executes_and_audits(tmp_path):
    registry = _registry(requires_confirmation=True, permissions=("write",))
    settings = Settings()
    settings.agent.allowed_permissions = ["write", "read"]
    audit = ToolAudit(tmp_path / "audit.db")
    runner = ToolRunner(registry, ToolPolicy(settings), audit)
    ctx = ToolContext(settings, None, None)
    run = asyncio.run(
        runner.execute("fake_tool", {"path": "a"}, ctx, confirmed=True)
    )
    assert run.result is not None and run.result.ok
    assert run.audit_id is not None
    entries = audit.list()
    assert entries[0]["decision"] == "confirmed"
    assert entries[0]["ok"] is True


def test_runner_denied_and_unknown(tmp_path):
    registry = _registry(permissions=("write",))
    settings = Settings()
    settings.agent.allowed_permissions = ["read"]
    audit = ToolAudit(tmp_path / "audit.db")
    runner = ToolRunner(registry, ToolPolicy(settings), audit)
    ctx = ToolContext(settings, None, None)
    denied = asyncio.run(runner.execute("fake_tool", {"path": "a"}, ctx))
    assert denied.result is not None and denied.result.error == "permission_denied"
    unknown = asyncio.run(runner.execute("nao_existe", {}, ctx))
    assert unknown.result is not None and unknown.result.error == "unknown_tool"
    decisions = [item["decision"] for item in audit.list()]
    assert decisions == ["denied", "denied"]


def test_audit_redacts_content(tmp_path):
    audit = ToolAudit(tmp_path / "audit.db")
    audit.log(
        tool="files_write",
        args={"path": "a.txt", "content": "segredo grande"},
        decision="allowed",
        ok=True,
        summary="Salvei a.txt",
    )
    item = audit.list()[0]
    assert item["args"]["path"] == "a.txt"
    assert "content" not in item["args"]
    assert item["args"]["content_len"] == len("segredo grande")
    redacted = redact_args("files_write", {"content": "x", "token": "abc"})
    assert "x" not in str(redacted)
    assert redacted["content_len"] == 1


def test_audit_prune(tmp_path):
    audit = ToolAudit(tmp_path / "audit.db")
    for index in range(15):
        audit.log(tool="t", args={"i": index}, decision="allowed", ok=True)
    audit.prune(keep=10)
    assert len(audit.list(limit=100)) == 10


def test_backup_store_save_restore_and_guard(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "nota.txt"
    target.write_text("antigo", encoding="utf-8")
    store = BackupStore(tmp_path / "backups", max_items=2)
    meta = store.save(target, label="nota.txt")
    assert meta["id"]
    target.write_text("novo", encoding="utf-8")
    restored = store.restore(meta["id"], allowed_root=workspace)
    assert restored["ok"] is True
    assert target.read_text(encoding="utf-8") == "antigo"

    outside = tmp_path / "fora.txt"
    outside.write_text("fora", encoding="utf-8")
    meta2 = store.save(outside, label="fora.txt")
    try:
        store.restore(meta2["id"], allowed_root=workspace)
        raise AssertionError("deveria recusar fora do workspace")
    except PermissionError:
        pass

    try:
        store.restore("../nada", allowed_root=workspace)
        raise AssertionError("deveria recusar id inválido")
    except ValueError:
        pass

    for index in range(4):
        extra = workspace / f"f{index}.txt"
        extra.write_text("x", encoding="utf-8")
        store.save(extra, label=extra.name)
    assert len(store.list(limit=10)) == 2


def test_save_agent_permissions(monkeypatch, tmp_path):
    import json

    from app import config as config_module

    settings_file = tmp_path / "settings.json"
    settings_file.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(config_module, "SETTINGS_FILE", settings_file)
    settings = Settings()
    cleaned = settings.save_agent_permissions(["read", "write", "bogus", "write"])
    assert cleaned == ["read", "write"]
    data = json.loads(settings_file.read_text(encoding="utf-8"))
    assert data["agent"]["allowed_permissions"] == ["read", "write"]


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)


def test_connection_confirm_tool_allow_and_deny(monkeypatch, tmp_path):
    import time

    from app import main
    from app.agent import PlanStep
    from app.main import Connection, PendingRun
    from app.tools import ToolRequest, ToolResult

    executed: list[str] = []

    async def handler(args, ctx):
        executed.append(str(args.get("path")))
        return ToolResult(True, "gravei " + str(args.get("path")))

    tool = Tool(
        name="fake_write",
        description="Teste.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        permissions=("write",),
        handler=handler,
        requires_confirmation=True,
        preview=lambda args, ctx: ToolPreview("Salvar", "Criar " + str(args.get("path"))),
    )
    settings = Settings()
    settings.agent.allowed_permissions = ["write", "read"]
    audit = ToolAudit(tmp_path / "audit.db")
    runner = ToolRunner(ToolRegistry([tool]), ToolPolicy(settings), audit)
    monkeypatch.setattr(main, "tool_runner", runner)
    monkeypatch.setattr(main.settings.offline, "force_local", False)
    monkeypatch.setattr(
        main.settings.agent,
        "allowed_permissions",
        ["read", "write", "memory", "time", "routines"],
    )

    conn = Connection(_FakeWS(), "sess-confirm")
    request = ToolRequest(
        id="abc123",
        tool="fake_write",
        args={"path": "a.txt"},
        summary="Criar a.txt",
        permissions=("write",),
        preview=ToolPreview("Salvar", "Criar a.txt"),
    )
    pending = PendingRun(
        id="abc123",
        request=request,
        steps=[PlanStep("fake_write", {"path": "a.txt"})],
        original_text="crie a.txt",
        user_text="crie a.txt",
        user_id=1,
        created_at=time.time(),
        expires_at=time.time() + 60,
    )
    calls: dict = {}

    async def fake_turn(*args, **kwargs):
        calls["args"] = args
        calls["kwargs"] = kwargs

    monkeypatch.setattr(conn, "_turn", fake_turn)

    conn.pending_run = pending

    async def allow_scenario():
        await conn.confirm_tool({"id": "abc123", "allow": True})
        await asyncio.sleep(0.02)

    asyncio.run(allow_scenario())
    assert executed == ["a.txt"]
    assert calls["kwargs"]["skip_routing"] is True
    assert calls["kwargs"]["add_user_turn"] is False
    assert "gravei a.txt" in calls["kwargs"]["tool_context_override"]
    assert any(item["type"] == "tools" for item in conn.ws.sent)

    executed.clear()
    calls.clear()
    conn.pending_run = PendingRun(
        id="def456",
        request=request,
        steps=[PlanStep("fake_write", {"path": "b.txt"})],
        original_text="crie b.txt",
        user_text="crie b.txt",
        user_id=2,
        created_at=time.time(),
        expires_at=time.time() + 60,
    )
    asyncio.run(conn.confirm_tool({"id": "def456", "allow": False}))
    assert executed == []
    assert calls == {}
    assert any("cancelada" in str(item.get("message", "")) for item in conn.ws.sent)
