import asyncio

from app.config import Settings
from app.learning import Learning
from app.tools import ToolContext, build_registry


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
