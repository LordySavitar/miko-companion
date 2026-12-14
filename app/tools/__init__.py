"""Ferramentas locais e registro compartilhado."""

from __future__ import annotations

from .base import Tool, ToolContext, ToolError, ToolPreview, ToolRegistry, ToolResult
from .builtin import builtin_tools
from .policy import ToolDecision, ToolPolicy, ToolRequest
from .runner import ToolRun, ToolRunner


def build_registry() -> ToolRegistry:
    return ToolRegistry(builtin_tools())


__all__ = [
    "Tool",
    "ToolContext",
    "ToolDecision",
    "ToolError",
    "ToolPolicy",
    "ToolPreview",
    "ToolRegistry",
    "ToolRequest",
    "ToolResult",
    "ToolRun",
    "ToolRunner",
    "build_registry",
]
