"""FS-011 (phase 42) -- outcome capture.

Phase 23 records *why* a route was chosen; phase 24 records *what it cost*.
This module records *what happened next*, and it is deliberately the smallest
surface that can: metadata only, append-only, and ``unknown`` as a first-class
answer.

Three rules shape the code, and each is enforced rather than documented:

- Content is refused, not stripped (D-2). A body carrying ``prompt``,
  ``messages``, ``completion``, ``content`` or ``tool_args`` is rejected with
  the offending field named, because silently dropping it teaches a client that
  sending content is fine.
- Records are append-only (D-3). A correction is a new row whose ``supersedes``
  names the prior one; nothing is overwritten and the prior row is retained.
- Aggregates are computed at read time (D-6), so a correction is reflected
  immediately and no stored rollup can drift.

``unknown`` is never rendered as ``success`` and never counted in a success
numerator (D-1). It stays in the denominator: a request nobody reported an
outcome for is still a request, and dropping it would flatter the number.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select

from .memory.lifecycle import _as_utc
from .security.store import _API_KEYS, _OUTCOMES, _REQUEST_USAGE, _ROUTE_DECISION

#: Section 1.1 -- closed. ``unknown`` is the default and is never success.
OUTCOMES: frozenset[str] = frozenset(
    {"success", "failure", "partial", "abandoned", "unknown"}
)

#: Section 1.2 -- closed. A free-text error message is never stored.
ERROR_CLASSES: frozenset[str] = frozenset(
    {
        "provider_error",
        "timeout",
        "rate_limited",
        "auth",
        "invalid_request",
        "capability_mismatch",
        "budget_exceeded",
        "cancelled",
        "internal",
    }
)

#: Section 4 -- closed. No free text, no rating scale that could re-identify.
USER_SIGNALS: frozenset[str] = frozenset({"accepted", "rejected", "edited"})

#: Section 2.3 -- a body carrying any of these is refused, never stripped.
CONTENT_FIELDS: tuple[str, ...] = (
    "prompt",
    "messages",
    "completion",
    "content",
    "tool_args",
)

DEFAULT_SOURCE = "gateway"
DEFAULT_RETENTION_DAYS = 90
DEFAULT_MAX_RECORDS_PER_REQUEST = 8


class OutcomeError(RuntimeError):
    """A refused outcome write. Carries a stable kind, never request content."""

    def __init__(self, kind: str, field: str | None = None) -> None:
        super().__init__(kind)
        self.kind = kind
        self.field = field


def _iso(value: datetime | None) -> str | None:
    normalized = _as_utc(value)
    return normalized.isoformat() if normalized is not None else None


def _parse_time(value: Any, *, field: str) -> datetime:
    if isinstance(value, datetime):
        parsed = _as_utc(value)
        if parsed is None:
            raise OutcomeError("invalid_recorded_at", field)
        return parsed
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise OutcomeError("invalid_recorded_at", field) from exc
        normalized = _as_utc(parsed)
        if normalized is None:
            raise OutcomeError("invalid_recorded_at", field)
        return normalized
    raise OutcomeError("invalid_recorded_at", field)


def _optional_int(payload: dict[str, Any], key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise OutcomeError("invalid_field", key)
    return value


def normalize(payload: Any) -> dict[str, Any]:
    """Validate a write body and return only the fields this module stores.

    Refusals are hard (D-2): nothing is stripped from a body that carries a
    content field, because a client must learn it did something wrong.
    """
    if not isinstance(payload, dict):
        raise OutcomeError("invalid_body")
    for field in CONTENT_FIELDS:
        if field in payload:
            raise OutcomeError("content_not_permitted", field)

    logical_request_id = payload.get("logical_request_id")
    if not isinstance(logical_request_id, str) or not logical_request_id.strip():
        raise OutcomeError("invalid_logical_request_id", "logical_request_id")

    outcome = payload.get("outcome")
    if outcome not in OUTCOMES:
        raise OutcomeError("invalid_outcome", "outcome")

    error_class = payload.get("error_class")
    if error_class is not None and error_class not in ERROR_CLASSES:
        raise OutcomeError("invalid_error_class", "error_class")

    user_signal = payload.get("user_signal")
    if user_signal is not None and user_signal not in USER_SIGNALS:
        raise OutcomeError("invalid_user_signal", "user_signal")

    source = payload.get("source")
    if source is None:
        source = DEFAULT_SOURCE
    if not isinstance(source, str) or not source.strip() or len(source) > 64:
        raise OutcomeError("invalid_source", "source")

    tokens = payload.get("tokens")
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    if tokens is not None:
        if not isinstance(tokens, dict):
            raise OutcomeError("invalid_field", "tokens")
        prompt_tokens = _optional_int(tokens, "prompt")
        completion_tokens = _optional_int(tokens, "completion")

    raw_cost = payload.get("cost_usd")
    cost_usd: Decimal | None = None
    if raw_cost is not None:
        try:
            cost_usd = Decimal(str(raw_cost))
        except (InvalidOperation, ValueError) as exc:
            raise OutcomeError("invalid_field", "cost_usd") from exc
        if cost_usd < 0:
            raise OutcomeError("invalid_field", "cost_usd")

    fallback_used = payload.get("fallback_used", False)
    if not isinstance(fallback_used, bool):
        raise OutcomeError("invalid_field", "fallback_used")

    # F42-1: the column is String(16). A non-string or an over-long value is
    # a client input error, not a storage failure: refuse it here with the
    # field named rather than letting the driver raise a 503.
    cost_basis = payload.get("cost_basis")
    if cost_basis is not None:
        if not isinstance(cost_basis, str):
            raise OutcomeError("invalid_field", "cost_basis")
        cost_basis = cost_basis.strip()
        if not cost_basis or len(cost_basis) > 16:
            raise OutcomeError("invalid_field", "cost_basis")

    return {
        "logical_request_id": logical_request_id.strip(),
        "source": source.strip(),
        "outcome": outcome,
        "error_class": error_class,
        "latency_ms": _optional_int(payload, "latency_ms"),
        "attempts": _optional_int(payload, "attempts"),
        "tokens_prompt": prompt_tokens,
        "tokens_completion": completion_tokens,
        "cost_usd": cost_usd,
        "cost_basis": cost_basis,
        "fallback_used": fallback_used,
        "user_signal": user_signal,
        "recorded_at": payload.get("recorded_at"),
    }


def body_digest(values: dict[str, Any]) -> str:
    """Digest of the submitted body, used only for write idempotency."""
    canonical = json.dumps(
        {
            "logical_request_id": values["logical_request_id"],
            "source": values["source"],
            "outcome": values["outcome"],
            "error_class": values["error_class"],
            "latency_ms": values["latency_ms"],
            "attempts": values["attempts"],
            "tokens_prompt": values["tokens_prompt"],
            "tokens_completion": values["tokens_completion"],
            "cost_usd": (
                None if values["cost_usd"] is None else str(values["cost_usd"])
            ),
            "cost_basis": values["cost_basis"],
            "fallback_used": values["fallback_used"],
            "user_signal": values["user_signal"],
            "recorded_at": values["recorded_at"],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _row_to_dict(row: Any) -> dict[str, Any]:
    prompt = row.tokens_prompt
    completion = row.tokens_completion
    tokens = None
    if prompt is not None or completion is not None:
        tokens = {"prompt": prompt, "completion": completion}
    cost = row.cost_usd
    return {
        "format": 1,
        "outcome_id": row.outcome_id,
        "logical_request_id": row.logical_request_id,
        "source": row.source,
        "outcome": row.outcome,
        "error_class": row.error_class,
        "latency_ms": row.latency_ms,
        "attempts": row.attempts,
        "tokens": tokens,
        "cost_usd": None if cost is None else float(cost),
        "cost_basis": row.cost_basis,
        "fallback_used": bool(row.fallback_used),
        "user_signal": row.user_signal,
        "recorded_at": _iso(row.recorded_at),
        "supersedes": row.supersedes,
        "created_at": _iso(row.created_at),
    }


def _decision_exists(
    connection: Any,
    logical_request_id: str,
    *,
    key_id: str | None = None,
    project_id: str | None = None,
    lineage_id: str | None = None,
) -> bool:
    row = connection.execute(
        select(_ROUTE_DECISION.c.decision_id).where(
            _ROUTE_DECISION.c.logical_request_id == logical_request_id
        )
    ).first()
    if row is None:
        return False
    if key_id is None and project_id is None:
        return True
    if key_id is None or project_id is None:
        return False
    owned_ids = _owned_request_ids(
        connection,
        key_id=key_id,
        project_id=project_id,
        lineage_id=lineage_id,
    )
    return logical_request_id in owned_ids


def _owned_key_ids(
    connection: Any,
    *,
    key_id: str,
    project_id: str,
    lineage_id: str | None,
) -> set[str]:
    if lineage_id is None:
        return {key_id}
    rows = connection.execute(
        select(_API_KEYS.c.key_id).where(
            _API_KEYS.c.project_id == project_id,
            _API_KEYS.c.lineage_id == lineage_id,
        )
    ).all()
    return {str(row.key_id) for row in rows} or {key_id}


def _owned_request_ids(
    connection: Any,
    *,
    key_id: str,
    project_id: str,
    lineage_id: str | None = None,
) -> list[str]:
    owned_key_ids = _owned_key_ids(
        connection,
        key_id=key_id,
        project_id=project_id,
        lineage_id=lineage_id,
    )
    rows = connection.execute(
        select(_REQUEST_USAGE.c.request_id).where(
            _REQUEST_USAGE.c.key_id.in_(owned_key_ids),
            _REQUEST_USAGE.c.project_id == project_id,
        )
    ).all()
    return [str(row.request_id) for row in rows]


def _history(connection: Any, logical_request_id: str, source: str) -> list[Any]:
    return list(
        connection.execute(
            select(_OUTCOMES)
            .where(
                _OUTCOMES.c.logical_request_id == logical_request_id,
                _OUTCOMES.c.source == source,
            )
            .order_by(_OUTCOMES.c.recorded_at, _OUTCOMES.c.created_at)
        ).all()
    )


def record(
    engine: Any,
    *,
    payload: Any,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    max_records_per_request: int = DEFAULT_MAX_RECORDS_PER_REQUEST,
    now: datetime | None = None,
    owner_key_id: str | None = None,
    owner_project_id: str | None = None,
    owner_lineage_id: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Store one outcome, returning ``(status, record)``.

    ``201`` for a new record, ``200`` for an identical retry, and ``201`` with
    ``supersedes`` set for a correction. Refusals raise ``OutcomeError``:
    ``unknown_request`` when no decision record exists (D-4), ``expired`` when
    the record is outside the retention window, or a validation kind from
    ``normalize``.
    """
    now = now or datetime.now(UTC)
    values = normalize(payload)
    digest = body_digest(values)
    raw_recorded_at = values["recorded_at"]
    recorded_at = (
        now
        if raw_recorded_at is None
        else _parse_time(raw_recorded_at, field="recorded_at")
    )
    # F42-2: a ``recorded_at`` in the future is accepted, not clamped. The
    # client is the only witness to when the outcome happened, and a skewed
    # clock is not evidence that the outcome is false; clamping would rewrite
    # the client's own record. The retention window is the only bound, and it
    # is applied here.
    if recorded_at < now - timedelta(days=retention_days):
        raise OutcomeError("expired", "recorded_at")

    with engine.begin() as connection:
        if not _decision_exists(
            connection,
            values["logical_request_id"],
            key_id=owner_key_id,
            project_id=owner_project_id,
            lineage_id=owner_lineage_id,
        ):
            raise OutcomeError("unknown_request", "logical_request_id")
        history = _history(
            connection, values["logical_request_id"], values["source"]
        )
        for row in history:
            if row.body_sha256 == digest:
                return 200, _row_to_dict(row)
        if len(history) >= max_records_per_request:
            raise OutcomeError("too_many_records")
        supersedes = history[-1].outcome_id if history else None
        outcome_id = str(uuid.uuid4())
        connection.execute(
            _OUTCOMES.insert().values(
                outcome_id=outcome_id,
                logical_request_id=values["logical_request_id"],
                source=values["source"],
                outcome=values["outcome"],
                error_class=values["error_class"],
                latency_ms=values["latency_ms"],
                attempts=values["attempts"],
                tokens_prompt=values["tokens_prompt"],
                tokens_completion=values["tokens_completion"],
                cost_usd=values["cost_usd"],
                cost_basis=values["cost_basis"],
                fallback_used=values["fallback_used"],
                user_signal=values["user_signal"],
                body_sha256=digest,
                supersedes=supersedes,
                recorded_at=recorded_at,
                created_at=now,
            )
        )
        stored = connection.execute(
            select(_OUTCOMES).where(_OUTCOMES.c.outcome_id == outcome_id)
        ).first()
    return 201, _row_to_dict(stored)


