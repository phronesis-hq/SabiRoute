"""Admin-authenticated SCIE-08 retrieval routes (spec §6.7, §14).

Same ``require_admin_key`` dependency as the recovery and MCP routes. The
routes never call a provider; retrieval is local and deterministic.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from ...security.auth import require_admin_key
from ..config import ContextIntelligenceSettings, QueryRetrievalSettings
from ..recovery.api import _resolve_store
from .adapters import AdapterNotApproved, resolve_adapters
from .query import extract_query
from .selector import RetrievalPolicy
from .service import QueryRetrievalService

router = APIRouter(
    prefix="/internal/context/retrieval",
    tags=["scie-retrieval"],
    dependencies=[Depends(require_admin_key)],
)


class RetrieveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_context: Any
    documents: list[dict[str, Any]]
    tenant_id: str | None = None
    max_tokens: int | None = Field(default=None, gt=0)
    top_k: int | None = Field(default=None, gt=0)


class QueryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_context: Any
    budget_tokens: int | None = Field(default=None, gt=0)


def _settings(request: Request) -> QueryRetrievalSettings:
    gateway = getattr(request.app.state, "gateway", None)
    config = getattr(gateway, "config", None) if gateway is not None else None
    intelligence = getattr(config, "context_intelligence", None)
    if isinstance(intelligence, ContextIntelligenceSettings):
        return intelligence.query_retrieval
    block = getattr(intelligence, "query_retrieval", None)
    if isinstance(block, QueryRetrievalSettings):
        return block
    return QueryRetrievalSettings()


@router.get("/status")
def retrieval_status(request: Request) -> dict[str, Any]:
    settings = _settings(request)
    try:
        resolve_adapters(settings)
        adapter_ok = True
        adapter_error = None
    except AdapterNotApproved as exc:
        adapter_ok = False
        adapter_error = str(exc)
    return {
        "enabled": settings.enabled,
        "max_tokens": settings.max_tokens,
        "top_k": settings.top_k,
        "embedding_adapter": settings.embedding_adapter,
        "reranker": settings.reranker,
        "adapter_ok": adapter_ok,
        "adapter_error": adapter_error,
        "provider_calls": False,
    }


@router.post("/query")
def query_plan(body: QueryBody) -> dict[str, Any]:
    plan = extract_query(body.request_context, budget_tokens=body.budget_tokens)
    return {
        "query": plan.query_text,
        "terms": list(plan.terms),
        "phrases": list(plan.phrases),
        "budget_tokens": plan.budget_tokens,
    }


@router.post("/retrieve")
def retrieve(request: Request, body: RetrieveBody) -> Any:
    settings = _settings(request)
    store = None
    if settings.enabled and body.tenant_id:
        store, _ = _resolve_store(request)
    service = QueryRetrievalService(settings, store=store, tenant_id=body.tenant_id)
    policy = None
    if body.max_tokens is not None or body.top_k is not None:
        policy = RetrievalPolicy(
            max_tokens=body.max_tokens or settings.max_tokens,
            top_k=body.top_k or settings.top_k,
        )
    outcome = service.retrieve(body.request_context, body.documents, policy=policy)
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
    return JSONResponse(content=payload)


__all__ = ["router"]
