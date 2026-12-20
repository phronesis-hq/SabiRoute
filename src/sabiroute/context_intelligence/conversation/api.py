"""SCIE-10 admin routes: conversation context management.

Same ``require_admin_key`` dependency as the other ``/internal/context``
surfaces. The manager is resolved once from application state with the
configured settings, ``BudgetsConfig`` and the shared recovery store
(``recovery.api._resolve_store`` honours ``recovery.enabled`` and the backend
dispatch, exactly like the recovery routes). No route calls a provider.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ...security.auth import require_admin_key
from ..recovery.api import _resolve_store
from .service import ConversationContextManager

router = APIRouter(
    prefix="/internal/context/conversation",
    tags=["scie-conversation"],
    dependencies=[Depends(require_admin_key)],
)


class ManageBody(BaseModel):
    messages: list[dict[str, Any]]
    provider: str | None = None
    model: str | None = None
    budget_tokens: int | None = Field(default=None, gt=0)
    tenant_id: str | None = None
    request_id: str | None = None


class OriginalBody(BaseModel):
    recovery_ref: str
    tenant_id: str | None = None


def _manager(request: Request) -> ConversationContextManager:
    """Process-level manager cached on app state (real store + budgets)."""

    explicit: ConversationContextManager | None = getattr(
        request.app.state, "conversation_manager", None
    )
    if explicit is not None:
        return explicit
    cached: ConversationContextManager | None = getattr(
        request.app.state, "_scie_conversation_manager", None
    )
    if cached is not None:
        return cached
    gateway = getattr(request.app.state, "gateway", None)
    ci = getattr(getattr(gateway, "config", None), "context_intelligence", None)
    settings = getattr(ci, "conversation_context", None)
    budgets = getattr(ci, "budgets", None)
    store, _unavailable = _resolve_store(request)
    manager = ConversationContextManager(settings, budgets=budgets, store=store)
    request.app.state._scie_conversation_manager = manager
    return manager


@router.get("/status")
def conversation_status(request: Request) -> dict[str, Any]:
    return _manager(request).status()


@router.post("/manage")
def manage_conversation(request: Request, body: ManageBody) -> dict[str, Any]:
    manager = _manager(request)
    outcome = manager.manage(
        body.messages,
        provider=body.provider,
        model=body.model,
        budget_tokens=body.budget_tokens,
        tenant_id=body.tenant_id,
        request_id=body.request_id,
    )
    return {
        "messages": outcome.messages,
        "applied": outcome.applied,
        "reason": outcome.reason,
        "recovery_ref": outcome.recovery_ref,
        "audit": outcome.audit,
        "evidence_preview": outcome.evidence_preview,
    }


@router.post("/original")
def conversation_original(request: Request, body: OriginalBody) -> dict[str, Any]:
    manager = _manager(request)
    try:
        messages = manager.original(body.recovery_ref, body.tenant_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - store errors surface as 404/410
        raise HTTPException(status_code=404, detail=type(exc).__name__) from exc
    return {"recovery_ref": body.recovery_ref, "messages": messages}
