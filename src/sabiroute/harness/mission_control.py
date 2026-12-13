"""SC-T1-09: Mission Control — one owner page over every team.

The seat dashboard (FS-014 / SC-T1-08) renders a single project's
seats. Mission Control is the aggregate above it: every project
(team) on this host in one read-only view — per-team counts,
per-seat rows in the shared ``_row_view`` shape, roster parity
against ``sabicrew ps``, and cost totals joined from the P-8 /
telemetry ledgers, all under the same freshness discipline
(``as_of`` + stale marking; unknown is unknown, never empty).

This module is the pure aggregation core over plain data (state
rows, ps rows, mission/lease payloads, ledger summaries). The API
router in ``api/seat_dashboard.py`` reads the same files the seat
dashboard reads and fans in; it never calls the supervisor process.

Parity rule: the roster shown here is derived from the supervisor
state file rows. ``ps_parity`` compares that roster (names +
states) against the CLI ``ps`` rows (``daemon.ps()`` shape) —
matching is clean, any divergence is named seat-by-seat. The
aggregate never invents a team: teams are exactly the projects
present in the state rows (plus the requested project when the
state file is empty, so a fresh host renders ``unknown``/empty
honestly instead of a fabricated team).
"""

from __future__ import annotations

from typing import Any

from .seat_dashboard_view import _seat_count

#: Task statuses that count as active work (mirrors missions.py).
ACTIVE_TASK_STATUSES = frozenset({"pending", "assigned", "running"})


def _project_of(row: dict[str, Any]) -> str:
    return str(row.get("project") or "unknown")


def _mission_rollup(missions: Any) -> dict[str, Any]:
    """Task counts over the missions payload (whole-host slice)."""
    by_status: dict[str, int] = {}
    active = 0
    total = 0
    groups = missions.values() if isinstance(missions, dict) else missions or []
    for group in groups:
        tasks = group.get("tasks") if isinstance(group, dict) else None
        items = tasks.values() if isinstance(tasks, dict) else tasks or []
        for task in items:
            if not isinstance(task, dict):
                continue
            total += 1
            status = str(task.get("status") or "unknown")
            by_status[status] = by_status.get(status, 0) + 1
            if status in ACTIVE_TASK_STATUSES:
                active += 1
    return {"total": total, "active": active, "by_status": dict(sorted(by_status.items()))}


def _lease_rollup(leases: Any, *, now_iso: str | None) -> dict[str, Any]:
    """Live-lease count; released/expired leases never count live."""
    live = 0
    total = 0
    items = leases.values() if isinstance(leases, dict) else leases or []
    for lease in items:
        if not isinstance(lease, dict):
            continue
        total += 1
        if lease.get("released_at") or lease.get("state") in ("released", "expired"):
            continue
        if now_iso is not None:
            expires = str(lease.get("expires_at") or "")
            if expires and expires <= now_iso:
                continue
        live += 1
    return {"live": live, "total": total}


def team_rollups(
    seat_views: list[dict[str, Any]],
    *,
    missions: Any = None,
    leases: Any = None,
    now_iso: str | None = None,
) -> dict[str, Any]:
    """Per-project rollups + whole-host totals over seat views.

    ``seat_views`` are ``_row_view`` dicts (each carries ``project``
    via the row fields the view exposes — views without a project
    bucket under ``unknown``). Missions/leases are host-wide
    (single payload), so their rollups sit at the top level, not
    per team.
    """
    by_project: dict[str, list[dict[str, Any]]] = {}
    for view in seat_views or []:
        by_project.setdefault(_project_of(view), []).append(view)
    teams: list[dict[str, Any]] = []
    for project in sorted(by_project):
        seats = by_project[project]
        teams.append(
            {
                "project": project,
                "count": _seat_count(seats),
                "seats": sorted(
                    seats, key=lambda s: str(s.get("name") or "")
                ),
            }
        )
    return {
        "teams": teams,
        "totals": {
            "seats": _seat_count(list(seat_views or [])),
            "missions": _mission_rollup(missions),
            "leases": _lease_rollup(leases, now_iso=now_iso),
        },
    }


def roster_parity(
    seat_views: list[dict[str, Any]],
    ps_rows: Any,
) -> dict[str, Any]:
    """Names+states from the dashboard roster vs CLI ``ps`` rows.

    Compares seat name sets and each seat's state. ``ps`` state is
    the raw row status space; the dashboard maps it through
    ``_STATUS_TO_STATE`` — parity compares the *mapped* dashboard
    state against the ps row's own mapped state, so both sides use
    the same vocabulary. Divergence is named per seat.
    """
    dash: dict[str, str] = {
        str(v.get("name")): str(v.get("state") or "unknown") for v in seat_views or []
    }
    from .seat_dashboard_view import _STATUS_TO_STATE

    ps: dict[str, str] = {}
    for row in ps_rows or []:
        if not isinstance(row, dict):
            continue
        ps[str(row.get("name"))] = _STATUS_TO_STATE.get(
            str(row.get("status") or ""), str(row.get("status") or "unknown")
        )
    drifts: list[str] = []
    for name in sorted(set(dash) | set(ps)):
        if name not in ps:
            drifts.append(f"seat {name!r} in dashboard roster but not in ps")
        elif name not in dash:
            drifts.append(f"seat {name!r} in ps but not in dashboard roster")
        elif dash[name] != ps[name]:
            drifts.append(
                f"seat {name!r} state differs: dashboard={dash[name]!r} ps={ps[name]!r}"
            )
    return {"clean": not drifts, "drifts": drifts}


def aggregate(
    seat_views: list[dict[str, Any]],
    *,
    ps_rows: Any = None,
    missions: Any = None,
    leases: Any = None,
    now_iso: str | None = None,
    credit_totals: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The full Mission Control payload (minus freshness fields).

    ``credit_totals`` joins the P-8 ledger when injected:
    ``{"state": "known", "spend_micro_usd": N, "entry_count": N}``
    or an honest ``{"state": "unknown", ...}`` — passed through
    untouched, never fabricated here.
    """
    roll = team_rollups(seat_views, missions=missions, leases=leases, now_iso=now_iso)
    parity = roster_parity(seat_views, ps_rows)
    return {
        "teams": roll["teams"],
        "totals": roll["totals"],
        "ps_parity": parity,
        "credit_ledger": credit_totals
        if credit_totals is not None
        else {"state": "unknown", "spend_micro_usd": None},
    }


__all__ = [
    "ACTIVE_TASK_STATUSES",
    "aggregate",
    "roster_parity",
    "team_rollups",
]