def records_for(
    engine: Any,
    logical_request_id: str,
    *,
    owner_key_id: str | None = None,
    owner_project_id: str | None = None,
    owner_lineage_id: str | None = None,
) -> list[dict[str, Any]]:
    """Every record for one request, newest first."""
    with engine.connect() as connection:
        if owner_key_id is not None or owner_project_id is not None:
            if owner_key_id is None or owner_project_id is None:
                return []
            owned_ids = _owned_request_ids(
                connection,
                key_id=owner_key_id,
                project_id=owner_project_id,
                lineage_id=owner_lineage_id,
            )
            if logical_request_id not in owned_ids:
                return []
        rows = connection.execute(
            select(_OUTCOMES)
            .where(_OUTCOMES.c.logical_request_id == logical_request_id)
            .order_by(
                _OUTCOMES.c.recorded_at.desc(),
                _OUTCOMES.c.created_at.desc(),
            )
        ).all()
    return [_row_to_dict(row) for row in rows]


def current_outcome(records: list[dict[str, Any]]) -> str:
    """The current answer, or ``unknown`` when nothing was reported (D-1)."""
    if not records:
        return "unknown"
    return str(records[0]["outcome"])


def query(
    engine: Any,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    outcome: str | None = None,
    limit: int = 100,
    offset: int = 0,
    owner_key_id: str | None = None,
    owner_project_id: str | None = None,
    owner_lineage_id: str | None = None,
) -> list[dict[str, Any]]:
    """A bounded, paginated read, newest first."""
    statement = select(_OUTCOMES)
    if owner_key_id is not None or owner_project_id is not None:
        if owner_key_id is None or owner_project_id is None:
            return []
    if since is not None:
        statement = statement.where(_OUTCOMES.c.recorded_at >= since)
    if until is not None:
        statement = statement.where(_OUTCOMES.c.recorded_at <= until)
    if outcome is not None:
        statement = statement.where(_OUTCOMES.c.outcome == outcome)
    statement = (
        statement.order_by(
            _OUTCOMES.c.recorded_at.desc(), _OUTCOMES.c.created_at.desc()
        )
        .limit(limit)
        .offset(offset)
    )
    with engine.connect() as connection:
        if owner_key_id is not None and owner_project_id is not None:
            owned_ids = _owned_request_ids(
                connection,
                key_id=owner_key_id,
                project_id=owner_project_id,
                lineage_id=owner_lineage_id,
            )
            if not owned_ids:
                return []
            statement = statement.where(
                _OUTCOMES.c.logical_request_id.in_(owned_ids)
            )
        rows = connection.execute(statement).all()
    return [_row_to_dict(row) for row in rows]


