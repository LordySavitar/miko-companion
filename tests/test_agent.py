import asyncio
import json
from typing import Any

from app.agent import (
    Agent,
    PlanStep,
    StepResult,
    ToolPlanner,
    is_follow_up,
    resolve_follow_up,
)
from app.agent.planner import _parse_plan_data
from app.config import Settings
from app.tools import Tool, ToolContext, ToolPreview, ToolRegistry, ToolResult


class FakeLLM:
    def __init__(self, plan: dict[str, Any] | None = None, data: dict[str, Any] | None = None):
        self.plan_result = plan or {"calls": [], "content": ""}
        self.json_result = data
        self.fail_plan = False
        self.calls: list[Any] = []

    async def plan(self, messages, tools, usage=None):
        self.calls.append(("plan", messages, tools))
        if self.fail_plan:
            raise RuntimeError("tools indisponíveis")
        return self.plan_result

    async def complete_json(self, messages, usage=None, schema=None):
        self.calls.append(("json", messages, schema))
        return self.json_result


async def _fake_handler(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    return ToolResult(True, "ok: " + str(args.get("q") or ""))


def _registry() -> ToolRegistry:
    return ToolRegistry(
        [
            Tool(
                name="fake_tool",
                description="Ferramenta de teste.",
                parameters={
                    "type": "object",
                    "properties": {"q": {"type": "string"}},
                    "required": ["q"],
                },
                permissions=("read",),
                handler=_fake_handler,
            )
        ]
    )


def _ctx(allowed: list[str] | None = None) -> ToolContext:
    settings = Settings()
    settings.agent.allowed_permissions = allowed or ["read", "memory", "time", "routines"]
    return ToolContext(settings, None, None)


def test_parse_plan_shapes():
    parsed = _parse_plan_data(
        {"steps": [{"tool": "fake_tool", "args": {"q": "x"}, "reason": "teste"}]}
    )
    assert parsed is not None
    assert parsed.steps[0].tool == "fake_tool"
    assert parsed.steps[0].args == {"q": "x"}

    single = _parse_plan_data({"tool": "fake_tool", "args": {"q": "y"}})
    assert single is not None and single.steps[0].tool == "fake_tool"

    reply = _parse_plan_data({"reply": "Qual pasta?"})
    assert reply is not None and reply.reply == "Qual pasta?"
    assert _parse_plan_data({"nada": True}) is None


def test_planner_uses_native_calls():
    llm = FakeLLM(
        plan={
            "calls": [{"name": "fake_tool", "args": {"q": "x"}}],
            "content": "",
            "usage": {"prompt": 3, "completion": 1},
        }
    )
    planner = ToolPlanner(llm, _registry(), Settings())
    result = asyncio.run(planner.plan("faça algo", _ctx()))
    assert result.source == "native"
    assert result.steps[0].tool == "fake_tool"
    assert result.usage["prompt"] == 3


def test_planner_repairs_malformed_json_content():
    llm = FakeLLM(
        plan={
            "calls": [],
            "content": '{"steps": [{"tool": "fake_tool", "args": {"q": "x"}}]}',
            "usage": {},
        }
    )
    planner = ToolPlanner(llm, _registry(), Settings())
    result = asyncio.run(planner.plan("faça algo", _ctx()))
    assert result.source == "native"
    assert result.steps[0].tool == "fake_tool"


def test_planner_falls_back_to_json():
    llm = FakeLLM(data={"steps": [{"tool": "fake_tool", "args": {"q": "json"}}]})
    llm.fail_plan = True
    planner = ToolPlanner(llm, _registry(), Settings())
    result = asyncio.run(planner.plan("faça algo", _ctx()))
    assert result.source == "json"
    assert result.steps[0].args["q"] == "json"


def test_planner_discards_unknown_tool():
    llm = FakeLLM(data={"steps": [{"tool": "nao_existe", "args": {}}]})
    llm.fail_plan = True
    planner = ToolPlanner(llm, _registry(), Settings())
    result = asyncio.run(planner.plan("faça algo", _ctx()))
    assert result.steps == []


def test_planner_discards_forbidden_tool():
    llm = FakeLLM(data={"steps": [{"tool": "fake_tool", "args": {"q": "x"}}]})
    llm.fail_plan = True
    planner = ToolPlanner(llm, _registry(), Settings())
    result = asyncio.run(planner.plan("faça algo", _ctx(["time"])))
    assert result.steps == []


def test_agent_runs_tools_and_formats_context():
    llm = FakeLLM(
        plan={
            "calls": [{"name": "fake_tool", "args": {"q": "x"}}],
            "content": "",
            "usage": {},
        }
    )
    agent = Agent(llm, _registry(), Settings())
    result = asyncio.run(agent.run("liste algo", _ctx()))
    assert result.used_tools is True
    assert result.steps[0].ok is True
    assert "ok: x" in result.context
    assert result.reply == ""


def test_agent_should_plan():
    llm = FakeLLM()
    agent = Agent(llm, _registry(), Settings())
    assert agent.should_plan("liste meus arquivos da pasta") is True
    assert agent.should_plan("quais arquivos eu tenho?") is True
    assert agent.should_plan("oi, tudo bem?") is False
    assert agent.should_plan("bom dia") is False
    assert agent.should_plan("leia", follow_up=True) is True
    assert agent.should_plan("leia") is False


def test_follow_up_detection():
    offer = "Sim, tem um arquivo chamado NOTA.txt na pasta. Quer que eu leia o conteúdo dele?"
    assert is_follow_up("Sim", offer, has_tool_context=True) is True
    assert is_follow_up("Leia", offer, has_tool_context=True) is True
    assert is_follow_up("pode ler", offer, has_tool_context=False) is True
    assert is_follow_up("Sim", "Quer que eu te conte uma piada?", False) is False
    assert is_follow_up("Qual a capital da França?", offer, True) is False


def test_follow_up_resolver_reads_single_file():
    offer = "Sim, tem um arquivo chamado NOTA.txt na pasta. Quer que eu leia o conteúdo dele?"
    context = "Ferramenta files_list (ok):\nPasta: .\n- 📄 NOTA.txt (text, 12 B)"
    steps = resolve_follow_up("Leia", offer, context, [])
    assert steps == [PlanStep("files_read", {"path": "NOTA.txt"})]

    step = StepResult(
        tool="files_list",
        args={},
        ok=True,
        summary="Pasta: .",
        data={"entries": [{"name": "NOTA.txt", "path": "NOTA.txt", "is_dir": False}]},
    )
    steps = resolve_follow_up("Sim", offer, "", [step])
    assert steps == [PlanStep("files_read", {"path": "NOTA.txt"})]
    assert resolve_follow_up("Sim", "Quer que eu te conte uma piada?", "", []) is None


def test_follow_up_resolver_does_not_guess_between_files():
    offer = "Tem dois arquivos: A.txt e B.txt. Quer que eu leia?"
    context = "Pasta: .\n- 📄 A.txt\n- 📄 B.txt"
    assert resolve_follow_up("Sim", offer, context, []) is None


def test_planner_receives_history_and_tool_context():
    llm = FakeLLM(data={"steps": []})
    llm.fail_plan = True
    planner = ToolPlanner(llm, _registry(), Settings())
    offer = "Quer que eu leia o conteúdo de NOTA.txt?"
    asyncio.run(
        planner.plan(
            "Leia",
            _ctx(),
            history=[{"role": "assistant", "content": offer}],
            tool_context="Pasta: .\n- 📄 NOTA.txt (text, 12 B)",
        )
    )
    messages = llm.calls[0][1]
    joined = json.dumps(messages, ensure_ascii=False)
    assert "Quer que eu leia" in joined
    assert "Resultado da última ferramenta" in joined
    assert "NOTA.txt" in joined


async def _read_handler(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    return ToolResult(True, "conteúdo de " + str(args.get("path")))


def _read_registry() -> ToolRegistry:
    return ToolRegistry(
        [
            Tool(
                name="files_read",
                description="Lê um arquivo.",
                parameters={
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
                permissions=("read",),
                handler=_read_handler,
            )
        ]
    )


def test_agent_follow_up_uses_deterministic_read():
    llm = FakeLLM()
    agent = Agent(llm, _read_registry(), Settings())
    offer = "Sim, tem um arquivo chamado NOTA.txt na pasta. Quer que eu leia o conteúdo dele?"
    result = asyncio.run(
        agent.run("Sim", _ctx(), follow_up=True, last_assistant=offer)
    )
    assert result.steps[0].tool == "files_read"
    assert "NOTA.txt" in result.context
    assert llm.calls == []


async def _write_handler(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    return ToolResult(True, "gravei " + str(args.get("path")))


def _write_registry() -> ToolRegistry:
    return ToolRegistry(
        [
            Tool(
                name="files_write",
                description="Escreve um arquivo.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["path", "content"],
                },
                permissions=("write",),
                handler=_write_handler,
                requires_confirmation=True,
                preview=lambda args, ctx: ToolPreview(
                    "Salvar arquivo", "Criar " + str(args.get("path")), diff="+ conteúdo"
                ),
            )
        ]
    )


def test_agent_returns_pending_for_confirmation():
    llm = FakeLLM(
        plan={
            "calls": [
                {
                    "name": "files_write",
                    "args": {"path": "resumo.txt", "content": "oi"},
                }
            ],
            "content": "",
            "usage": {},
        }
    )
    agent = Agent(llm, _write_registry(), Settings())
    ctx = _ctx(["read", "write", "memory", "time", "routines"])
    result = asyncio.run(agent.run("crie o arquivo resumo.txt com oi", ctx))
    assert result.pending is not None
    assert result.remaining and result.remaining[0].tool == "files_write"
    assert result.steps == []
    assert result.pending.preview.diff == "+ conteúdo"


def test_agent_denies_write_without_permission():
    llm = FakeLLM(
        plan={
            "calls": [
                {
                    "name": "files_write",
                    "args": {"path": "resumo.txt", "content": "oi"},
                }
            ],
            "content": "",
            "usage": {},
        }
    )
    agent = Agent(llm, _write_registry(), Settings())
    ctx = _ctx(["read", "memory", "time", "routines"])
    result = asyncio.run(agent.run("crie o arquivo resumo.txt com oi", ctx))
    assert result.pending is None
    assert result.steps == []
    assert result.planned is False
