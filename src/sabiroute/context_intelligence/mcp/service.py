"""SCIE-07 service: declared-spec ingestion, lazy schema retrieval and
projected tool responses through the SCIE-05 recovery store.

Gating (spec §6.6 optional boundary; off by default):

* ``McpOptimizerSettings.enabled`` false -> every method passes through
  unchanged: the index answers the declared payload as declared, the
  projection returns the original content with no metadata.
* projection that omits anything goes through :func:`run_with_recovery`
  (store first; no store / no tenant / store failure -> original content,
  unprojected, `applied: false`).
* the index is built only from server specs whose tools the caller
  declares; SCIE core never requires MCP.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from ..compression.base import DeterministicOptimizer, InvalidTransform, TransformOutcome
from ..config import McpOptimizerSettings
from ..contracts import LossClass, OptimizationContext
from ..recovery.lossy import run_with_recovery
from ..recovery.store import RecoveryStore
from .dedup import SchemaCatalog
from .index import ToolIndex
from .projection import (
    DEFAULT_PAGE_SIZE,
    ResponseProjectionPolicy,
    project_response,
)

__all__ = ["McpContextOptimizer", "McpProjectionOutcome"]


@dataclass
class McpProjectionOutcome:
    content: Any
    metadata: dict[str, Any]
    applied: bool
    recovery_ref: str | None
    reason: str


class _ResponseProjector(DeterministicOptimizer):
    """Lossy adapter used through ``run_with_recovery``: the transformed
    text is the projected JSON; the stored original is the full response."""

    name = "mcp_response_projection"
    version = "1.0.0"
    loss_class = LossClass.REVERSIBLE_LOSSY
    content_types = frozenset({"application/json"})
    recovery_compatibility_version = "1.0.0"

    def __init__(self, projected: dict[str, Any]) -> None:
        self._projected = projected

    @property
    def _projected_text(self) -> str:
        return json.dumps(self._projected, ensure_ascii=False, separators=(",", ":"))

    def supports(self, context: OptimizationContext, content: Any) -> bool:
        return isinstance(content, str) and content == json.dumps(
            json.loads(content), ensure_ascii=False, separators=(",", ":")
        )

    def _transform(self, context: Any, text: str, *, over_budget: Any) -> TransformOutcome:
        return TransformOutcome(
            text=self._projected_text, facts=(("fields", len(self._projected)),)
        )

    def _validate(self, original: str, transformed: str) -> None:
        if len(transformed) > len(original):
            raise InvalidTransform("larger_than_original", "projection larger than original")


class McpContextOptimizer:
    """Index + schema catalog + response projection for declared MCP tools."""

    def __init__(
        self,
        settings: McpOptimizerSettings | None = None,
        *,
        store: RecoveryStore | None = None,
        tenant_id: str | None = None,
        request_id: str = "mcp",
    ) -> None:
        self.settings = settings or McpOptimizerSettings()
        self.index = ToolIndex()
        self.catalog = SchemaCatalog()
        self.store = store
        self.tenant_id = tenant_id
        self.request_id = request_id

    # -- index -----------------------------------------------------------
    def ingest_declaration(self, payload: Any, *, server: str | None = None) -> dict[str, Any]:
        """Add or refresh one server's declared tools. Off -> passthrough."""

        if not self.settings.enabled:
            return {"enabled": False, "applied": False, "changes": {}}
        changes = self.index.update(payload, server=server)
        for server_name, name in self.index.last_removed:
            self.catalog.unbind(server_name, name)
        self.catalog.bind_tools(payload, server=server)
        return {"enabled": True, "applied": True, "changes": changes}

    def compact_index(self) -> list[dict[str, Any]]:
        """Names + short descriptions (the default discovery view)."""

        if not self.settings.enabled:
            return []
        return self.index.compact()

    def full_schema(self, server: str, name: str) -> dict[str, Any] | None:
        """Lazy full-schema retrieval for one tool; None when unknown or
        removed. The record tells the caller the exact identity/version."""

        record = self.index.lookup(server, name)
        if record is None:
            return None
        binding = self.catalog.binding(server, name)
        found = self.catalog.schema_for(server, name)
        if binding is None or found is None:
            return None
        schema_id, schema = found
        return {
            "server": server,
            "name": record.name,
            "version": record.version,
            "schema_hash": record.schema_hash,
            "schema_id": schema_id,
            "description": binding["description"],
            "inputSchema": schema,
        }

    # -- response projection ----------------------------------------------
    def project_tool_response(
        self,
        server: str,
        tool: str,
        content: Any,
        *,
        policy: ResponseProjectionPolicy | None = None,
        cursor: str | None = None,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> McpProjectionOutcome:
        """Project one tool response. Disabled -> byte-identical original."""

        if not self.settings.enabled:
            return McpProjectionOutcome(
                content, {}, applied=False, recovery_ref=None, reason="disabled"
            )
        if policy is None:
            policy = ResponseProjectionPolicy(
                allow_fields=tuple(self.settings.allow_fields)
                if self.settings.allow_fields
                else None,
                max_fields=None,
                max_chars=self.settings.max_response_chars,
            )
        result = project_response(content, policy, cursor=cursor, page_size=page_size)
        if not result.omitted_data:
            # Lossless: every field kept, nothing omitted; no recovery object.
            return McpProjectionOutcome(
                content=result.content,
                metadata=result.metadata,
                applied=True,
                recovery_ref=None,
                reason="applied_lossless",
            )
        original = json.dumps(content, ensure_ascii=False, separators=(",", ":"), default=str)
        if isinstance(content, list):
            original = json.dumps(
                {"items": content}, ensure_ascii=False, separators=(",", ":"), default=str
            )
        context = OptimizationContext(
            tenant_id=self.tenant_id,
            request_id=self.request_id,
            provider=None,
            model=None,
            workload="mcp_tool_response",
            query=None,
            token_budget=None,
            cache_sensitive=False,
            content_type="application/json",
            metadata={"server": server, "tool": tool},
        )
        run = run_with_recovery(
            _ResponseProjector(result.content),
            context,
            original,
            store=self.store,
            tenant_id=self.tenant_id,
            ttl_seconds=self.settings.ttl_seconds,
        )
        if not run.applied:
            # Recovery unavailable: return the original, unflagged projection
            # never escapes without its recovery reference.
            return McpProjectionOutcome(
                content=content,
                metadata={},
                applied=False,
                recovery_ref=None,
                reason="recovery_unavailable",
            )
        metadata = dict(result.metadata)
        metadata["recovery_ref"] = run.recovery_ref
        metadata["tool"] = {"server": server, "name": tool}
        return McpProjectionOutcome(
            content=result.content,
            metadata=metadata,
            applied=True,
            recovery_ref=run.recovery_ref,
            reason="applied_projected",
        )
