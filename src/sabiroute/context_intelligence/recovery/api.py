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
from ..errors import RecoveryUnavailable
from .errors import (
    RecoveryCorrupt,
    RecoveryDisabled,
    RecoveryExpired,
    RecoveryNotFound,
    RecoveryStorageError,
    RecoveryTenantMismatch,
)
from .factory import build_recovery_store
from .store import RecoveryStore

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
    """Return (store, unavailable_code). Never raises.

    ``recovery.enabled`` is honoured first: a disabled recovery block serves
    nothing, even in tests or wiring that injects a store explicitly.
    Resolution then dispatches on ``recovery.backend`` and fails closed with
    a named unavailable error rather than falling back to another backend.
    """

    settings = _settings(request)
    if settings is None or not settings.recovery.enabled:
        return None, RecoveryDisabled.code
    explicit = getattr(request.app.state, "recovery_store", None)
    if explicit is not None:
        return explicit, None
    cached = getattr(request.app.state, "_scie_recovery_store", None)
    if cached is not None:
        return cached, None
    gateway = getattr(request.app.state, "gateway", None)
    key_store = getattr(gateway, "key_store", None)
    engine = getattr(request.app.state, "recovery_engine", None) or getattr(
        key_store, "_engine", None
    )
    redis_client = getattr(request.app.state, "recovery_redis_client", None)
    try:
        store = build_recovery_store(settings, engine=engine, redis_client=redis_client)
    except RecoveryUnavailable as exc:
        return None, getattr(exc, "code", RecoveryStorageError.code)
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
