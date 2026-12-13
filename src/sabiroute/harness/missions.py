"""SC-T3-04: mission and task factory.

Turns broad objectives into accountable, verifiable work. A mission
owns tasks; tasks move only through the legal lifecycle
(pending → assigned → running → completed/failed, with cancelled off
the early states). Every transition is a ledger event appended beside
the seat events, and completion requires a verified proof receipt
(SC-T6-08): an unverified or missing receipt refuses completion —
"done" is a claim, the receipt is the evidence.

State lives in the supervisor state file (``missions`` key next to
``rows``/``events``) so missions survive daemon restarts with the
same durability story as seats; no new database tables.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

MISSION_STATUSES = ("open", "closed", "cancelled")
TASK_STATUSES = (
    "pending", "assigned", "running", "paused",
    "completed", "failed", "cancelled",
)

# SC-T4-06: `paused` is a hold state entered from any live status
# (task_control.py decides; the caller records pre_pause_status).
_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"assigned", "cancelled", "paused"}),
    "assigned": frozenset({"running", "cancelled", "paused"}),
    "running": frozenset({"completed", "failed", "cancelled", "paused"}),
    "paused": frozenset({"pending", "assigned", "running", "cancelled"}),
    "completed": frozenset(),
    "failed": frozenset({"assigned"}),
    "cancelled": frozenset(),
}

class MissionRefused(Exception):
    """Typed refusal for mission/task operations."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}

@dataclass(frozen=True)
class Mission:
    id: str
    objective: str
    status: str = "open"
    created_at: str = ""
    closed_at: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "objective": self.objective,
                "status": self.status, "created_at": self.created_at,
                "closed_at": self.closed_at}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Mission:
        return cls(id=str(data["id"]), objective=str(data.get("objective") or ""),
                   status=str(data.get("status") or "open"),
                   created_at=str(data.get("created_at") or ""),
                   closed_at=data.get("closed_at"))

@dataclass(frozen=True)
class Task:
    id: str
    mission_id: str
    title: str
    seat: str | None = None
    status: str = "pending"
    receipt_id: str | None = None
    pre_pause_status: str | None = None  # SC-T4-06 hold-state memory
    created_at: str = ""
    updated_at: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "mission_id": self.mission_id,
                "title": self.title, "seat": self.seat,
                "status": self.status, "receipt_id": self.receipt_id,
                "pre_pause_status": self.pre_pause_status,
                "created_at": self.created_at, "updated_at": self.updated_at}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Task:
        return cls(id=str(data["id"]), mission_id=str(data["mission_id"]),
                   title=str(data.get("title") or ""),
                   seat=data.get("seat"), status=str(data.get("status") or "pending"),
                   receipt_id=data.get("receipt_id"),
                   pre_pause_status=data.get("pre_pause_status"),
                   created_at=str(data.get("created_at") or ""),
                   updated_at=str(data.get("updated_at") or ""))

def _now_iso(clock: Any) -> str:
    value = clock() if callable(clock) else clock
    return value.isoformat() if isinstance(value, datetime) else str(value)

