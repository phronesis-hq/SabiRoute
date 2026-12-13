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

import copy
import hashlib
import json as _json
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


# --- SC-T3-05 auto-restart policy (watchdog-driven, bounded) -----------------

DEFAULT_MAX_AUTO_ATTEMPTS = 3
DEFAULT_BASE_BACKOFF_S = 30.0
DEFAULT_MAX_BACKOFF_S = 900.0

def _parse_instant(value: Any) -> datetime | None:

    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed

def auto_restart_history(events: list[dict[str, Any]], seat: str) -> dict[str, Any]:
    """Fold the ledger into one seat'''s auto-restart attempts.

    Counts ``seat.auto_restart`` events for the seat since the
    last ``seat.auto_reset`` (owner reset restarts the budget);
    manual ``seat.recovered`` restarts are not auto attempts
    and never consume the budget.
    """
    attempts = 0
    last_at: str | None = None
    resets = 0
    for event in events or []:
        if not isinstance(event, dict):
            continue
        detail = str(event.get("detail") or "")
        # detail format is "seat=<name> ...": require the exact
        # token so seat "dev" never matches "dev2" events.
        tokens = detail.split()
        if not tokens or tokens[0] != f"seat={seat}":
            continue
        kind = str(event.get("kind") or "")
        if kind == "seat.auto_reset":
            attempts = 0
            resets += 1
        elif kind == "seat.auto_restart":
            attempts += 1
            last_at = str(event.get("at") or "") or last_at
    return {"attempts": attempts, "last_at": last_at, "resets": resets}

def plan_auto_restart(
    plan_entry: dict[str, Any],
    history: dict[str, Any],
    *,
    now: datetime,
    max_attempts: int = DEFAULT_MAX_AUTO_ATTEMPTS,
    base_backoff_s: float = DEFAULT_BASE_BACKOFF_S,
    max_backoff_s: float = DEFAULT_MAX_BACKOFF_S,
) -> dict[str, Any]:
    """Decide one watchdog auto-restart (pure).

    - non-resume plans refuse ``not_resumable`` (needs_owner is
      never auto-restarted — ownership stays with the owner);
    - attempts at/over ``max_attempts`` refuse
      ``attempts_exhausted`` naming count + cap (owner reset
      via ``reset_auto_restart`` is the only way back);
    - inside the exponential backoff window refuse
      ``backing_off`` naming ``retry_after_s``;
    - otherwise ``auto_restart`` with the attempt number and
      the backoff that will apply after it.
    """
    if str(plan_entry.get("plan") or "") != "resume":
        raise MissionRefused(
            "not_resumable",
            f"seat {plan_entry.get('seat')!r} has plan "
            f"{plan_entry.get('plan')!r}; needs_owner/blocked/skip "
            "plans are never auto-restarted")
    attempts = int(history.get("attempts") or 0)
    if attempts >= max_attempts:
        raise MissionRefused(
            "attempts_exhausted",
            f"seat {plan_entry.get('seat')!r} already auto-restarted "
            f"{attempts} time(s) (cap {max_attempts}); owner reset "
            "required before any further automatic restart")
    if attempts > 0:
        last = _parse_instant(history.get("last_at"))
        window = min(base_backoff_s * (2 ** (attempts - 1)), max_backoff_s)
        if last is not None:
            elapsed = (now - last).total_seconds()
            if elapsed < window:
                raise MissionRefused(
                    "backing_off",
                    f"seat {plan_entry.get('seat')!r} is inside its "
                    f"auto-restart backoff ({window:.0f}s after "
                    f"attempt {attempts}); retry after "
                    f"{window - elapsed:.0f}s")
    next_backoff = min(base_backoff_s * (2 ** attempts), max_backoff_s)
    return {
        "action": "auto_restart",
        "seat": str(plan_entry.get("seat") or ""),
        "attempt": attempts + 1,
        "max_attempts": max_attempts,
        "next_backoff_s": next_backoff,
    }

