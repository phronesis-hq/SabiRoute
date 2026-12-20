"""SCIE-11 admin route: semantic compression backend status.

Read-only and behind ``require_admin_key`` like the other ``/internal/context``
surfaces. The status route never loads a model and never calls a provider; the
availability probe may import the optional backend package (``llmlingua``) to
report whether the configured backend can run. The service is resolved from
application state with the configured settings (disabled by default).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ...security.auth import require_admin_key
from ..recovery.api import _resolve_store
from .service import SemanticCompressionService

router = APIRouter(
    prefix="/internal/context/semantic",
    tags=["scie-semantic"],
    dependencies=[Depends(require_admin_key)],
)


def _service(request: Request) -> SemanticCompressionService:
    explicit: SemanticCompressionService | None = getattr(
        request.app.state, "semantic_service", None
    )
    if explicit is not None:
        return explicit
    cached: SemanticCompressionService | None = getattr(
        request.app.state, "_scie_semantic_service", None
    )
    if cached is not None:
        return cached
    gateway = getattr(request.app.state, "gateway", None)
    ci = getattr(getattr(gateway, "config", None), "context_intelligence", None)
    settings = getattr(ci, "semantic_backend", None)
    budgets = getattr(ci, "budgets", None)
    store, _unavailable = _resolve_store(request)
    service = SemanticCompressionService(settings, budgets=budgets, store=store)
    request.app.state._scie_semantic_service = service
    return service


@router.get("/status")
def semantic_status(request: Request) -> dict[str, Any]:
    return _service(request).status()
