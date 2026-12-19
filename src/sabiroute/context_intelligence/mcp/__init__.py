"""SCIE-07 MCP Context Optimizer (phase 70, spec §6.6, §9 SCIE-07).

Optional integration boundary: SCIE core never requires MCP to operate.
Everything here reads tool definitions *declared* by connected MCP servers
(``server spec -> tools/list`` payloads) and derives a compact index from
them; there is no parallel runtime registry. Nothing in this package
rewrites a tool name, parameter name, required field, enum value or
description — the index is a projection of the declared contract, never a
replacement for it.

Surfaces: :class:`ToolIndex`, :class:`SchemaCatalog`, :func:`project_response`,
:class:`McpContextOptimizer`, :func:`attach_projection`. Imported by
``context_intelligence/mcp/api.py`` (admin routes), ``tests/
test_scie_07_mcp_optimizer.py`` and ``mcp/benchmark.py``.
"""

from __future__ import annotations

from ..config import McpOptimizerSettings
from .dedup import SchemaCatalog
from .index import ToolIndex, ToolRecord, declared_tools
from .projection import (
    ProjectionResult,
    ResponseProjectionPolicy,
    project_response,
    truncation_metadata,
)
from .proxy import ProjectedToolCallProxy, attach_projection
from .service import McpContextOptimizer, McpProjectionOutcome

__all__ = [
    "McpContextOptimizer",
    "McpOptimizerSettings",
    "McpProjectionOutcome",
    "ProjectedToolCallProxy",
    "ProjectionResult",
    "ResponseProjectionPolicy",
    "SchemaCatalog",
    "ToolIndex",
    "ToolRecord",
    "attach_projection",
    "declared_tools",
    "project_response",
    "truncation_metadata",
]
