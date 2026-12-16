"""Registro de ferramentas da Miko.

Uma ferramenta é uma função assíncrona com nome, descrição, schema JSON,
permissões e um resultado curto. O planejador usa o schema para escolher a
ferramenta; o registro valida nome, argumentos obrigatórios e permissões antes
de executar.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from ..config import Settings


@dataclass
class ToolContext:
    """Dependências que as ferramentas podem usar."""

    settings: Settings
    memory: Any
    learning: Any
    session: str = "default"
    home: Any = None
    backups: Any = None
    alexa: Any = None
    gaming: Any = None


@dataclass
class ToolPreview:
    title: str
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    diff: str = ""


@dataclass
class ToolResult:
    ok: bool
    summary: str
    data: Any = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "summary": self.summary,
            "data": self.data,
            "error": self.error,
        }


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    permissions: tuple[str, ...]
    handler: Callable[[dict[str, Any], ToolContext], Awaitable[ToolResult]]
    requires_confirmation: bool = False
    preview: Callable[[dict[str, Any], ToolContext], ToolPreview] | None = None
    read_only: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class ToolError(RuntimeError):
    """Erro amigável de ferramenta (argumento inválido, permissão etc.)."""


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        for tool in tools or []:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        if not tool.name or not tool.description:
            raise ValueError("ferramenta sem nome ou descrição")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def list(self) -> list[Tool]:
        return sorted(self._tools.values(), key=lambda item: item.name)

    def names(self) -> list[str]:
        return [tool.name for tool in self.list()]

    def schemas(self) -> list[dict[str, Any]]:
        """Formato de tools do OpenAI/Ollama."""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in self.list()
        ]

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "permissions": list(tool.permissions),
                "requires_confirmation": tool.requires_confirmation,
                "parameters": tool.parameters,
            }
            for tool in self.list()
        ]

    def allowed(self, tool: Tool, ctx: ToolContext) -> bool:
        allowed = set(ctx.settings.agent.allowed_permissions or [])
        if "all" in allowed:
            return True
        return set(tool.permissions).issubset(allowed)

    @staticmethod
    def _validate_arguments(tool: Tool, args: dict[str, Any]) -> str | None:
        if not isinstance(args, dict):
            return "Os argumentos da ferramenta precisam ser um objeto JSON."
        schema = tool.parameters or {}
        required = schema.get("required") or []
        missing = [key for key in required if key not in args]
        if missing:
            return "Faltou: " + ", ".join(str(key) for key in missing)
        properties = schema.get("properties") or {}
        for key, value in args.items():
            spec = properties.get(key) or {}
            expected = spec.get("type")
            if expected == "string" and not isinstance(value, str):
                return f"O argumento '{key}' precisa ser texto."
            if expected == "integer" and not isinstance(value, int):
                return f"O argumento '{key}' precisa ser um número inteiro."
            if expected == "boolean" and not isinstance(value, bool):
                return f"O argumento '{key}' precisa ser verdadeiro/falso."
        return None

    async def execute(
        self, name: str, args: dict[str, Any] | None, ctx: ToolContext
    ) -> ToolResult:
        tool = self.get(name)
        if tool is None:
            return ToolResult(
                False,
                f"Ferramenta desconhecida: {name}",
                error="unknown_tool",
            )
        if not self.allowed(tool, ctx):
            return ToolResult(
                False,
                f"A ferramenta '{name}' não está liberada nas configurações.",
                error="permission_denied",
            )
        problem = self._validate_arguments(tool, args or {})
        if problem:
            return ToolResult(False, problem, error="invalid_arguments")
        try:
            return await tool.handler(args or {}, ctx)
        except Exception as exc:  # noqa: BLE001 - falha de ferramenta vira resultado
            return ToolResult(
                False,
                f"Não consegui executar {name}: {exc}",
                error=str(exc),
            )
