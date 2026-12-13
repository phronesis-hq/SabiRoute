"""SC-T3-08: elastic team — fork / grow / shrink at runtime.

Team size changes *without* editing the team spec and restarting
everything:

- **grow** brings up the next seat(s) from the team's *original*
  seat plan (the ``exec-team`` day-one roster) that are not yet
  live — a planned seat that was down comes back with exactly the
  plan's harness/model/profile/budget/guidance.
- **fork** brings up a *new* named seat cloned from an existing
  live seat's row (same harness manifest, virtual model, permission
  profile, guidance) — the fork joins the mission pool immediately
  and can claim work without a spec edit or a team restart.
- **shrink** stops a seat — but only an *idle* one. A seat holding a
  live lease or assigned a running task refuses
  (``seat_busy`` naming the blocking lease/task): shrinking never
  drops work on the floor.

Every resize appends a ledger event (``team.grown`` / ``team.forked``
/ ``team.shrunk`` in the mission store beside seat events), and the
guards read the *same* lease/task records the rest of the harness
writes — there is no second source of "busy".

This module is the pure decision core: it computes what *would*
happen (seat specs, busy verdicts, spec-vs-roster diff) from
row/lease/task/plan data. The CLI performs the ``daemon.up`` /
``down`` calls and writes the ledger events, mirroring how refocus
split decision from delivery.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class ElasticRefused(Exception):
    """Typed refusal for elastic-team operations."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}


@dataclass(frozen=True)
class GrowSeat:
    """One seat to bring up (from the plan on grow, cloned on fork)."""

    name: str
    harness: str
    model: str
    permission_profile: str
    budget_usd: str | None
    guidance: str | None
    cwd: str | None
    restart_policy: str | None
    source: str  # "plan" | "fork:<seat>"

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "harness": self.harness,
            "model": self.model,
            "permission_profile": self.permission_profile,
            "budget_usd": self.budget_usd,
            "guidance": self.guidance,
            "cwd": self.cwd,
            "restart_policy": self.restart_policy,
            "source": self.source,
        }


def _field(row: Any, *names: str) -> Any:
    for name in names:
        value = row.get(name) if isinstance(row, dict) else getattr(row, name, None)
        if value is not None:
            return value
    return None


def _live_names(rows: Any) -> set[str]:
    """Seat names currently live (status not ``down``/``stopped``)."""
    names: set[str] = set()
    for row in rows or []:
        name = _field(row, "name")
        status = str(_field(row, "status") or "")
        if name and status not in ("stopped", "down"):
            names.add(str(name))
    return names


def plan_grow(seat_plans: Any, rows: Any, *, count: int = 1) -> list[GrowSeat]:
    """Next ``count`` planned seats not currently live, in plan order.

    Only seats present in the spec (plan or TeamSeat alike) count:
    a seat that was up and shrunk is *not* live, so grow brings it
    back; a seat beyond the spec never appears here (fork creates
    those).
    """
    live = _live_names(rows)
    out: list[GrowSeat] = []
    for seat in seat_plans or []:
        if len(out) >= count:
            break
        name = str(_field(seat, "name") or "")
        if not name or name in live:
            continue
        budget = _field(seat, "budget_usd")
        cwd = _field(seat, "cwd")
        out.append(
            GrowSeat(
                name=name,
                harness=str(_field(seat, "harness") or ""),
                model=str(_field(seat, "model") or ""),
                permission_profile=str(
                    _field(seat, "permission_profile") or "default"
                ),
                budget_usd=str(budget) if budget is not None else None,
                guidance=_field(seat, "guidance"),
                cwd=str(cwd) if cwd and cwd != "." else None,
                restart_policy=_field(seat, "restart_policy"),
                source="plan",
            )
        )
    return out


