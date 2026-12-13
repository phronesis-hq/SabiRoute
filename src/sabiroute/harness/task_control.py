"""SC-T4-06: pause, resume and cancellation of missions/assignments.

Assignment-level interruption, complementary to SC-T4-09's
seat/session park: a *task* (or a whole mission) can be paused so
its seat stops claiming it, resumed back to its prior live state,
or cancelled terminally — every action ledgered, every illegal
move refused by name.

This core is the pure decision layer over task status rows:

- :func:`plan_pause` — live tasks (pending/assigned/running) go to
  ``paused`` remembering the prior status (``pre_pause_status``);
  terminal tasks refuse ``already_terminal``;
- :func:`plan_resume` — a paused task returns to its recorded
  prior status (never invented): a pause that lost its prior
  status refuses ``pause_state_unknown`` rather than guessing;
- :func:`plan_cancel` — any non-terminal task cancels terminally,
  releasing its lease claim (the caller releases; this module
  only decides);
- :func:`plan_mission_action` — applies one action to every task
  in a mission, reporting per-task outcomes (applied/refused)
  instead of failing the whole mission on one bad row.

Statuses: the mission store's vocabulary gains ``paused`` as a
hold state. Nothing here spawns, parks seats, or mutates the
store — the CLI applies decisions via ``MissionStore.transition``
after extending the vocabulary, and ledgers each action.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: Task statuses that can no longer move.
TERMINAL = frozenset({"completed", "failed", "cancelled"})

#: Live statuses a pause may interrupt.
PAUSABLE = frozenset({"pending", "assigned", "running"})

#: Actions this core decides.
ACTIONS = ("pause", "resume", "cancel")

class TaskControlRefused(Exception):
    """Typed refusal for task-control decisions."""

    def __init__(self, code: str, reason: str, **extra: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.extra = extra

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, **self.extra}

@dataclass(frozen=True)
class ControlDecision:
    """One decided move for one task."""

    task_id: str
    action: str
    from_status: str
    to_status: str
    pre_pause_status: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "action": self.action,
            "from_status": self.from_status,
            "to_status": self.to_status,
            "pre_pause_status": self.pre_pause_status,
        }

def _status(task: dict[str, Any]) -> str:
    return str(task.get("status") or "pending")

def plan_pause(task: dict[str, Any]) -> ControlDecision:
    """Pause a live task, remembering where it was."""
    status = _status(task)
    task_id = str(task.get("id") or "")
    if status in TERMINAL:
        raise TaskControlRefused(
            "already_terminal",
            f"task {task_id!r} is {status}; terminal tasks cannot pause",
            task_id=task_id, status=status)
    if status == "paused":
        raise TaskControlRefused(
            "already_paused",
            f"task {task_id!r} is already paused",
            task_id=task_id, status=status)
    if status not in PAUSABLE:
        raise TaskControlRefused(
            "not_pausable",
            f"task {task_id!r} in status {status!r} cannot pause",
            task_id=task_id, status=status)
    return ControlDecision(
        task_id=task_id, action="pause", from_status=status,
        to_status="paused", pre_pause_status=status)

def plan_resume(task: dict[str, Any]) -> ControlDecision:
    """Resume a paused task to its recorded prior status."""
    status = _status(task)
    task_id = str(task.get("id") or "")
    if status != "paused":
        raise TaskControlRefused(
            "not_paused",
            f"task {task_id!r} is {status}, not paused; nothing to resume",
            task_id=task_id, status=status)
    prior = str(task.get("pre_pause_status") or "")
    if prior not in PAUSABLE:
        raise TaskControlRefused(
            "pause_state_unknown",
            f"task {task_id!r} is paused but its pre-pause status is "
            f"{prior!r}; refusing to guess where to resume",
            task_id=task_id, status=status)
    return ControlDecision(
        task_id=task_id, action="resume", from_status=status,
        to_status=prior, pre_pause_status=prior)

def plan_cancel(task: dict[str, Any]) -> ControlDecision:
    """Cancel any non-terminal task (terminal cancels refuse)."""
    status = _status(task)
    task_id = str(task.get("id") or "")
    if status in TERMINAL:
        raise TaskControlRefused(
            "already_terminal",
            f"task {task_id!r} is already {status}; cannot cancel",
            task_id=task_id, status=status)
    return ControlDecision(
        task_id=task_id, action="cancel", from_status=status,
        to_status="cancelled",
        pre_pause_status=str(task.get("pre_pause_status") or ""))

_PLANNERS = {"pause": plan_pause, "resume": plan_resume, "cancel": plan_cancel}

def plan_action(task: dict[str, Any], action: str) -> ControlDecision:
    planner = _PLANNERS.get(action)
    if planner is None:
        raise TaskControlRefused(
            "unknown_action",
            f"action {action!r} is outside the vocabulary {ACTIONS}",
        )
    return planner(task)

def plan_mission_action(
    tasks: list[dict[str, Any]], action: str
) -> dict[str, Any]:
    """Decide one action across a mission's tasks.

    Returns per-task outcomes: ``applied`` decisions and
    ``refused`` rows naming the typed code — one bad task never
    fails the whole mission silently.
    """
    if action not in ACTIONS:
        raise TaskControlRefused(
            "unknown_action",
            f"action {action!r} is outside the vocabulary {ACTIONS}",
        )
    applied: list[dict[str, Any]] = []
    refused: list[dict[str, Any]] = []
    for task in tasks or []:
        try:
            applied.append(plan_action(task, action).as_dict())
        except TaskControlRefused as exc:
            refused.append({
                "task_id": str(task.get("id") or ""),
                "code": exc.code, "reason": exc.reason,
            })
    return {"action": action, "applied": applied, "refused": refused}

__all__ = [
    "ACTIONS",
    "PAUSABLE",
    "TERMINAL",
    "ControlDecision",
    "TaskControlRefused",
    "plan_action",
    "plan_cancel",
    "plan_mission_action",
    "plan_pause",
    "plan_resume",
]
