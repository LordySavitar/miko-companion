"""Execução de ferramentas com política, confirmação e auditoria."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from ..audit import ToolAudit
from ..backups import BackupStore
from .base import ToolContext, ToolRegistry, ToolResult
from .policy import ToolPolicy, ToolRequest


@dataclass
class ToolRun:
    result: ToolResult | None = None
    pending: ToolRequest | None = None
    audit_id: int | None = None


class ToolRunner:
    def __init__(
        self,
        registry: ToolRegistry,
        policy: ToolPolicy,
        audit: ToolAudit | None = None,
        backups: BackupStore | None = None,
    ) -> None:
        self.registry = registry
        self.policy = policy
        self.audit = audit
        self.backups = backups

    def _log(self, **kwargs: Any) -> int | None:
        if self.audit is None:
            return None
        try:
            return self.audit.log(**kwargs)
        except Exception:  # noqa: BLE001 - auditoria não derruba a ferramenta
            return None

    async def execute(
        self,
        name: str,
        args: dict[str, Any] | None,
        ctx: ToolContext,
        *,
        confirmed: bool = False,
        source: str = "agent",
    ) -> ToolRun:
        clean_args = dict(args or {})
        tool = self.registry.get(name)
        if tool is None:
            reason = f"Ferramenta desconhecida: {name}"
            audit_id = self._log(
                tool=name,
                args=clean_args,
                session=ctx.session,
                source=source,
                summary=reason,
                decision="denied",
                ok=False,
                error="unknown_tool",
            )
            return ToolRun(
                result=ToolResult(False, reason, error="unknown_tool"),
                audit_id=audit_id,
            )

        decision = self.policy.check(tool, clean_args, ctx, confirmed=confirmed)
        if decision.action == "deny":
            audit_id = self._log(
                tool=name,
                args=clean_args,
                session=ctx.session,
                source=source,
                summary=decision.reason,
                permissions=decision.permissions,
                decision="denied",
                ok=False,
                error="permission_denied",
            )
            return ToolRun(
                result=ToolResult(False, decision.reason, error="permission_denied"),
                audit_id=audit_id,
            )

        if decision.action == "confirm":
            request = self.policy.request(tool, clean_args, ctx)
            audit_id = self._log(
                tool=name,
                args=clean_args,
                session=ctx.session,
                source=source,
                summary=request.summary,
                permissions=request.permissions,
                decision="pending",
                ok=False,
            )
            return ToolRun(pending=request, audit_id=audit_id)

        started = time.perf_counter()
        result = await self.registry.execute(name, clean_args, ctx)
        duration_ms = int((time.perf_counter() - started) * 1000)
        backup_id = None
        trash_path = None
        if isinstance(result.data, dict):
            backup_id = result.data.get("backup_id")
            trash_path = result.data.get("trash")
        audit_id = self._log(
            tool=name,
            args=clean_args,
            session=ctx.session,
            source=source,
            summary=result.summary,
            permissions=decision.permissions,
            decision="confirmed" if confirmed else "allowed",
            ok=result.ok,
            error=result.error,
            duration_ms=duration_ms,
            backup_id=backup_id,
            trash_path=trash_path,
        )
        return ToolRun(result=result, audit_id=audit_id)