def plan_fork(source_row: Any, new_name: str, *, rows: Any) -> GrowSeat:
    """A new seat spec cloned from a live row.

    Refuses a duplicate live name and a source seat that is not
    live — a fork always clones a running seat.
    """
    if not new_name:
        raise ElasticRefused("usage", "fork requires a new seat name")
    if new_name in _live_names(rows):
        raise ElasticRefused(
            "seat_exists",
            f"seat {new_name!r} is already live; fork needs a fresh name",
        )
    status = str(_field(source_row, "status") or "")
    if status in ("stopped", "down") or not status:
        raise ElasticRefused(
            "source_not_live",
            f"source seat {_field(source_row, 'name')!r} is not live "
            f"(status {status or 'unknown'!r}); fork clones a running seat",
        )
    budget = _field(source_row, "budget_usd")
    cwd = _field(source_row, "cwd")
    return GrowSeat(
        name=new_name,
        harness=str(_field(source_row, "manifest_id") or ""),
        model=str(_field(source_row, "virtual_model") or ""),
        permission_profile=str(_field(source_row, "permission_profile") or "default"),
        budget_usd=str(budget) if budget is not None else None,
        guidance=_field(source_row, "guidance"),
        cwd=str(cwd) if cwd and cwd != "." else None,
        restart_policy=_field(source_row, "restart_policy"),
        source=f"fork:{_field(source_row, 'name')}",
    )


def busy_blockers(
    seat_name: str,
    *,
    leases: Any,
    missions: Any,
    now_iso: str | None = None,
) -> list[str]:
    """Reasons ``seat_name`` cannot shrink now (empty = idle, safe).

    A blocker is a live (unreleased, unexpired when ``now_iso`` is
    given) lease held by the seat, or a running task assigned to it.
    Released/expired leases and non-running tasks never block.
    Accepts both the raw store shapes (dicts of dicts) and the
    ``list_missions()`` / ``list_leases()`` return shapes.
    """
    blockers: list[str] = []
    lease_list = leases.values() if isinstance(leases, dict) else leases or []
    for raw in lease_list:
        lease = raw if isinstance(raw, dict) else {}
        if str(lease.get("holder") or "") != seat_name:
            continue
        if lease.get("released_at") or lease.get("state") == "released":
            continue
        if lease.get("state") == "expired":
            continue
        if now_iso is not None and str(lease.get("expires_at") or "") <= now_iso:
            continue  # expired: reclaimable, not busy
        blockers.append(
            f"holds live lease {lease.get('lease_id')!r} on task "
            f"{lease.get('task_id')!r} in mission {lease.get('mission_id')!r} "
            f"(expires {lease.get('expires_at')})"
        )
    mission_list = missions.values() if isinstance(missions, dict) else missions or []
    for entry in mission_list:
        if isinstance(entry, dict) and isinstance(entry.get("mission"), dict):
            mission_id = entry["mission"].get("id")
            tasks = entry.get("tasks") or []
        elif isinstance(entry, dict):
            mission_id = entry.get("id")
            tasks = entry.get("tasks") or {}
        else:
            continue
        items = tasks.values() if isinstance(tasks, dict) else tasks
        for task in items:
            if not isinstance(task, dict):
                continue
            if str(task.get("seat") or "") == seat_name and (
                str(task.get("status") or "") == "running"
            ):
                blockers.append(
                    f"is assigned running task {task.get('id')!r} "
                    f"in mission {mission_id!r}"
                )
    return blockers


def require_idle(
    seat_name: str,
    *,
    leases: Any,
    missions: Any,
    now_iso: str | None = None,
) -> None:
    """Refuse shrink of a busy seat, naming every blocker."""
    blockers = busy_blockers(
        seat_name, leases=leases, missions=missions, now_iso=now_iso
    )
    if blockers:
        raise ElasticRefused(
            "seat_busy",
            f"seat {seat_name!r} cannot shrink now: "
            + "; ".join(blockers)
            + " — finish, hand off (refocus/release), "
            "or let the lease expire first",
        )


def spec_roster_diff(spec_seat_names: Any, rows: Any) -> dict[str, Any]:
    """Spec seats vs live roster — every divergence named, sorted."""
    spec = {str(n) for n in spec_seat_names or [] if n}
    live = _live_names(rows)
    return {
        "spec_seats": sorted(spec),
        "live_seats": sorted(live),
        "in_both": sorted(spec & live),
        "in_spec_not_live": sorted(spec - live),
        "live_not_in_spec": sorted(live - spec),
    }


__all__ = [
    "ElasticRefused",
    "GrowSeat",
    "busy_blockers",
    "plan_fork",
    "plan_grow",
    "require_idle",
    "spec_roster_diff",
]