def execute_auto_restart(
    daemon: Any,
    plan_entry: dict[str, Any],
    *,
    clock: Any,
    now: datetime,
    max_attempts: int = DEFAULT_MAX_AUTO_ATTEMPTS,
    base_backoff_s: float = DEFAULT_BASE_BACKOFF_S,
    max_backoff_s: float = DEFAULT_MAX_BACKOFF_S,
) -> dict[str, Any]:
    """One bounded watchdog auto-restart tick (ledgered).

    Reads the seat'''s attempt history from the mission ledger,
    asks :func:`plan_auto_restart`, and only then restarts via
    :func:`restart_recovered_seat` — refusals therefore precede
    any daemon touch. On success the attempt ledgers
    ``seat.auto_restart`` (attempt n/cap) beside the
    ``seat.recovered`` events the restart composition writes.
    """
    seat = str(plan_entry.get("seat") or "")
    with daemon.store.transaction() as payload:
        ledger = payload.get("mission_events")
        ledger = ledger if isinstance(ledger, list) else []
    history = auto_restart_history(ledger, seat)
    decision = plan_auto_restart(
        plan_entry, history, now=now,
        max_attempts=max_attempts,
        base_backoff_s=base_backoff_s, max_backoff_s=max_backoff_s)
    result = restart_recovered_seat(daemon, plan_entry, clock=clock)
    with daemon.store.transaction() as payload:
        events = payload.get("mission_events")
        if not isinstance(events, list):
            events = []
            payload["mission_events"] = events
        stamp = _iso_now(clock)
        for item in result["resumed"]:
            events.append({
                "mission_id": item["mission_id"],
                "kind": "seat.auto_restart",
                "task_id": item["task_id"],
                "at": stamp,
                "detail": f"seat={seat} attempt={decision['attempt']}/"
                          f"{decision['max_attempts']} "
                          f"pid={result.get('pid')} "
                          f"next_backoff_s={decision['next_backoff_s']:.0f}",
            })
    return {**result, "attempt": decision["attempt"],
            "max_attempts": decision["max_attempts"]}


def reset_auto_restart(
    payload_store: Any,
    seat: str,
    *,
    clock: Any,
    mission_id: str = "",
) -> dict[str, Any]:
    """Owner reset: clear a seat'''s auto-restart attempt budget.

    The only sanctioned way back from ``attempts_exhausted`` —
    an explicit owner act, ledgered ``seat.auto_reset``. The
    reset itself never restarts anything.
    """
    name = str(seat or "").strip()
    if not name:
        raise MissionRefused("usage", "seat is required for auto-reset")
    with payload_store.transaction() as payload:
        events = payload.get("mission_events")
        if not isinstance(events, list):
            events = []
            payload["mission_events"] = events
        events.append({
            "mission_id": str(mission_id or ""),
            "kind": "seat.auto_reset",
            "task_id": "",
            "at": _iso_now(clock),
            "detail": f"seat={name} owner reset",
        })
    return {"seat": name, "reset": True}


# --- SC-T3-05 cross-host continuity bundle ----------------------------------
#
# A bundle carries one interrupted seat across machines: missions,
# tasks, live leases, the mission ledger tail, the seat journal
# tail, and the checkpoint index — checksummed as a whole. Import
# replays it onto a fresh host with fencing: bundle missions
# already present refuse ``bundle_conflict``; tasks already
# terminal in the bundle keep their status; a live destination
# lease held by another seat refuses ``lease_held`` before any
# write. The source host stays owner until import succeeds —
# import never steals, it fences.


BUNDLE_KIND = "sabiroute-continuity-bundle"
BUNDLE_VERSION = 1

def _bundle_digest(body: dict[str, Any]) -> str:
    canonical = _json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

def export_continuity_bundle(
    payload: dict[str, Any],
    seat: str,
    *,
    journal_records: list[dict[str, Any]] | None = None,
    exported_at: str = "",
) -> dict[str, Any]:
    """Shape one seat'''s continuity bundle (pure, read-only).

    Gathers exactly what a fresh host needs to resume the seat:
    every mission owning a live task for the seat (full task
    records), the seat'''s live leases, the mission-ledger tail
    for those missions, the journal tail, and the checkpoint
    index (``scan_operations`` equivalent, computed inline so
    recovery.py never grows a checkpoints import cycle at module
    load). The whole body is SHA-256 checksummed; tampering
    later refuses ``bundle_corrupt`` at verify/import.
    """
    from .checkpoints import scan_operations

    name = str(seat or "").strip()
    if not name:
        raise MissionRefused("usage", "seat is required for bundle export")
    payload = payload if isinstance(payload, dict) else {}
    missions_in = payload.get("missions")
    missions_in = missions_in if isinstance(missions_in, dict) else {}
    leases_in = payload.get("leases")
    leases_in = leases_in if isinstance(leases_in, dict) else {}
    events_in = payload.get("mission_events")
    events_in = events_in if isinstance(events_in, list) else []

    live = ("pending", "assigned", "running", "paused")
    chosen: dict[str, Any] = {}
    for mission_id, mission in missions_in.items():
        if not isinstance(mission, dict):
            continue
        tasks = mission.get("tasks")
        if not isinstance(tasks, dict):
            continue
        mine = {
            tid: copy.deepcopy(raw)
            for tid, raw in tasks.items()
            if isinstance(raw, dict)
            and str(raw.get("seat") or "") == name
            and str(raw.get("status") or "") in live
        }
        if mine:
            chosen[str(mission_id)] = {
                "mission": {k: copy.deepcopy(mission.get(k))
                            for k in ("id", "objective", "status",
                                      "created_at", "closed_at")},
                "tasks": mine,
            }
    if not chosen:
        raise MissionRefused(
            "no_live_work",
            f"seat {name!r} has no live tasks to bundle; "
            "a continuity bundle needs live work to carry")
    leases = {
        lid: copy.deepcopy(raw)
        for lid, raw in leases_in.items()
        if isinstance(raw, dict)
        and str(raw.get("holder") or "") == name
        and not raw.get("released_at")
    }
    journal = copy.deepcopy(journal_records or [])
    index = scan_operations(
        [r for r in journal if isinstance(r, dict)])
    body = {
        "kind": BUNDLE_KIND,
        "version": BUNDLE_VERSION,
        "seat": name,
        "exported_at": str(exported_at or ""),
        "missions": chosen,
        "leases": leases,
        "ledger": [
            copy.deepcopy(e) for e in events_in
            if isinstance(e, dict) and str(e.get("mission_id") or "") in chosen
        ],
        "journal": journal,
        "operations": {
            "applied": index.get("applied") or {},
            "duplicates": index.get("duplicates") or {},
            "unsequenced": index.get("unsequenced") or 0,
        },
    }
    return {**body, "bundle_digest": _bundle_digest(body)}

