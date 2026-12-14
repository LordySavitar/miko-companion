"""Política de permissões e confirmação de ferramentas."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from .base import Tool, ToolContext, ToolPreview


@dataclass
class ToolDecision:
    action: str  # allow | deny | confirm
    reason: str = ""
    permissions: tuple[str, ...] = ()


@dataclass
class ToolRequest:
    id: str
    tool: str
    args: dict[str, Any]
    summary: str
    permissions: tuple[str, ...]
    preview: ToolPreview
    metadata: dict[str, Any] = field(default_factory=dict)


class ToolPolicy:
    def __init__(self, settings: Any) -> None:
        self.settings = settings

    def permissions_ok(self, tool: Tool, ctx: ToolContext | None = None) -> bool:
        config = ctx.settings if ctx is not None else self.settings
        allowed = set(config.agent.allowed_permissions or [])
        if "all" in allowed:
            return True
        return set(tool.permissions).issubset(allowed)

    def check(
        self, tool: Tool, args: dict[str, Any], ctx: ToolContext, *, confirmed: bool = False
    ) -> ToolDecision:
        if not self.permissions_ok(tool, ctx):
            return ToolDecision(
                "deny",
                f"A ferramenta '{tool.name}' não está liberada nas configurações.",
                tuple(tool.permissions),
            )
        if tool.requires_confirmation and not confirmed:
            return ToolDecision(
                "confirm",
                "Essa ação precisa da sua confirmação.",
                tuple(tool.permissions),
            )
        return ToolDecision("allow", "", tuple(tool.permissions))

    @staticmethod
    def preview(tool: Tool, args: dict[str, Any], ctx: ToolContext) -> ToolPreview:
        if tool.preview is None:
            return ToolPreview(
                title=tool.name,
                summary=f"Executar {tool.name}",
                details={"args": args},
            )
        try:
            return tool.preview(args, ctx)
        except Exception as exc:  # noqa: BLE001 - preview não pode derrubar o pedido
            return ToolPreview(
                title=tool.name,
                summary=f"Executar {tool.name} (prévia indisponível: {exc})",
                details={"args": args},
            )

    def request(self, tool: Tool, args: dict[str, Any], ctx: ToolContext) -> ToolRequest:
        preview = self.preview(tool, args, ctx)
        return ToolRequest(
            id=uuid.uuid4().hex[:12],
            tool=tool.name,
            args=dict(args),
            summary=preview.summary,
            permissions=tuple(tool.permissions),
            preview=preview,
        )