def current(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The current answer per ``(logical_request_id, source)``.

    Rows arrive newest first, so the first row seen for a key is its current
    record: a correction is always appended later than what it supersedes.
    """
    seen: set[tuple[str, str]] = set()
    latest: list[dict[str, Any]] = []
    for row in rows:
        key = (str(row["logical_request_id"]), str(row["source"]))
        if key in seen:
            continue
        seen.add(key)
        latest.append(row)
    return latest


def aggregate(
    engine: Any,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    owner_key_id: str | None = None,
    owner_project_id: str | None = None,
    owner_lineage_id: str | None = None,
) -> dict[str, Any]:
    """Read-time aggregate over *decisions*, not over outcome rows (D-6).

    The decision record is the denominator's anchor: a decision with no outcome
    reads as ``unknown`` and stays in the denominator, which is what makes
    "``unknown`` is never excluded from a denominator" true (section 1.1).
    Counting only outcome rows would quietly drop every request nobody
    reported and flatter the success rate.
    """
    with engine.connect() as connection:
        statement = select(
            _ROUTE_DECISION.c.logical_request_id,
            _ROUTE_DECISION.c.created_at,
        )
        if since is not None:
            statement = statement.where(_ROUTE_DECISION.c.created_at >= since)
        if until is not None:
            statement = statement.where(_ROUTE_DECISION.c.created_at <= until)
        if owner_key_id is not None or owner_project_id is not None:
            if owner_key_id is None or owner_project_id is None:
                return {
                    "format": 1,
                    "records": 0,
                    "counts": {name: 0 for name in sorted(OUTCOMES)},
                    "success_numerator": 0,
                    "denominator": 0,
                    "success_rate": None,
                }
            owned_ids = _owned_request_ids(
                connection,
                key_id=owner_key_id,
                project_id=owner_project_id,
                lineage_id=owner_lineage_id,
            )
            if not owned_ids:
                return {
                    "format": 1,
                    "records": 0,
                    "counts": {name: 0 for name in sorted(OUTCOMES)},
                    "success_numerator": 0,
                    "denominator": 0,
                    "success_rate": None,
                }
            statement = statement.where(
                _ROUTE_DECISION.c.logical_request_id.in_(owned_ids)
            )
        decisions = connection.execute(statement).all()
        outcome_statement = select(_OUTCOMES)
        if owner_key_id is not None and owner_project_id is not None:
            outcome_statement = outcome_statement.where(
                _OUTCOMES.c.logical_request_id.in_(owned_ids)
            )
        rows = connection.execute(outcome_statement).all()

    newest: dict[str, Any] = {}
    for row in rows:
        previous = newest.get(row.logical_request_id)
        stamp = (
            _as_utc(row.recorded_at) or row.recorded_at,
            _as_utc(row.created_at) or row.created_at,
        )
        if previous is None:
            newest[row.logical_request_id] = row
            continue
        prior = (
            _as_utc(previous.recorded_at) or previous.recorded_at,
            _as_utc(previous.created_at) or previous.created_at,
        )
        if stamp > prior:
            newest[row.logical_request_id] = row

    counts = {name: 0 for name in sorted(OUTCOMES)}
    for decision in decisions:
        row = newest.get(decision.logical_request_id)
        name = "unknown" if row is None else str(row.outcome)
        counts[name] = counts.get(name, 0) + 1
    total = len(decisions)
    success = counts["success"]
    return {
        "format": 1,
        "records": total,
        "counts": counts,
        "success_numerator": success,
        "denominator": total,
        "unknown": counts["unknown"],
        "success_rate": (success / total) if total else None,
    }


def export_jsonl(engine: Any, *, limit: int = 10_000) -> str:
    """Metadata-only export. Content fields do not exist to export (section 4)."""
    rows = query(engine, limit=limit)
    lines = [json.dumps(row, sort_keys=True) for row in rows]
    return "\n".join(lines) + ("\n" if lines else "")


def sweep_expired(
    engine: Any,
    *,
    now: datetime | None = None,
    retention_days: int = DEFAULT_RETENTION_DAYS,
) -> int:
    """Retention sweep for outcomes, honouring D-5.

    Phase 34's ``memory.lifecycle.sweep_expired`` is the machinery; this is the
    same caller-driven function shape over the same ``_as_utc`` helper, so no
    second scheduler is introduced. Expiry deletes the outcome row and leaves
    the decision record intact, so the request reads as ``unknown`` -- which is
    the truth.
    """
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=retention_days)
    removed = 0
    with engine.begin() as connection:
        rows = connection.execute(select(_OUTCOMES)).all()
        for row in rows:
            recorded_at = _as_utc(row.recorded_at)
            if recorded_at is not None and recorded_at < cutoff:
                connection.execute(
                    _OUTCOMES.delete().where(
                        _OUTCOMES.c.outcome_id == row.outcome_id
                    )
                )
                removed += 1
    return removed


__all__ = [
    "CONTENT_FIELDS",
    "DEFAULT_MAX_RECORDS_PER_REQUEST",
    "DEFAULT_RETENTION_DAYS",
    "DEFAULT_SOURCE",
    "ERROR_CLASSES",
    "OUTCOMES",
    "USER_SIGNALS",
    "OutcomeError",
    "aggregate",
    "body_digest",
    "current",
    "current_outcome",
    "export_jsonl",
    "normalize",
    "query",
    "record",
    "records_for",
    "sweep_expired",
]
