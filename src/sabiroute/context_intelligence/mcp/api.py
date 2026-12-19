"""Admin-authenticated MCP index routes (spec §6.6, §14).

Every route reuses ``require_admin_key`` exactly as the recovery routes do.
The index is built only from tool declarations that connected servers post
(deployment-side ingestion); models never see full schemas by default:

* ``POST /internal/context/mcp/declare`` — declare one server's tools
  (``tools/list`` shape). Upserts the index, invalidates changed/removed
  tools, binds their full schemas into the content-addressed catalog;
* ``GET  /internal/context/mcp/tools`` — the compact index (names, short
  descriptions, parameter names, required fields, enum values, versions);
* ``GET  /internal/context/mcp/tools/{server}/{name}/schema`` — lazy full
  schema retrieval for one tool (``schema_id`` is the dedup reference);
* ``POST /internal/context/mcp/responses/project`` — project one tool
  response; omitted data is stored in the SCIE-05 recovery store for the
  named tenant and the response carries ``recovery_ref``.

Disabled (``context_intelligence.mcp_optimizer.enabled`` false, the
default): ``tools`` answers an empty index, ``schema`` answers 404,
``declare`` and ``project`` are byte-identical passthroughs with
``applied: false``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ...security.auth import require_admin_key
from ..config import McpOptimizerSettings
from ..recovery.api import _resolve_store
from .dedup import SchemaCatalog
from .index import ToolIndex
from .projection import DEFAULT_PAGE_SIZE, ResponseProjectionPolicy
from .service import McpContextOptimizer

router = APIRouter(
    prefix="/internal/context/mcp",
    tags=["scie-mcp"],
    dependencies=[Depends(require_admin_key)],
)


class DeclareBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    server: str = Field(min_length=1)
    tools: list[dict[str, Any]] = Field(default_factory=list)
    server_version: str | None = None


class ProjectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    server: str = Field(min_length=1)
    tool: str = Field(min_length=1)
    content: Any
    tenant_id: str | None = None
    allow_fields: list[str] | None = None
    max_fields: int | None = Field(default=None, gt=0)
    max_chars: int | None = Field(default=None, gt=0)
    cursor: str | None = None
    page_size: int = Field(default=DEFAULT_PAGE_SIZE, gt=0)


def _settings(request: Request) -> McpOptimizerSettings:
    gateway = getattr(request.app.state, "gateway", None)
    config = getattr(gateway, "config", None)
    block = getattr(config, "context_intelligence", None)
    settings = getattr(block, "mcp_optimizer", None)
    if isinstance(settings, McpOptimizerSettings):
        return settings
    return McpOptimizerSettings()


def _index(request: Request) -> ToolIndex:
    state = request.app.state
    index: ToolIndex | None = getattr(state, "_scie_mcp_index", None)
    if index is None:
        index = ToolIndex()
        state._scie_mcp_index = index
    return index


def _catalog(request: Request) -> SchemaCatalog:
    state = request.app.state
    catalog: SchemaCatalog | None = getattr(state, "_scie_mcp_catalog", None)
    if catalog is None:
        catalog = SchemaCatalog()
        state._scie_mcp_catalog = catalog
    return catalog


def _optimizer(request: Request, *, tenant_id: str | None = None) -> McpContextOptimizer:
    settings = _settings(request)
    store = None
    if settings.enabled and tenant_id:
        store, _ = _resolve_store(request)
    optimizer = McpContextOptimizer(
        settings, store=store, tenant_id=tenant_id, request_id="mcp_api"
    )
    optimizer.index = _index(request)
    optimizer.catalog = _catalog(request)
    return optimizer


@router.post("/declare")
def declare_tools(request: Request, body: DeclareBody) -> dict[str, Any]:
    settings = _settings(request)
    if not settings.enabled:
        # Disabled: byte-identical passthrough of the declared payload.
        return {"enabled": False, "applied": False, "tools": body.tools}
    optimizer = _optimizer(request)
    payload: dict[str, Any] = {"server": {"name": body.server}, "tools": body.tools}
    result = optimizer.ingest_declaration(payload)
    return {
        "enabled": True,
        "applied": True,
        "server": body.server,
        "server_version": body.server_version,
        "changes": result["changes"],
        "schemas": optimizer.catalog.stats(),
    }


@router.get("/tools")
def list_tools(request: Request) -> dict[str, Any]:
    optimizer = _optimizer(request)
    return {
        "enabled": optimizer.settings.enabled,
        "tools": optimizer.compact_index(),
    }


@router.get("/tools/{server}/{name}/schema")
def get_schema(request: Request, server: str, name: str) -> Any:
    optimizer = _optimizer(request)
    if not optimizer.settings.enabled:
        return JSONResponse(status_code=404, content={"error": "mcp_optimizer_disabled"})
    schema = optimizer.full_schema(server, name)
    if schema is None:
        return JSONResponse(status_code=404, content={"error": "tool_unknown_or_removed"})
    return schema


@router.post("/responses/project")
def project_tool_response(request: Request, body: ProjectBody) -> Any:
    optimizer = _optimizer(request, tenant_id=body.tenant_id)
    if not optimizer.settings.enabled:
        return {
            "enabled": False,
            "applied": False,
            "content": body.content,
            "metadata": {},
            "reason": "disabled",
        }
    policy = ResponseProjectionPolicy(
        allow_fields=tuple(body.allow_fields) if body.allow_fields is not None else None,
        max_fields=body.max_fields,
        max_chars=body.max_chars or optimizer.settings.max_response_chars,
    )
    try:
        outcome = optimizer.project_tool_response(
            body.server,
            body.tool,
            body.content,
            policy=policy,
            cursor=body.cursor,
            page_size=body.page_size,
        )
    except ValueError as exc:
        return JSONResponse(
            status_code=422, content={"error": "invalid_projection", "detail": str(exc)}
        )
    return {
        "enabled": True,
        "applied": outcome.applied,
        "content": outcome.content,
        "metadata": outcome.metadata,
        "recovery_ref": outcome.recovery_ref,
        "reason": outcome.reason,
    }
