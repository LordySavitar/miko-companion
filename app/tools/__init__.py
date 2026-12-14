"""Ferramentas locais e registro compartilhado."""

from __future__ import annotations

from .base import Tool, ToolContext, ToolError, ToolRegistry, ToolResult
from .builtin import builtin_tools


def build_registry() -> ToolRegistry:
    return ToolRegistry(builtin_tools())


__all__ = [
    "Tool",
    "ToolContext",
    "ToolError",
    "ToolRegistry",
    "ToolResult",
    "build_registry",
]