def verify_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    """Verify a bundle'''s shape + checksum (pure, fail-closed).

    Refuses ``bundle_malformed`` for structural problems and
    ``bundle_corrupt`` when the recomputed digest differs from
    the claimed one — unknown evidence never imports as success.
    """
    if not isinstance(bundle, dict):
        raise MissionRefused("bundle_malformed", "bundle is not an object")
    if str(bundle.get("kind") or "") != BUNDLE_KIND:
        raise MissionRefused(
            "bundle_malformed",
            f"bundle kind {bundle.get('kind')!r} is not {BUNDLE_KIND!r}")
    if bundle.get("version") != BUNDLE_VERSION:
        raise MissionRefused(
            "bundle_malformed",
            f"unsupported bundle version {bundle.get('version')!r}")
    for key in ("seat", "missions", "leases", "ledger", "journal",
                "operations", "bundle_digest"):
        if key not in bundle:
            raise MissionRefused(
                "bundle_malformed", f"bundle is missing {key!r}")
    if not isinstance(bundle.get("missions"), dict) or not bundle["missions"]:
        raise MissionRefused(
            "bundle_malformed", "bundle carries no missions")
    claimed = str(bundle.get("bundle_digest") or "")
    body = {k: v for k, v in bundle.items() if k != "bundle_digest"}
    if _bundle_digest(body) != claimed:
        raise MissionRefused(
            "bundle_corrupt",
            "bundle digest mismatch: contents were altered after "
            "export; refusing to import unverified continuity")
    return {"digest": claimed, "seat": str(bundle.get("seat") or ""),
            "missions": sorted(bundle["missions"])}

