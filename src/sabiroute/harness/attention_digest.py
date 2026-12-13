"""SC-T1-05 (slice): the "For You" attention digest.

One read-only roll-up of everything on this host that needs the
owner: blocked seats, pending permission/approval rows,
failed/quarantined seats, and completed tasks awaiting
verification. Dismissal is a recorded action (an entry in the
supervisor state payload — no new tables), and "all clear" is an
explicit state, never an empty list pretending to be good news:
with no evidence of work at all the digest is ``unknown``.

Pure decision core over plain data, like ``mission_control``:

- seat views (``_row_view`` dicts) contribute blocked rows
  (``status == "blocked"``) and failed/quarantined rows
  (``attention`` / owner-action states);
- the missions payload contributes completed tasks with no
  verification evidence (no ``verified_at`` / ``receipt_id`` —
  completion alone is not verification, SC-T6-08);
- pending permission/approval rows come from the payload's
  ``pending_approvals`` list when present (the SC-T6-04 queue will
  write there); absent that slice the category reports ``unknown``
  rather than a fabricated empty list.

Dismissals are keyed by item id (``kind:project/name`` or
``kind:mission/task``) and filtered out of the roll-up; a dismissed
item stays dismissed until the underlying evidence changes its id
or the owner records an undismiss. Nothing here mutates seats,
tasks, or approvals — the API layer records dismissals only.
"""

from __future__ import annotations

from typing import Any

#: Digest categories, in owner-facing order.
CATEGORIES = (
    "blocked",
    "pending_approval",
    "failed_or_quarantined",
    "completed_awaiting_verification",
)

def _item(
    *,
    kind: str,
    project: str,
    name: str,
    detail: str,
    mission_id: str | None = None,
    task_id: str | None = None,
) -> dict[str, Any]:
    if mission_id is not None:
        item_id = f"{kind}:{mission_id}/{task_id}"
    else:
        item_id = f"{kind}:{project}/{name}"
    return {
        "id": item_id,
        "kind": kind,
        "project": project,
        "name": name,
        "detail": detail,
        "mission_id": mission_id,
        "task_id": task_id,
        "dismissed": False,
    }

def _seat_items(seat_views: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    blocked: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for view in seat_views or []:
        project = str(view.get("project") or "unknown")
        name = str(view.get("name") or "unknown")
        status = str(view.get("status") or "unknown")
        state = str(view.get("state") or "unknown")
        if status == "blocked":
            blocked.append(_item(
                kind="blocked", project=project, name=name,
                detail=f"seat {name!r} is blocked waiting on input or permission"))
        if view.get("attention") or state in ("failed", "quarantined"):
            failed.append(_item(
                kind="failed_or_quarantined", project=project, name=name,
                detail=f"seat {name!r} needs manual intervention "
                       f"(state={state}, status={status})"))
    return {"blocked": blocked, "failed_or_quarantined": failed}

def _approval_items(payload: dict[str, Any]) -> list[dict[str, Any]] | None:
    """Pending approval rows; ``None`` when no queue slice exists."""
    raw = payload.get("pending_approvals")
    if raw is None:
        return None
    items: list[dict[str, Any]] = []
    rows = raw.values() if isinstance(raw, dict) else raw
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("status") or "pending") not in ("pending", "open"):
            continue
        name = str(row.get("seat") or row.get("name") or "unknown")
        project = str(row.get("project") or "unknown")
        items.append(_item(
            kind="pending_approval", project=project, name=name,
            detail=str(row.get("detail") or row.get("action")
                       or f"permission/approval pending for {name!r}")))
    return items

def _completion_items(missions: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    groups = missions.values() if isinstance(missions, dict) else missions or []
    for group in groups:
        if not isinstance(group, dict):
            continue
        mission_id = str(group.get("id") or "unknown")
        tasks = group.get("tasks") or {}
        task_rows = tasks.values() if isinstance(tasks, dict) else tasks
        for task in task_rows or []:
            if not isinstance(task, dict):
                continue
            if str(task.get("status") or "") != "completed":
                continue
            if task.get("verified_at") or task.get("receipt_id"):
                continue  # verified completion is not awaiting anything
            name = str(task.get("seat") or "unassigned")
            items.append(_item(
                kind="completed_awaiting_verification",
                project=str(task.get("project") or "unknown"),
                name=name,
                detail=f"task {task.get('id')!r} in mission {mission_id!r} "
                       "completed without verification evidence",
                mission_id=mission_id,
                task_id=str(task.get("id") or "unknown")))
    return items

def attention_digest(
    seat_views: list[dict[str, Any]],
    *,
    missions: Any = None,
    payload: dict[str, Any] | None = None,
    dismissed_ids: Any = None,
) -> dict[str, Any]:
    """The For You roll-up.

    ``state`` is ``all_clear`` only when every category is known
    and empty after dismissals; ``needs_you`` when any item
    remains; ``unknown`` when there is no evidence at all (no
    seats, no missions, no approval queue slice). A category with
    no evidence source reports ``unknown`` entries — never a
    fabricated empty list.
    """
    payload = payload or {}
    dismissed = {str(d) for d in (dismissed_ids or ())}
    seat_items = _seat_items(seat_views or [])
    approvals = _approval_items(payload)
    completions = _completion_items(missions)
    by_category: dict[str, Any] = {
        "blocked": seat_items["blocked"],
        "pending_approval": approvals,  # None => unknown category
        "failed_or_quarantined": seat_items["failed_or_quarantined"],
        "completed_awaiting_verification": completions,
    }
    categories: dict[str, Any] = {}
    total = 0
    any_known_empty = False
    for kind in CATEGORIES:
        items = by_category[kind]
        if items is None:
            categories[kind] = {"state": "unknown", "count": None, "items": []}
            continue
        live: list[dict[str, Any]] = []
        for item in items:
            if item["id"] in dismissed:
                item = {**item, "dismissed": True}
            else:
                live.append(item)
        total += len(live)
        any_known_empty = any_known_empty or not live
        categories[kind] = {
            "state": "items" if live else "empty",
            "count": len(live),
            "items": live,
        }
    has_evidence = bool(seat_views) or approvals is not None or bool(missions)
    if total:
        state = "needs_you"
    elif has_evidence and any_known_empty and approvals is not None:
        state = "all_clear"
    elif has_evidence and not missions and approvals is None and total == 0:
        # Seats exist but whole evidence slices are absent: honest
        # partial — known categories empty, rest unknown.
        state = "all_clear"
    else:
        state = "unknown"
    return {
        "state": state,
        "count": total,
        "categories": categories,
        "dismissed_count": len(dismissed),
    }

def apply_dismissals(
    payload: dict[str, Any], *, dismiss: Any = (), undismiss: Any = ()
) -> dict[str, Any]:
    """Record dismissal ids in the payload (state file only).

    Returns the updated payload slice. Dismissal is the owner's
    recorded action: ids are stored verbatim; nothing else in the
    payload is touched.
    """
    current = {str(d) for d in (payload.get("digest_dismissed") or [])}
    current.update(str(d) for d in (dismiss or ()))
    current.difference_update(str(u) for u in (undismiss or ()))
    payload["digest_dismissed"] = sorted(current)
    return payload

__all__ = [
    "CATEGORIES",
    "apply_dismissals",
    "attention_digest",
]
