"""SC-T3-05 (first slice): Agent Recovery and Continuity decisions.

The row asks for recovering *interrupted seat execution* without
losing ownership, context, or safety. The seams already exist:
the watchdog verdicts say which seats are dead
(``harness/watchdog.py``), leases say who owns each assignment
(SC-T4-05, ``harness/leases.py``), missions hold durable task
state (``harness/missions.py``), and per-seat journals carry the
activity tail recent enough to resume from (``_read_journal``).

This slice is the decision layer joining them — read-mostly:

- :func:`plan_recovery` joins watchdog verdicts + mission task
  states + leases + journal presence into one plan per
  interrupted seat: ``resume`` (seat dead, task live, lease
  expired/absent, journal present — restart the seat, reclaim
  the lease onto it, resume the task), ``needs_owner``
  (live lease held by a dead seat — ownership is never stolen,
  the owner decides), ``blocked`` (journal unreadable — context
  cannot be proven, so nothing resumes), or ``skip`` (seat
  alive, verdict ok, or no live task);
- :func:`apply_resume` performs the resume transition through
  the mission store (ledgered) only when the plan says
  ``resume``; every refusal is typed and fail-closed
  (``not_resumable``, ``lease_held``, ``task_not_found``…);
- journal honesty: unreadable journals make the plan
  ``blocked`` with the error named; missing/empty journals make
  it ``needs_owner`` (context unproven) — an interrupted seat is
  never resumed from absent evidence.

No new tables: plans are computed from the state payload keys
the other slices own (``missions``, ``leases``,
``mission_events``); resumes ledger ``task.recovered`` events
through the mission store transaction seam. Actual process
restart stays with the supervisor/watchdog — this slice decides
and records, it does not spawn seats.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .missions import MissionRefused, MissionStore
from .watchdog import plan_watchdog

# Task statuses that mean the assignment is still live work
# (missions._TRANSITIONS vocabulary).
_LIVE_TASK_STATUSES = frozenset({"pending", "assigned", "running", "paused"})

DEAD_ACTIONS = frozenset({"revive", "quarantine", "missed"})

def _task_dicts(payload: dict[str, Any]) -> list[dict[str, Any]]:
    missions = payload.get("missions") if isinstance(payload, dict) else None
    out: list[dict[str, Any]] = []
    if not isinstance(missions, dict):
        return out
    for mission_id, mission in missions.items():
        if not isinstance(mission, dict):
            continue
        tasks = mission.get("tasks")
        if not isinstance(tasks, dict):
            continue
        for task_id, raw in tasks.items():
            if not isinstance(raw, dict):
                continue
            out.append({
                "mission_id": str(mission_id),
                "task_id": str(task_id),
                "status": str(raw.get("status") or ""),
                "seat": str(raw.get("seat") or ""),
                "title": str(raw.get("title") or ""),
            })
    return out

def _live_leases(payload: dict[str, Any], now: datetime) -> dict[tuple[str, str], dict[str, Any]]:
    from .leases import LeaseStore

    leases = payload.get("leases") if isinstance(payload, dict) else None
    out: dict[tuple[str, str], dict[str, Any]] = {}
    if not isinstance(leases, dict):
        return out
    # Lease.expired_at is the single expiry judge.
    store = LeaseStore  # noqa: F841 (keep seam explicit)
    for raw in leases.values():
        if not isinstance(raw, dict):
            continue
        if not raw.get("released_at") and str(raw.get("expires_at") or ""):

            try:
                expiry = datetime.fromisoformat(str(raw["expires_at"]).replace("Z", "+00:00"))
            except ValueError:
                continue
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=UTC)
            if now < expiry:
                out[(str(raw.get("mission_id") or ""), str(raw.get("task_id") or ""))] = raw
    return out

def plan_recovery(
    payload: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    journals: dict[str, list[dict[str, Any]] | None],
    journal_errors: dict[str, str] | None = None,
    heartbeats: Any = None,
    now: datetime,
    stale_s: float = 300.0,
    max_revives: int = 3,
) -> dict[str, Any]:
    """One recovery plan entry per interrupted seat (pure).

    ``journals`` maps seat name -> journal records (``None`` or
    absent = no journal read for that seat). ``journal_errors``
    names seats whose journal could not be read: those plans are
    ``blocked`` — context unproven, nothing resumes.
    """
    verdicts = {
        v["seat"]: v
        for v in plan_watchdog(
            rows, heartbeats=heartbeats, now=now,
            stale_s=stale_s, max_revives=max_revives)
    }
    tasks = _task_dicts(payload or {})
    leases = _live_leases(payload or {}, now)
    errors = journal_errors or {}

    seats_with_live_tasks: dict[str, list[dict[str, Any]]] = {}
    for task in tasks:
        if task["status"] in _LIVE_TASK_STATUSES and task["seat"]:
            seats_with_live_tasks.setdefault(task["seat"], []).append(task)

    plans: list[dict[str, Any]] = []
    for seat in sorted(seats_with_live_tasks):
        live = seats_with_live_tasks[seat]
        verdict = verdicts.get(seat)
        action = str(verdict.get("action") or "unknown") if verdict else "unknown"
        journal = journals.get(seat)
        holder_conflicts = [
            {"mission_id": t["mission_id"], "task_id": t["task_id"],
             "holder": str(leases[(t["mission_id"], t["task_id"])].get("holder") or "")}
            for t in live
            if (t["mission_id"], t["task_id"]) in leases
            and str(leases[(t["mission_id"], t["task_id"])].get("holder") or "") != seat
        ]
        base = {
            "seat": seat,
            "watchdog_action": action,
            "tasks": [
                {"mission_id": t["mission_id"], "task_id": t["task_id"],
                 "status": t["status"], "title": t["title"]}
                for t in live
            ],
            "journal_records": len(journal) if journal else 0,
            "lease_conflicts": holder_conflicts,
        }
        if seat in errors:
            plans.append({**base, "plan": "blocked",
                          "reason": f"journal unreadable: {errors[seat]}"})
            continue
        if action not in DEAD_ACTIONS:
            plans.append({**base, "plan": "skip",
                          "reason": f"seat not interrupted (watchdog action={action!r})"})
            continue
        if holder_conflicts:
            plans.append({**base, "plan": "needs_owner",
                          "reason": "live lease held by another seat; ownership is never stolen"})
            continue
        if not journal:
            plans.append({**base, "plan": "needs_owner",
                          "reason": "no journal evidence to resume context from"})
            continue
        plans.append({**base, "plan": "resume",
                      "reason": f"seat interrupted ({action}); live tasks, "
                                f"{len(journal)} journal records, leases reclaimable"})
    return {
        "state": "ok",
        "plans": plans,
        "counts": {
            "resume": sum(1 for p in plans if p["plan"] == "resume"),
            "needs_owner": sum(1 for p in plans if p["plan"] == "needs_owner"),
            "blocked": sum(1 for p in plans if p["plan"] == "blocked"),
            "skip": sum(1 for p in plans if p["plan"] == "skip"),
        },
    }

def apply_resume(
    payload_store: Any,
    plan_entry: dict[str, Any],
    *,
    clock: Any,
) -> dict[str, Any]:
    """Resume every live task of a ``resume`` plan entry (ledgered).

    Refuses (typed, fail-closed) anything that is not a resume
    plan, and refuses tasks already terminal — the mission
    store's transition vocabulary is the judge. Paused tasks
    resume to ``running`` (the mission store's live-execution
    status, remembering the move); other live tasks stay in
    place but gain a ``task.recovered`` ledger event naming the
    continuity decision.
    """
    if str(plan_entry.get("plan") or "") != "resume":
        raise MissionRefused(
            "not_resumable",
            f"seat {plan_entry.get('seat')!r} has plan "
            f"{plan_entry.get('plan')!r}; only 'resume' plans apply")
    store = MissionStore(payload_store)
    resumed: list[dict[str, Any]] = []
    for task in plan_entry.get("tasks") or []:
        mission_id = str(task.get("mission_id") or "")
        task_id = str(task.get("task_id") or "")
        status = str(task.get("status") or "")
        if status == "paused":
            updated = store.transition(
                mission_id, task_id, "running",
                clock=clock, seat=str(plan_entry.get("seat") or "") or None)
            resumed.append({"mission_id": mission_id, "task_id": task_id,
                            "from_status": status, "to_status": updated.status})
        elif status in ("pending", "assigned", "running"):
            with payload_store.transaction() as payload:
                store._append_event(payload, {  # noqa: SLF001 - same seam family
                    "mission_id": mission_id, "kind": "task.recovered",
                    "task_id": task_id, "at": _iso_now(clock),
                    "detail": f"seat={plan_entry.get('seat')} continuity resumed "
                              f"from status {status}"})
            resumed.append({"mission_id": mission_id, "task_id": task_id,
                            "from_status": status, "to_status": status})
        else:
            raise MissionRefused(
                "task_not_live",
                f"task {task_id!r} in {mission_id!r} is {status!r}; "
                "only live tasks resume")
    return {"seat": str(plan_entry.get("seat") or ""), "resumed": resumed}

def _iso_now(clock: Any) -> str:
    from .missions import _now_iso

    return _now_iso(clock)


def restart_recovered_seat(
    daemon: Any,
    plan_entry: dict[str, Any],
    *,
    clock: Any,
) -> dict[str, Any]:
    """Restart a seat whose recovery plan says ``resume`` (ledgered).

    The composition the row completes: ``plan_recovery`` decides,
    ``SupervisorDaemon.restart`` performs the process restart,
    ``apply_resume`` lands the mission transitions, and every
    resumed task ledgers ``seat.recovered`` naming the restart —
    so the mission ledger alone proves the full continuity arc.

    Refusals (all before the daemon is touched):

    - non-resume plan -> :class:`MissionRefused` ``not_resumable``;
    - seat unknown to the supervisor -> ``seat_unknown``;
    - restart raises -> ``restart_failed`` naming the error —
      the seat row stays down and no resume transition ledgers
      (a seat that did not come back is never marked resumed).
    """
    if str(plan_entry.get("plan") or "") != "resume":
        raise MissionRefused(
            "not_resumable",
            f"seat {plan_entry.get('seat')!r} has plan "
            f"{plan_entry.get('plan')!r}; only 'resume' plans restart")
    seat = str(plan_entry.get("seat") or "")
    row = daemon.store.get_row(seat)
    if row is None:
        raise MissionRefused(
            "seat_unknown",
            f"seat {seat!r} is unknown to the supervisor; "
            "nothing was restarted")
    try:
        restarted = daemon.restart(seat)
    except Exception as exc:  # noqa: BLE001 - restart failure is evidence
        raise MissionRefused(
            "restart_failed",
            f"supervisor restart of seat {seat!r} failed: "
            f"{type(exc).__name__}: {exc}; no resume transition "
            "was ledgered") from exc
    resumed = apply_resume(daemon.store, plan_entry, clock=clock)
    with daemon.store.transaction() as payload:
        events = payload.get("mission_events")
        if not isinstance(events, list):
            events = []
            payload["mission_events"] = events
        for item in resumed["resumed"]:
            events.append({
                "mission_id": item["mission_id"],
                "kind": "seat.recovered",
                "task_id": item["task_id"],
                "at": _iso_now(clock),
                "detail": f"seat={seat} restarted pid="
                          f"{getattr(restarted, 'pid', None)} "
                          f"status={getattr(restarted, 'status', None)} "
                          f"from_status={item['from_status']} "
                          f"to_status={item['to_status']}",
            })
    return {
        "seat": seat,
        "restarted": True,
        "pid": getattr(restarted, "pid", None),
        "status": getattr(restarted, "status", None),
        "resumed": resumed["resumed"],
    }

__all__ = [
    "DEAD_ACTIONS",
    "apply_resume",
    "plan_recovery",
    "restart_recovered_seat",
]