def import_continuity_bundle(
    payload_store: Any,
    bundle: dict[str, Any],
    *,
    holder: str,
    clock: Any,
    ttl_s: float = 3600.0,
) -> dict[str, Any]:
    """Replay a verified bundle onto this host (fenced, ledgered).

    Fencing before any write:

    - a bundle mission already present on this host refuses
      ``bundle_conflict`` naming it (two hosts never silently
      own the same mission);
    - a live destination lease for a bundled task held by
      another seat refuses ``lease_held`` naming holder+expiry.

    On success: missions + tasks land verbatim (terminal
    statuses preserved, never resurrected), the source ledger
    tail replays with ``bundle.imported`` markers, leases are
    re-acquired to ``holder`` through the lease store (the
    bundle'''s own leases never teleport — the destination host
    issues fresh ones), and each resumed task ledgers
    ``task.recovered`` naming the bundle digest. Tasks are
    never auto-started: they land in their bundled status for
    the operator/supervisor to resume.
    """
    from .leases import LeaseStore

    verified = verify_bundle(bundle)
    seat = str(bundle.get("seat") or "")
    target = str(holder or "").strip()
    if not target:
        raise MissionRefused("usage", "destination holder seat is required")
    missions_b = bundle.get("missions") or {}
    leases_b = bundle.get("leases") or {}
    with payload_store.transaction() as payload:
        existing_missions = payload.get("missions")
        existing_missions = existing_missions if isinstance(existing_missions, dict) else {}
        leases_now = payload.get("leases")
        leases_now = leases_now if isinstance(leases_now, dict) else {}
        # Fence 1: mission collision.
        for mission_id in sorted(missions_b):
            if mission_id in existing_missions:
                raise MissionRefused(
                    "bundle_conflict",
                    f"mission {mission_id!r} already exists on this "
                    "host; refusing to merge two owners (export it "
                    "from here or remove it first)")
        # Fence 2: live destination lease held by another seat.
        moment = clock() if callable(clock) else clock
        for raw in leases_now.values():
            if not isinstance(raw, dict) or raw.get("released_at"):
                continue
            mid = str(raw.get("mission_id") or "")
            tid = str(raw.get("task_id") or "")
            if mid in missions_b and tid in (missions_b[mid].get("tasks") or {}):
                expiry = raw.get("expires_at")
                if expiry and isinstance(moment, datetime):
                    try:
                        exp = datetime.fromisoformat(str(expiry).replace("Z", "+00:00"))
                    except ValueError:
                        exp = None
                    if exp is not None and exp.tzinfo is None:
                        exp = exp.replace(tzinfo=UTC)
                    if exp is not None and moment >= exp:
                        continue
                raise MissionRefused(
                    "lease_held",
                    f"task {tid!r} is leased to "
                    f"{raw.get('holder')!r} until {expiry}; "
                    "import refuses to steal ownership")
    # Replay: missions + tasks first (single transaction), then
    # fresh leases through the lease store, then the ledger tail.
    stamp = _iso_now(clock)
    with payload_store.transaction() as payload:
        missions = payload.get("missions")
        if not isinstance(missions, dict):
            missions = {}
            payload["missions"] = missions
        events = payload.get("mission_events")
        if not isinstance(events, list):
            events = []
            payload["mission_events"] = events
        for mission_id in sorted(missions_b):
            entry = missions_b[mission_id]
            mission_rec = copy.deepcopy(entry.get("mission") or {})
            mission_rec["id"] = str(mission_id)
            mission_rec.setdefault("status", "open")
            mission_rec["tasks"] = copy.deepcopy(entry.get("tasks") or {})
            missions[str(mission_id)] = mission_rec
            events.append({
                "mission_id": str(mission_id),
                "kind": "bundle.imported",
                "task_id": "",
                "at": stamp,
                "detail": f"seat={seat} digest={verified['digest']} "
                          f"missions=1",
            })
        for event in bundle.get("ledger") or []:
            if isinstance(event, dict):
                events.append(copy.deepcopy(event))
    lease_store = LeaseStore(payload_store)
    leased: list[str] = []
    for raw in leases_b.values():
        if not isinstance(raw, dict):
            continue
        mid = str(raw.get("mission_id") or "")
        tid = str(raw.get("task_id") or "")
        if mid not in missions_b or tid not in (missions_b[mid].get("tasks") or {}):
            continue
        try:
            lease_store.acquire(mid, tid, target, ttl_s=ttl_s, clock=clock)
            leased.append(tid)
        except MissionRefused:
            # The fence above already refused live foreign leases;
            # an expired remnant is reclaimable. Anything else is
            # reported, never hidden.
            raise
    with payload_store.transaction() as payload:
        events = payload.get("mission_events")
        if not isinstance(events, list):
            events = []
            payload["mission_events"] = events
        for mission_id in sorted(missions_b):
            for tid, raw in sorted((missions_b[mission_id].get("tasks") or {}).items()):
                if not isinstance(raw, dict):
                    continue
                events.append({
                    "mission_id": str(mission_id),
                    "kind": "task.recovered",
                    "task_id": str(tid),
                    "at": stamp,
                    "detail": f"seat={seat} cross-host import "
                              f"digest={verified['digest']} "
                              f"status={raw.get('status')}",
                })
    return {
        "seat": seat,
        "holder": target,
        "digest": verified["digest"],
        "missions": verified["missions"],
        "leases_issued": leased,
        "tasks": sum(len(e.get("tasks") or {}) for e in missions_b.values()),
    }


__all__ = [
    "DEAD_ACTIONS",
    "apply_resume",
    "DEFAULT_BASE_BACKOFF_S",
    "DEFAULT_MAX_AUTO_ATTEMPTS",
    "DEFAULT_MAX_BACKOFF_S",
    "auto_restart_history",
    "execute_auto_restart",
    "plan_auto_restart",
    "plan_recovery",
    "reset_auto_restart",
    "BUNDLE_KIND",
    "BUNDLE_VERSION",
    "export_continuity_bundle",
    "import_continuity_bundle",
    "verify_bundle",
    "restart_recovered_seat",
]
