"""FS-014 seat view helpers — plugin-owned (shared by web + TUI).

Extracted from api/seat_dashboard.py so the SSH TUI (SC-T1-04) can use
the exact same honesty rules without harness/* importing the gateway
API layer (facade rule: harness modules couple to the gateway only
through host.py). The web dashboard imports these same functions; the
budgets/ledger panels stay in the API module (gateway surface).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

STATE_VOCABULARY = ("running", "starting", "stopped", "failed", "quarantined", "unknown")

_STATUS_TO_STATE = {
    "up": "running",
    "blocked": "running",
    "waiting_restart": "starting",
    "down": "stopped",
    "orphaned": "unknown",
    "needs_manual_intervention": "failed",
}


def _read_state_file(state_dir: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Return (rows-by-name, error). Missing file is an empty team, not an error."""

    path = state_dir / "supervisor" / "supervisor.json"
    if not path.exists():
        return {}, None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"{path}: {exc}"
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, dict):
        return None, f"{path}: malformed supervisor state (no rows object)"
    return rows, None


def _row_view(
    row: dict[str, Any],
    state_dir: Path | None = None,
    *,
    detected: str | None = None,
) -> dict[str, Any]:
    from .isolation import isolation_label, probe

    declared = str(row.get("isolation_declared") or "none")
    detected = detected if detected is not None else probe().level
    uptime_s: float | None = None
    last_activity: str | None = None
    started_raw = row.get("started_at")
    if isinstance(started_raw, str):
        try:
            started = datetime.fromisoformat(started_raw)
            if started.tzinfo is None:
                started = started.replace(tzinfo=UTC)
            uptime_s = max(0.0, (datetime.now(UTC) - started).total_seconds())
        except ValueError:
            uptime_s = None
    if state_dir is not None and row.get("seat_id"):
        records, err = _read_journal(state_dir, str(row["seat_id"]))
        if err is None and records:
            last_activity = _last_journal_at(records).isoformat()
    status = str(row.get("status") or "")
    return {
        "name": row.get("name"),
        "state": _STATUS_TO_STATE.get(status, "unknown"),
        "status": status or "unknown",
        "manifest_id": row.get("manifest_id"),
        "virtual_model": row.get("virtual_model"),
        "permission_profile": row.get("permission_profile"),
        "pid": row.get("pid"),
        "seat_id": row.get("seat_id"),
        "seat_home": row.get("seat_home"),
        "started_at": row.get("started_at"),
        "restart_count": row.get("restart_count"),
        "isolation_declared": declared,
        "isolation_detected": detected,
        "isolation_label": isolation_label(declared),
        "isolation_detected_label": isolation_label(detected),
        "role": row.get("role"),
        "uptime_s": uptime_s,
        "last_activity": last_activity,
        "budget_usd": row.get("budget_usd"),
        "unknown_cost_count": None,
    }


def _journal_path(state_dir: Path, seat_id: str) -> Path:
    return state_dir / "journals" / f"{seat_id}.jsonl"


def _read_journal(state_dir: Path, seat_id: str) -> tuple[list[dict[str, Any]], str | None]:
    path = _journal_path(state_dir, seat_id)
    if not path.exists():
        return [], None
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        records = [json.loads(line) for line in lines if line.strip()]
    except (OSError, ValueError) as exc:
        return [], f"{path}: {exc}"
    return [r for r in records if isinstance(r, dict)], None


def _last_journal_at(records: list[dict[str, Any]]) -> datetime:
    for record in reversed(records):
        ts = record.get("ts")
        if isinstance(ts, str):
            try:
                parsed = datetime.fromisoformat(ts)
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
            except ValueError:
                continue
    return datetime.now(UTC)


def _seat_count(seats: list[dict[str, Any]]) -> dict[str, Any]:
    """SC-T1-02 count header: same shape as CLI ``ps_summary`` (SC-T1-03)."""
    by_state: dict[str, int] = {}
    for seat in seats:
        state = str(seat.get("state") or "unknown")
        by_state[state] = by_state.get(state, 0) + 1
    needs_you = sum(1 for seat in seats if seat.get("attention"))
    return {
        "total": len(seats),
        "by_state": dict(sorted(by_state.items())),
        "needs_you": needs_you,
    }



__all__ = [
    "STATE_VOCABULARY",
    "_STATUS_TO_STATE",
    "_journal_path",
    "_last_journal_at",
    "_read_journal",
    "_read_state_file",
    "_row_view",
    "_seat_count",
]
