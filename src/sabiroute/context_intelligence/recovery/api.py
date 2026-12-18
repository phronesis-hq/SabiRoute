"""Admin-authenticated recovery routes (spec §14: "Do not expose recovery
routes publicly without admin authorization").

Every route reuses ``require_admin_key`` exactly as its neighbours do. The
retrieval body names the tenant explicitly; the store enforces that the
reference belongs to that tenant. Responses and error bodies carry no raw
content except the retrieval payload itself. The store is resolved from
``app.state.recovery_store`` when a test or the app sets one, otherwise it is
built lazily from the ``context_intelligence.recovery`` config block and
cached on app state.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ...security.auth import require_admin_key
from ..config import ContextIntelligenceSettings
from .crypto import cipher_from_env
from .errors import (
    RecoveryCorrupt,
    RecoveryDisabled,
    RecoveryExpired,
    RecoveryKeyMissing,
    RecoveryNotFound,
    RecoveryStorageError,
    RecoveryTenantMismatch,
)
from .store import LocalRecoveryStore, RecoveryStore

router = APIRouter(prefix="/internal/context/recovery", tags=["scie-recovery"])


class RetrieveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)


def _settings(request: Request) -> ContextIntelligenceSettings | None:
    gateway = getattr(request.app.state, "gateway", None)
    config = getattr(gateway, "config", None)
    settings = getattr(config, "context_intelligence", None)
    return settings if isinstance(settings, ContextIntelligenceSettings) else None


def _resolve_store(request: Request) -> tuple[RecoveryStore | None, str | None]:
    """Return (store, unavailable_code). Never raises."""

    explicit = getattr(request.app.state, "recovery_store", None)
    if explicit is not None:
        return explicit, None
    cached = getattr(request.app.state, "_scie_recovery_store", None)
    if cached is not None:
        return cached, None
    settings = _settings(request)
    if settings is None or not settings.recovery.enabled:
        return None, RecoveryDisabled.code
    try:
        cipher = cipher_from_env()
    except RecoveryKeyMissing as exc:
        return None, exc.code
    store = LocalRecoveryStore(
        cipher,
        default_ttl_seconds=settings.recovery.default_ttl_seconds,
        max_ttl_seconds=settings.recovery.max_ttl_seconds,
        max_object_bytes=settings.budgets.max_recovery_object_bytes,
    )
    request.app.state._scie_recovery_store = store
    return store, None


def _error(status: int, code: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": code})


@router.get("/stats", dependencies=[Depends(require_admin_key)])
def recovery_stats(request: Request) -> Any:
    store, unavailable = _resolve_store(request)
    if store is None:
        return _error(503, unavailable or RecoveryDisabled.code)
    settings = _settings(request)
    audit_log = getattr(store, "audit", None)
    return {
        "stats": store.stats(),
        "config": (
            settings.recovery.model_dump(mode="json") if settings is not None else None
        ),
        "audit": audit_log.summarise() if audit_log is not None else None,
    }


@router.post("/retrieve", dependencies=[Depends(require_admin_key)])
def recovery_retrieve(request: Request, body: RetrieveBody) -> Any:
    store, unavailable = _resolve_store(request)
    if store is None:
        return _error(503, unavailable or RecoveryDisabled.code)
    try:
        stored = store.get(body.tenant_id, body.reference)
    except RecoveryNotFound:
        return _error(404, RecoveryNotFound.code)
    except RecoveryExpired:
        return _error(410, RecoveryExpired.code)
    except RecoveryTenantMismatch:
        return _error(403, RecoveryTenantMismatch.code)
    except RecoveryCorrupt:
        return _error(502, RecoveryCorrupt.code)
    except RecoveryStorageError:
        return _error(502, RecoveryStorageError.code)
    payload = stored.as_telemetry()
    payload["content"] = stored.content
    return payload


@router.post("/purge", dependencies=[Depends(require_admin_key)])
def recovery_purge(request: Request) -> Any:
    store, unavailable = _resolve_store(request)
    if store is None:
        return _error(503, unavailable or RecoveryDisabled.code)
    return {"removed": store.purge_expired()}


@router.delete("/{reference}", dependencies=[Depends(require_admin_key)])
def recovery_delete(request: Request, reference: str, tenant_id: str) -> Any:
    store, unavailable = _resolve_store(request)
    if store is None:
        return _error(503, unavailable or RecoveryDisabled.code)
    try:
        deleted = store.delete(tenant_id, reference)
    except RecoveryTenantMismatch:
        return _error(403, RecoveryTenantMismatch.code)
    return {"deleted": deleted}
