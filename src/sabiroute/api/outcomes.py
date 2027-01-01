"""FS-011 (phase 42) -- the outcome capture API.

One append-only write surface and two bounded read surfaces, all behind the
same ``/v1`` client auth as every other write. The router is mounted only when
``outcomes.enabled`` is true (``main.py``), so while the feature is off these
routes are absent rather than idle: a client gets the same 404 a build without
the feature returns, and nothing is stored.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
)
from sqlalchemy.exc import SQLAlchemyError

from .. import outcomes
from ..security.auth import require_client_key
from ..security.keys import ApiKeyRecord

router = APIRouter(prefix="/v1/outcomes", tags=["outcomes"])

# Module singletons: B008 forbids calling Depends/Body/Query in defaults.
_client_identity_dependency = Depends(require_client_key)
_body = Body(...)
_since = Query(default=None)
_until = Query(default=None)
_outcome = Query(default=None)
_limit = Query(default=100, ge=1, le=1000)
_offset = Query(default=0, ge=0)

#: Refusal kinds that are not plain 400s.
_STATUS_BY_KIND = {
    "unknown_request": 404,
    "expired": 410,
}

_UNAVAILABLE = {
    "message": "The outcome store is unavailable.",
    "type": "outcome_store_unavailable",
}


def _engine(request: Request) -> Any:
    """The persistent store, or 503 -- never a silent empty answer."""
    gateway = getattr(request.app.state, "gateway", None)
    store = getattr(gateway, "key_store", None)
    engine = getattr(store, "_engine", None)
    if engine is None:
        raise HTTPException(
            status_code=503, detail={"error": dict(_UNAVAILABLE)}
        )
    return engine


def _settings(request: Request) -> dict[str, int]:
    """Retention bounds from config, with the spec's defaults as a floor."""
    gateway = getattr(request.app.state, "gateway", None)
    config = getattr(gateway, "config", None)
    section = getattr(config, "outcomes", None)
    return {
        "retention_days": int(
            getattr(section, "retention_days", outcomes.DEFAULT_RETENTION_DAYS)
        ),
        "max_records_per_request": int(
            getattr(
                section,
                "max_records_per_request",
                outcomes.DEFAULT_MAX_RECORDS_PER_REQUEST,
            )
        ),
    }


def _http_error(exc: outcomes.OutcomeError) -> HTTPException:
    status = _STATUS_BY_KIND.get(exc.kind, 400)
    message = exc.kind if exc.field is None else f"{exc.kind}: {exc.field}"
    error: dict[str, Any] = {"type": exc.kind, "message": message}
    if exc.field is not None:
        error["field"] = exc.field
    return HTTPException(status_code=status, detail={"error": error})


def _unavailable(exc: Exception) -> HTTPException:
    return HTTPException(status_code=503, detail={"error": dict(_UNAVAILABLE)})


@router.post("", status_code=201)
def write_outcome(
    request: Request,
    response: Response,
    payload: dict[str, Any] = _body,
    _record: ApiKeyRecord = _client_identity_dependency,
) -> dict[str, Any]:
    """Store one outcome: 201 new, 200 identical retry, 201 for a correction."""
    engine = _engine(request)
    settings = _settings(request)
    try:
        status, stored = outcomes.record(
            engine,
            payload=payload,
            retention_days=settings["retention_days"],
            max_records_per_request=settings["max_records_per_request"],
            owner_key_id=_record.key_id,
            owner_project_id=_record.project_id,
            owner_lineage_id=_record.lineage_id,
        )
    except outcomes.OutcomeError as exc:
        raise _http_error(exc) from exc
    except SQLAlchemyError as exc:
        raise _unavailable(exc) from exc
    response.status_code = status
    return stored


@router.get("/{logical_request_id}")
def read_outcomes(
    logical_request_id: str,
    request: Request,
    _record: ApiKeyRecord = _client_identity_dependency,
) -> dict[str, Any]:
    """All records for one request, newest first, plus its current answer.

    A request with no record answers ``unknown`` -- never ``success`` (D-1).
    """
    engine = _engine(request)
    try:
        records = outcomes.records_for(
            engine,
            logical_request_id,
            owner_key_id=_record.key_id,
            owner_project_id=_record.project_id,
            owner_lineage_id=_record.lineage_id,
        )
    except SQLAlchemyError as exc:
        raise _unavailable(exc) from exc
    return {
        "logical_request_id": logical_request_id,
        "outcome": outcomes.current_outcome(records),
        "records": records,
    }


@router.get("")
def query_outcomes(
    request: Request,
    since: datetime | None = _since,
    until: datetime | None = _until,
    outcome: str | None = _outcome,
    limit: int = _limit,
    offset: int = _offset,
    _record: ApiKeyRecord = _client_identity_dependency,
) -> dict[str, Any]:
    """A bounded query plus the read-time aggregate (D-6)."""
    engine = _engine(request)
    try:
        records = outcomes.query(
            engine,
            since=since,
            until=until,
            outcome=outcome,
            limit=limit,
            offset=offset,
            owner_key_id=_record.key_id,
            owner_project_id=_record.project_id,
            owner_lineage_id=_record.lineage_id,
        )
        aggregates = outcomes.aggregate(
            engine,
            since=since,
            until=until,
            owner_key_id=_record.key_id,
            owner_project_id=_record.project_id,
            owner_lineage_id=_record.lineage_id,
        )
    except SQLAlchemyError as exc:
        raise _unavailable(exc) from exc
    return {"records": records, "aggregates": aggregates}


__all__ = ["router"]
