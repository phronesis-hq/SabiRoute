"""SC-T4-11: steering / refocus — hand a running task's baton over.

Refocus redirects a *running* assignment from its current lease
holder to another seat. The handoff is one locked transaction over
the mission store payload:

1. the old holder's live lease is released (``lease.released``);
2. the task's fencing generation advances — the number of times
   ownership has changed hands, so any write still claiming the old
   generation is stale by construction;
3. a fresh lease is issued to the new holder
   (``lease.acquired`` + ``task.refocused`` ledger events).

After the transaction commits, exactly one live lease exists for the
task, generation checks refuse the previous holder with
``fenced_out``, and there is no window in which both seats hold the
task. The refocused seat continues the same assignment from the
handoff packet: mission objective, task, evidence-derived progress
(SC-T1-08 slices/phase — never invented percentages), and the
fencing generation it must present on further writes.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any

from .leases import Lease, _iso, _leases_dict, _now
from .missions import MissionRefused


class RefocusRefused(Exception):
    """Typed refusal for refocus operations (mission-ledger family)."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}

@dataclass(frozen=True)
class RefocusResult:
    mission_id: str
    task_id: str
    from_seat: str
    to_seat: str
    fencing_generation: int
    lease_id: str
    expires_at: str
    progress: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "task_id": self.task_id,
            "from_seat": self.from_seat,
            "to_seat": self.to_seat,
            "fencing_generation": self.fencing_generation,
            "lease_id": self.lease_id,
            "expires_at": self.expires_at,
            "progress": self.progress,
        }

