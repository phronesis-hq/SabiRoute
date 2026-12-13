"""SC-T6-04 (seat-protocol slice): the permission-request queue.

A seat (or a sensitive action on its behalf) raises a typed
permission request; the owner answers it on the row —
``allow-once``, ``allow-session``, or ``deny`` — and every
request/answer is a ledger event. The queue is fail-closed:
an unanswered request past its TTL is ``expired`` and never
silently grants anything, and the answer vocabulary is closed.

This core is the pure decision layer over the queue rows stored
in the supervisor state payload (``pending_approvals`` — no new
tables; the SC-T1-05 For You digest already reads this shape):

- :func:`plan_request` validates and stamps a new row;
- :func:`plan_answer` decides one answer (owner actions only —
  an expired row refuses with ``request_expired``, never grants);
- :func:`expire_stale` sweeps rows past TTL to ``expired``;
- :func:`live_rows` is the digest-visible pending list.

Answers are decisions, not executions: ``allow-once``/
``allow-session`` record the owner's grant on the row; the caller
(the seat protocol / CLI) acts on it and ledgers the event.
This module never spawns, never contacts a seat.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

#: Closed answer vocabulary (SC-T6-04 row).
ANSWERS = ("allow-once", "allow-session", "deny")

#: Fail-closed default TTL for an unanswered request.
DEFAULT_TTL_S = 900.0

_TERMINAL = frozenset({"allow-once", "allow-session", "deny", "expired"})

class ApprovalRefused(Exception):
    """Typed refusal for approval-queue operations."""

    def __init__(self, code: str, reason: str, **extra: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.extra = extra

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, **self.extra}

def _parse_ts(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)

def _stamp(moment: datetime | str | None) -> str:
    if isinstance(moment, str):
        return moment
    return (moment or datetime.now(UTC)).isoformat()

@dataclass(frozen=True)
class ApprovalRequest:
    """One typed queue row."""

    request_id: str
    seat: str
    project: str
    action: str
    detail: str
    status: str = "pending"
    requested_at: str = ""
    expires_at: str = ""
    answered_at: str = ""
    answer: str = ""
    answered_by: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "seat": self.seat,
            "project": project_or(self),
            "action": self.action,
            "detail": self.detail,
            "status": self.status,
            "requested_at": self.requested_at,
            "expires_at": self.expires_at,
            "answered_at": self.answered_at,
            "answer": self.answer,
            "answered_by": self.answered_by,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ApprovalRequest:
        return cls(
            request_id=str(data.get("request_id") or ""),
            seat=str(data.get("seat") or data.get("name") or ""),
            project=str(data.get("project") or "unknown"),
            action=str(data.get("action") or ""),
            detail=str(data.get("detail") or ""),
            status=str(data.get("status") or "pending"),
            requested_at=str(data.get("requested_at") or ""),
            expires_at=str(data.get("expires_at") or ""),
            answered_at=str(data.get("answered_at") or ""),
            answer=str(data.get("answer") or ""),
            answered_by=str(data.get("answered_by") or ""),
        )

def project_or(req: ApprovalRequest) -> str:
    return req.project

def request_id_for(seat: str, action: str, requested_at: str) -> str:
    raw = f"{seat}\x1f{action}\x1f{requested_at}".encode()
    return hashlib.sha256(raw).hexdigest()[:16]

def plan_request(
    *,
    seat: str,
    project: str,
    action: str,
    detail: str = "",
    ttl_s: float = DEFAULT_TTL_S,
    now: datetime | str | None = None,
) -> ApprovalRequest:
    """Validate and stamp a new pending request row.

    Refusals (typed): ``usage`` (missing seat/action). The row is
    always ``pending`` with a fail-closed expiry — nothing is
    granted by creation.
    """
    if not seat:
        raise ApprovalRefused("usage", "approval request requires a seat")
    if not action:
        raise ApprovalRefused("usage", "approval request requires an action")
    if ttl_s <= 0:
        raise ApprovalRefused("usage", "approval TTL must be positive")
    stamp = _stamp(now)
    moment = _parse_ts(stamp) or datetime.now(UTC)
    return ApprovalRequest(
        request_id=request_id_for(seat, action, stamp),
        seat=seat, project=project or "unknown", action=action,
        detail=detail or action,
        requested_at=stamp,
        expires_at=(moment + timedelta(seconds=ttl_s)).isoformat(),
    )

def plan_answer(
    request: ApprovalRequest,
    answer: str,
    *,
    answered_by: str = "owner",
    now: datetime | str | None = None,
) -> ApprovalRequest:
    """Decide one owner answer on a pending row.

    Refusals (typed): ``unknown_answer`` (outside the closed
    vocabulary), ``already_answered`` (terminal rows never
    re-answer), ``request_expired`` (past TTL — fail closed,
    never grants).
    """
    if answer not in ANSWERS:
        raise ApprovalRefused(
            "unknown_answer",
            f"answer {answer!r} is outside the vocabulary {ANSWERS}; "
            "refusing rather than guessing an owner intent",
        )
    if request.status in _TERMINAL:
        raise ApprovalRefused(
            "already_answered",
            f"request {request.request_id!r} is already {request.status}",
        )
    stamp = _stamp(now)
    moment = _parse_ts(stamp) or datetime.now(UTC)
    expires = _parse_ts(request.expires_at)
    if expires is not None and moment >= expires:
        raise ApprovalRefused(
            "request_expired",
            f"request {request.request_id!r} expired at "
            f"{request.expires_at}; fail-closed, no grant recorded",
        )
    return ApprovalRequest(
        request_id=request.request_id, seat=request.seat,
        project=request.project, action=request.action,
        detail=request.detail, status=answer,
        requested_at=request.requested_at, expires_at=request.expires_at,
        answered_at=stamp, answer=answer, answered_by=answered_by,
    )

def expire_stale(
    rows: list[dict[str, Any]], *, now: datetime | str | None = None
) -> tuple[list[dict[str, Any]], list[str]]:
    """Sweep pending rows past TTL to ``expired`` (fail closed).

    Returns ``(rows, expired_ids)``; rows are plain dicts the
    caller writes back and ledgers.
    """
    moment = _parse_ts(_stamp(now)) or datetime.now(UTC)
    out: list[dict[str, Any]] = []
    expired: list[str] = []
    for row in rows or []:
        current = dict(row)
        if str(current.get("status") or "pending") == "pending":
            expires = _parse_ts(current.get("expires_at"))
            if expires is not None and moment >= expires:
                current["status"] = "expired"
                current["answered_at"] = moment.isoformat()
                current["answered_by"] = "system"
                expired.append(str(current.get("request_id") or ""))
        out.append(current)
    return out, expired

def live_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pending rows only — the digest-visible queue."""
    return [
        dict(r) for r in rows or []
        if str(r.get("status") or "pending") == "pending"
    ]

__all__ = [
    "ANSWERS",
    "DEFAULT_TTL_S",
    "ApprovalRefused",
    "ApprovalRequest",
    "expire_stale",
    "live_rows",
    "plan_answer",
    "plan_request",
    "request_id_for",
]
