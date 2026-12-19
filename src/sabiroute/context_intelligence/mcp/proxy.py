"""Opt-in integration hook for ``security.tool_firewall_proxy.ToolCallProxy``.

The existing proxy decides allow/deny, audits, then forwards. This module
wraps it — it does not modify it — so a deployment can opt in, per route and
owner-approved (``McpOptimizerSettings.enabled`` plus
``proxy_enabled``), to response projection after a successful call:

    proxy = ToolCallProxy(...)                       # unchanged
    projected = ProjectedToolCallProxy(proxy, optimizer)   # opt-in wrapper
    decision, result = projected.call("atlas", "search", {...})

Default off: with ``settings.enabled`` or ``settings.proxy_enabled`` false
the wrapper returns ``proxy.call(...)`` exactly as the proxy produced it.
Refusals are never projected or cached; the wrapper only touches the result
of an allowed call, and never changes the decision.
"""

from __future__ import annotations

from typing import Any

from .projection import ResponseProjectionPolicy
from .service import McpContextOptimizer

__all__ = ["ProjectedToolCallProxy", "attach_projection"]


class ProjectedToolCallProxy:
    """Thin opt-in wrapper around a ``ToolCallProxy``-shaped object."""

    def __init__(
        self,
        proxy: Any,
        optimizer: McpContextOptimizer,
        *,
        policies: dict[tuple[str, str], ResponseProjectionPolicy] | None = None,
    ) -> None:
        self._proxy = proxy
        self._optimizer = optimizer
        self._policies = policies or {}

    @property
    def active(self) -> bool:
        settings = self._optimizer.settings
        return bool(settings.enabled and settings.proxy_enabled)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._proxy, name)

    def call(self, server: str, tool: str, arguments: Any = None) -> tuple[Any, Any]:
        decision, result = self._proxy.call(server, tool, arguments)
        if not self.active or result is None:
            return decision, result
        allowed = getattr(decision, "allowed", False)
        if not allowed:
            return decision, result
        outcome = self._optimizer.project_tool_response(
            server, tool, result, policy=self._policies.get((server, tool))
        )
        if not outcome.applied:
            return decision, result
        return decision, {"content": outcome.content, "metadata": outcome.metadata}


def attach_projection(
    proxy: Any,
    optimizer: McpContextOptimizer,
    *,
    policies: dict[tuple[str, str], ResponseProjectionPolicy] | None = None,
) -> ProjectedToolCallProxy:
    """Return the opt-in projecting wrapper for an existing proxy."""

    return ProjectedToolCallProxy(proxy, optimizer, policies=policies)