class MissionStore:
    """Persistence over the supervisor state payload (rows/events/missions).

    The store protocol is duck-typed: anything with read()/write() over
    the payload dict works (SupervisorStore in supervisor.py).
    """

    def __init__(self, payload_store: Any) -> None:
        self._store = payload_store

    def _missions(self, payload: dict[str, Any]) -> dict[str, Any]:
        missions = payload.get("missions")
        if not isinstance(missions, dict):
            missions = {}
            payload["missions"] = missions
        return missions

    def _mission_events(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("mission_events")
        if not isinstance(raw, list):
            raw = []
            payload["mission_events"] = raw
        return raw

    def _append_event(self, payload: dict[str, Any], event: dict[str, Any]) -> None:
        self._mission_events(payload).append(event)

    def create_mission(self, mission_id: str, objective: str, *, clock: Any) -> Mission:
        if not mission_id:
            raise MissionRefused("usage", "mission id is required")
        if not objective or not objective.strip():
            raise MissionRefused("usage", "mission objective is required")
        with self._store.transaction() as payload:
            missions = self._missions(payload)
            if mission_id in missions:
                raise MissionRefused("mission_exists", f"mission {mission_id!r} already exists")
            stamp = _now_iso(clock)
            mission = Mission(id=mission_id, objective=objective.strip(), created_at=stamp)
            missions[mission_id] = {**mission.as_dict(), "tasks": {}}
            self._append_event(payload, {"mission_id": mission_id, "kind": "mission.created",
                                         "at": stamp, "detail": objective.strip()})
            return mission

    def add_task(self, mission_id: str, task_id: str, title: str, *,
                 seat: str | None = None, clock: Any) -> Task:
        if not task_id or not title or not title.strip():
            raise MissionRefused("usage", "task id and title are required")
        with self._store.transaction() as payload:
            missions = self._missions(payload)
            mission = missions.get(mission_id)
            if mission is None:
                raise MissionRefused("mission_not_found", f"mission {mission_id!r} is unknown")
            if mission.get("status") != "open":
                raise MissionRefused(
                    "mission_closed", f"mission {mission_id!r} is {mission.get('status')!r}")
            tasks = mission.setdefault("tasks", {})
            if task_id in tasks:
                raise MissionRefused(
                    "task_exists",
                    f"task {task_id!r} exists in mission {mission_id!r}")
            stamp = _now_iso(clock)
            task = Task(id=task_id, mission_id=mission_id, title=title.strip(),
                        seat=seat, created_at=stamp, updated_at=stamp)
            tasks[task_id] = task.as_dict()
            self._append_event(payload, {"mission_id": mission_id, "kind": "task.created",
                                         "task_id": task_id, "at": stamp, "detail": title.strip()})
            return task

    def transition(self, mission_id: str, task_id: str, to_status: str, *,
                   clock: Any, seat: str | None = None,
                   receipt_id: str | None = None, verified: bool = False) -> Task:
        """Move a task; completion requires a verified receipt."""
        with self._store.transaction() as payload:
            missions = self._missions(payload)
            mission = missions.get(mission_id)
            if mission is None:
                raise MissionRefused("mission_not_found", f"mission {mission_id!r} is unknown")
            tasks = mission.setdefault("tasks", {})
            raw = tasks.get(task_id)
            if raw is None:
                raise MissionRefused(
                    "task_not_found",
                    f"task {task_id!r} is unknown in mission {mission_id!r}")
            task = Task.from_dict(raw)
            allowed = _TRANSITIONS.get(task.status, frozenset())
            if to_status not in allowed:
                raise MissionRefused(
                    "illegal_transition",
                    f"task {task_id!r} cannot go {task.status!r} -> {to_status!r}; "
                    f"legal: {sorted(allowed) or 'none'}")
            if to_status == "completed" and (not receipt_id or not verified):
                raise MissionRefused(
                    "receipt_required",
                    "completion requires a verified proof receipt (SC-T6-08); "
                    f"receipt_id={receipt_id!r} verified={verified}")
            stamp = _now_iso(clock)
            # SC-T4-06: entering paused remembers the live status;
            # leaving paused (resume/cancel) clears the memory.
            remembered = (
                task.status if to_status == "paused"
                else None if task.status == "paused"
                else task.pre_pause_status)
            updated = replace(task, status=to_status, updated_at=stamp,
                              seat=seat or task.seat,
                              pre_pause_status=remembered,
                              receipt_id=(
                                  receipt_id if to_status == "completed"
                                  else task.receipt_id))
            tasks[task_id] = updated.as_dict()
            self._append_event(payload, {
                "mission_id": mission_id, "kind": "task.transition",
                "task_id": task_id, "at": stamp,
                "detail": f"{task.status}->{to_status}"})
            return updated

    def close_mission(self, mission_id: str, *, clock: Any) -> Mission:
        with self._store.transaction() as payload:
            missions = self._missions(payload)
            raw = missions.get(mission_id)
            if raw is None:
                raise MissionRefused("mission_not_found", f"mission {mission_id!r} is unknown")
            mission = Mission.from_dict(raw)
            if mission.status != "open":
                raise MissionRefused(
                    "mission_closed",
                    f"mission {mission_id!r} is already {mission.status}")
            open_tasks = [t for t in raw.get("tasks", {}).values()
                          if t.get("status") not in {"completed", "failed", "cancelled"}]
            if open_tasks:
                raise MissionRefused(
                    "mission_open_tasks",
                    f"mission {mission_id!r} still has {len(open_tasks)} open task(s)")
            stamp = _now_iso(clock)
            closed = replace(mission, status="closed", closed_at=stamp)
            raw.update(closed.as_dict())
            self._append_event(payload, {"mission_id": mission_id, "kind": "mission.closed",
                                         "at": stamp, "detail": None})
            return closed

    def get_mission(self, mission_id: str) -> dict[str, Any] | None:
        with self._store.transaction() as payload:
            raw = self._missions(payload).get(mission_id)
            if raw is None:
                return None
            return {"mission": Mission.from_dict(raw).as_dict(),
                    "tasks": [Task.from_dict(t).as_dict()
                              for t in sorted(raw.get("tasks", {}).values(),
                                              key=lambda t: str(t.get("id")))]}

    def list_missions(self) -> list[dict[str, Any]]:
        with self._store.transaction() as payload:
            out = []
            for mission_id in sorted(self._missions(payload)):
                got = self._peek(payload, mission_id)
                if got:
                    out.append(got)
            return out

    def _peek(self, payload: dict[str, Any], mission_id: str) -> dict[str, Any] | None:
        raw = self._missions(payload).get(mission_id)
        if raw is None:
            return None
        return {"mission": Mission.from_dict(raw).as_dict(),
                "tasks": [Task.from_dict(t).as_dict()
                          for t in sorted(raw.get("tasks", {}).values(),
                                          key=lambda t: str(t.get("id")))]}

    def events(self, mission_id: str | None = None) -> list[dict[str, Any]]:
        with self._store.transaction() as payload:
            events = self._mission_events(payload)
            if mission_id is not None:
                events = [e for e in events if e.get("mission_id") == mission_id]
            return [dict(e) for e in events]

__all__ = [
    "MISSION_STATUSES",
    "TASK_STATUSES",
    "Mission",
    "MissionRefused",
    "MissionStore",
    "Task",
]