def _events(payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw = payload.get("mission_events")
    if not isinstance(raw, list):
        raw = []
        payload["mission_events"] = raw
    return raw

def _lease_from(raw: dict[str, Any]) -> Lease:
    return Lease(
        lease_id=str(raw.get("lease_id") or ""),
        mission_id=str(raw.get("mission_id") or ""),
        task_id=str(raw.get("task_id") or ""),
        holder=str(raw.get("holder") or ""),
        acquired_at=str(raw.get("acquired_at") or ""),
        expires_at=str(raw.get("expires_at") or ""),
        renewed_count=int(raw.get("renewed_count") or 0),
        released_at=raw.get("released_at"))

def fencing_generation(payload: dict[str, Any], mission_id: str, task_id: str) -> int:
    """Current generation for a task (0 until its first refocus)."""
    missions = payload.get("missions") or {}
    mission = missions.get(mission_id) or {}
    task = (mission.get("tasks") or {}).get(task_id) or {}
    value = task.get("fencing_generation", 0)
    return int(value) if isinstance(value, int) else 0

def assert_fencing_current(payload: dict[str, Any], mission_id: str, task_id: str,
                           generation: int, holder: str) -> None:
    """Refuse writes from a superseded holder (double-execution guard)."""
    current = fencing_generation(payload, mission_id, task_id)
    if generation != current:
        raise RefocusRefused(
            "fenced_out",
            f"task {task_id!r} is at fencing generation {current}; "
            f"{holder!r} presented stale generation {generation} — "
            "the baton has moved; refusing the write")

def refocus_task(payload_store: Any, mission_id: str, task_id: str, *,
                 to_seat: str, progress: dict[str, Any] | None = None,
                 ttl_s: float = 3600.0, clock: Any) -> RefocusResult:
    """Atomically hand a running task to ``to_seat`` (see module docstring)."""
    if not to_seat:
        raise RefocusRefused("usage", "refocus requires the receiving seat (--to)")
    moment = _now(clock)
    with payload_store.transaction() as payload:
        missions = payload.get("missions") or {}
        mission = missions.get(mission_id)
        if mission is None:
            raise MissionRefused("mission_not_found", f"mission {mission_id!r} is unknown")
        tasks = mission.setdefault("tasks", {})
        raw_task = tasks.get(task_id)
        if raw_task is None:
            raise MissionRefused(
                "task_not_found",
                f"task {task_id!r} is unknown in mission {mission_id!r}")
        status = str(raw_task.get("status") or "pending")
        if status != "running":
            raise RefocusRefused(
                "task_not_running",
                f"task {task_id!r} is {status!r}; refocus redirects a running "
                "assignment only — assign/lease it first")
        leases = _leases_dict(payload)
        live: Lease | None = None
        for raw in leases.values():
            candidate = _lease_from(raw)
            if (candidate.mission_id == mission_id
                    and candidate.task_id == task_id and candidate.live):
                live = candidate
                break
        if live is None:
            raise RefocusRefused(
                "lease_required",
                f"task {task_id!r} has no live lease to hand over; "
                "acquire a lease for the current holder first")
        if live.expired_at(moment):
            raise RefocusRefused(
                "lease_expired",
                f"lease {live.lease_id!r} held by {live.holder!r} expired at "
                f"{live.expires_at}; re-acquire before refocusing")
        if live.holder == to_seat:
            raise RefocusRefused(
                "already_holder",
                f"task {task_id!r} is already held by {to_seat!r} at "
                f"generation {fencing_generation(payload, mission_id, task_id)}")
        generation = fencing_generation(payload, mission_id, task_id) + 1
        stamp = _iso(moment)
        events = _events(payload)
        # (1) release the old holder's lease inside the same transaction.
        released = replace(live, released_at=stamp)
        leases[live.lease_id] = {**released.as_dict(), "released_at": stamp}
        events.append({
            "mission_id": mission_id, "kind": "lease.released",
            "task_id": task_id, "at": stamp,
            "detail": f"holder={live.holder} reason=refocused generation={generation}"})
        # (2) advance the fencing generation; re-seat the task record.
        raw_task["fencing_generation"] = generation
        raw_task["seat"] = to_seat
        raw_task["updated_at"] = stamp
        # (3) issue the new holder's lease.
        lease_id = f"{mission_id}:{task_id}:{to_seat}:{int(moment.timestamp())}:g{generation}"
        new_lease = Lease(
            lease_id=lease_id, mission_id=mission_id, task_id=task_id,
            holder=to_seat, acquired_at=stamp,
            expires_at=_iso(moment + timedelta(seconds=ttl_s)))
        leases[lease_id] = new_lease.as_dict()
        events.append({
            "mission_id": mission_id, "kind": "lease.acquired",
            "task_id": task_id, "at": stamp,
            "detail": f"holder={to_seat} expires={new_lease.expires_at} generation={generation}"})
        events.append({
            "mission_id": mission_id, "kind": "task.refocused",
            "task_id": task_id, "at": stamp,
            "detail": f"from={live.holder} to={to_seat} generation={generation}"})
        return RefocusResult(
            mission_id=mission_id, task_id=task_id,
            from_seat=live.holder, to_seat=to_seat,
            fencing_generation=generation, lease_id=lease_id,
            expires_at=new_lease.expires_at,
            progress={
                "source_seat": live.holder,
                "evidence": dict(progress or {}),
                "note": "evidence-derived (SC-T1-08); empty means unknown, never zero progress",
            })

def build_handoff_body(result: RefocusResult, *, objective: str, task_title: str) -> str:
    """Human/LLM-readable packet delivered to the receiving seat."""
    progress = result.progress.get("evidence") or {}
    phase = progress.get("phase") or "unknown"
    slices = progress.get("slices") or []
    slice_lines = "; ".join(
        f"{s.get('path')}: {s.get('live_writes')} live write(s)"
        for s in slices if isinstance(s, dict)) or "no journal slices recorded"
    return (
        "REFOCUS handoff — continue this assignment from here.\n"
        f"Mission {result.mission_id}: {objective}\n"
        f"Task {result.task_id}: {task_title}\n"
        f"From {result.from_seat} to {result.to_seat}; "
        f"fencing generation {result.fencing_generation} "
        f"(lease {result.lease_id}, expires {result.expires_at}).\n"
        f"Previous holder phase: {phase}; work slices: {slice_lines}.\n"
        "Present this fencing generation on writes; the previous "
        "holder is fenced out and must stop."
    )

__all__ = [
    "RefocusRefused",
    "RefocusResult",
    "assert_fencing_current",
    "build_handoff_body",
    "fencing_generation",
    "refocus_task",
]
