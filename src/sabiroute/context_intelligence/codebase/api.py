"""Admin-authenticated SCIE-09 codebase routes (spec §9 SCIE-09, §14).

Same ``require_admin_key`` dependency as the recovery, MCP and retrieval
routes. Local and deterministic: no provider is called.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from ...security.auth import require_admin_key
from ..config import CodebaseIntelligenceSettings, ContextIntelligenceSettings
from ..recovery.api import _resolve_store
from .index import CodeIndex
from .service import CodebaseIntelligenceService

router = APIRouter(
    prefix="/internal/context/codebase",
    tags=["scie-codebase"],
    dependencies=[Depends(require_admin_key)],
)


class IndexBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[dict[str, Any]]


class RetrieveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_context: Any
    files: list[dict[str, Any]] | None = None
    tenant_id: str | None = None
    budget_tokens: int | None = Field(default=None, gt=0)
    top_k: int | None = Field(default=None, gt=0)


class MapBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_tokens: int | None = Field(default=None, gt=0)


def _settings(request: Request) -> CodebaseIntelligenceSettings:
    gateway = getattr(request.app.state, "gateway", None)
    config = getattr(gateway, "config", None) if gateway is not None else None
    intelligence = getattr(config, "context_intelligence", None)
    if isinstance(intelligence, ContextIntelligenceSettings):
        return intelligence.codebase_intelligence
    block = getattr(intelligence, "codebase_intelligence", None)
    if isinstance(block, CodebaseIntelligenceSettings):
        return block
    return CodebaseIntelligenceSettings()


def _index(request: Request) -> CodeIndex:
    index = getattr(request.app.state, "scie_code_index", None)
    if index is None:
        index = CodeIndex()
        request.app.state.scie_code_index = index
    return index


@router.get("/status")
def codebase_status(request: Request) -> dict[str, Any]:
    settings = _settings(request)
    index = _index(request)
    report = index.status()
    report["enabled"] = settings.enabled
    report["retrieval_max_tokens"] = settings.retrieval_max_tokens
    report["provider_calls"] = False
    return report


@router.post("/index")
def codebase_index(request: Request, body: IndexBody) -> dict[str, Any]:
    index = _index(request)
    stats = index.sync(body.files)
    return {"stats": stats, "status": index.status()}


@router.post("/retrieve")
def codebase_retrieve(request: Request, body: RetrieveBody) -> dict[str, Any]:
    settings = _settings(request)
    index = _index(request)
    if body.files is not None:
        index.sync(body.files)
    store = None
    if settings.enabled and body.tenant_id:
        store, _ = _resolve_store(request)
    service = CodebaseIntelligenceService(
        settings, index=index, store=store, tenant_id=body.tenant_id
    )
    outcome = service.retrieve(
        body.request_context, budget_tokens=body.budget_tokens, top_k=body.top_k
    )
    payload: dict[str, Any] = {
        "enabled": settings.enabled,
        "applied": outcome.applied,
        "content": outcome.content,
        "metadata": outcome.metadata,
        "recovery_ref": outcome.recovery_ref,
        "reason": outcome.reason,
    }
    if outcome.evidence_preview is not None and not outcome.applied:
        payload["evidence_preview"] = outcome.evidence_preview
    return payload


@router.post("/map")
def codebase_map(request: Request, body: MapBody) -> dict[str, Any]:
    index = _index(request)
    result = index.repository_map(body.max_tokens or _settings(request).map_max_tokens)
    return {
        "content": result.text,
        "included_files": result.included_files,
        "omitted_files": result.omitted_files,
        "total_files": result.total_files,
        "not_exhaustive": result.not_exhaustive,
        "tokens": result.tokens,
    }


__all__ = ["router"]
