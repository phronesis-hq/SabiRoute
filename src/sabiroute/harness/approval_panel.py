"""SC-T6-04 (UI remainder): the Human Approval and Intervention Centre panel.

The queue slice (PR #214) built typed request/answer/TTL rows;
the gate slice (PR #222) made ``connect --exec`` consume them;
the answer endpoint records owner decisions. What remained is
the centre itself: one read model the owner (or a UI rendering
it) uses to review sensitive agent actions and intervene.

This module is the pure read/write decision layer for that
panel:

- :func:`panel_view` shapes the queue for display: pending rows
  first (oldest first — the longest-waiting request is the most
  urgent), then recently decided rows newest-first; every row is
  annotated with its live state (``pending`` / ``expired`` /
  ``answered``) computed against ``now`` — expired pendings are
  shown as expired, never as answerable;
- :func:`plan_panel_answer` delegates to the queue's closed
  vocabulary (:func:`approvals.plan_answer`) but pre-checks the
  expiry the queue already enforces, so the panel refuses with
  one typed code (``request_expired``, HTTP 409 at the route)
  instead of a half-granted answer;
- :func:`sweep_expired` marks stale pendings ``expired`` in the
  stored rows (the panel's one recorded mutation besides
  answers) so the queue the gate reads never carries zombie
  pendings.

State honesty: a missing/unreadable queue is ``state: unknown``
with an empty board — the panel never renders "all clear" from
absent evidence. No new tables; rows live in the state payload
key ``pending_approvals`` as before.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .approvals import ApprovalRefused, plan_answer


def _parse_ts(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed

def _is_expired(row: dict[str, Any], now: datetime) -> bool:
    if str(row.get("status") or "pending") != "pending":
        return False
    expires = _parse_ts(str(row.get("expires_at") or ""))
    return expires is None or now >= expires

def _annotated(row: dict[str, Any], now: datetime) -> dict[str, Any]:
    out = dict(row)
    status = str(row.get("status") or "pending")
    if status == "pending" and _is_expired(row, now):
        out["panel_state"] = "expired"
    elif status == "pending":
        out["panel_state"] = "pending"
    else:
        out["panel_state"] = "answered"
    return out

def panel_view(
    queue: list[dict[str, Any]] | None,
    *,
    now: datetime,
    recent_limit: int = 20,
) -> dict[str, Any]:
    """Shape the intervention-centre board (pure).

    ``pending``: live pendings oldest-first. ``expired``: pendings
    past TTL (shown, never answerable). ``recent``: decided rows
    newest-first, capped at ``recent_limit``. ``queue=None`` means
    the evidence could not be read: ``state: unknown``.
    """
    if queue is None:
        return {
            "state": "unknown",
            "pending": [], "expired": [], "recent": [],
            "counts": {"pending": 0, "expired": 0, "total": 0},
        }
    pending: list[dict[str, Any]] = []
    expired: list[dict[str, Any]] = []
    decided: list[dict[str, Any]] = []
    for row in queue:
        if not isinstance(row, dict):
            continue
        status = str(row.get("status") or "pending")
        if status == "pending":
            (expired if _is_expired(row, now) else pending).append(_annotated(row, now))
        elif status == "expired":
            expired.append(_annotated(row, now))
        else:
            decided.append(_annotated(row, now))
    pending.sort(key=lambda r: str(r.get("requested_at") or ""))
    decided.sort(
        key=lambda r: str(r.get("answered_at") or r.get("requested_at") or ""),
        reverse=True)
    return {
        "state": "ok",
        "pending": pending,
        "expired": expired,
        "recent": decided[:recent_limit],
        "counts": {
            "pending": len(pending),
            "expired": len(expired),
            "total": len(queue),
        },
    }

def plan_panel_answer(
    row: dict[str, Any],
    answer: str,
    *,
    answered_by: str = "owner",
    now: datetime,
) -> dict[str, Any]:
    """Decide one panel answer, refusing expired rows by name.

    Delegates the closed vocabulary to ``approvals.plan_answer``;
    an expired pending refuses ``request_expired`` before any
    answer is recorded — fail-closed, never a half-grant.
    """
    from .approvals import ApprovalRequest

    request = ApprovalRequest.from_dict(row)
    if request.status == "pending" and _is_expired(row, now):
        raise ApprovalRefused(
            "request_expired",
            f"approval request {request.request_id!r} expired at "
            f"{request.expires_at}; expired requests never grant")
    decided = plan_answer(request, answer, answered_by=answered_by, now=now)
    return decided.as_dict()

def sweep_expired(
    queue: list[dict[str, Any]], *, now: datetime
) -> tuple[list[dict[str, Any]], list[str]]:
    """Mark stale pendings ``expired`` in place; return (queue, ids)."""
    swept: list[str] = []
    for row in queue or []:
        if not isinstance(row, dict):
            continue
        if _is_expired(row, now):
            row["status"] = "expired"
            swept.append(str(row.get("request_id") or ""))
    return queue, swept

__all__ = [
    "panel_view",
    "plan_panel_answer",
    "sweep_expired",
]
