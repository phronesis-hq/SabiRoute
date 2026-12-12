"""FS-014 (phase 46): read-only seat dashboard over files and the ledger.

Routes (all GET, admin-authenticated, read-only by construction):

- ``GET /dashboard/seats``
- ``GET /dashboard/seats/{name}``
- ``GET /dashboard/seats/{name}/journal``
- ``GET /dashboard/seats/{name}/budget``
- ``GET /dashboard/plugins`` (SC-T2-05: catalogue == ``sabiroute plugins --json``)

This router never imports or calls the supervisor process: it reads the
supervisor state file, the per-seat journals and the telemetry ledger only,
so a hung supervisor cannot hang the dashboard. Every panel carries an
``as_of`` timestamp; data older than the configured refresh interval is
marked ``Stale`` with its age, never blanked. ``unknown`` is rendered as
``unknown`` — never as ``stopped`` and never as ``$0.00``.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..security.auth import require_admin_key
from .freshness import HEALTH_MAX_AGE_SECONDS, declare_freshness

logger = logging.getLogger(__name__)

#: Manifest ids that count as "seats using this harness" per plugin card.
#: sabicrew is the harness plane itself; its seats are the live seats.
_PLUGIN_MANIFEST_IDS: dict[str, tuple[str, ...]] = {
    "sabicrew": ("opencode", "claude-code", "codex"),
}


def _plugins_view(request: Request) -> dict[str, Any]:
    """SC-T2-05 Plugins page data: catalogue + per-plugin seat counts.

    ``plugins`` is exactly ``plugin_catalogue()`` (what
    ``sabiroute plugins --json`` prints); each card adds
    ``seats_using`` counted from supervisor state rows by manifest id.
    A catalogue failure is an honest unknown panel, never a fake empty.
    """
    from ..harness.plugin import HarnessPluginError, plugin_catalogue

    state_dir = dashboard_state_dir(request)
    rows, error = _read_state_file(state_dir)
    seat_counts: dict[str, int] = {}
    if rows is not None:
        for row in rows.values():
            if isinstance(row, dict):
                mid = str(row.get("manifest_id") or "")
                seat_counts[mid] = seat_counts.get(mid, 0) + 1
    try:
        catalogue = plugin_catalogue()
    except HarnessPluginError as exc:
        return {
            "state": "unknown",
            "error": str(exc),
            "plugins": [],
            "empty_reason": None,
            **_freshness(request, as_of=datetime.now(UTC)),
        }
    cards: list[dict[str, Any]] = []
    for plugin in catalogue:
        name = str(plugin.get("name") or "")
        manifest_ids = _PLUGIN_MANIFEST_IDS.get(name, (name,))
        using = sum(seat_counts.get(mid, 0) for mid in manifest_ids)
        cards.append(
            {
                **plugin,
                "seats_using": using,
                "seats_state": "known" if rows is not None else "unknown",
            }
        )
    path = state_dir / "supervisor" / "supervisor.json"
    as_of = (
        datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
        if path.exists()
        else datetime.now(UTC)
    )
    return {
        "state": "known" if rows is not None else "unknown",
        "plugins": cards,
        "empty_reason": "No plugins discovered" if not cards else None,
        **_freshness(request, as_of=as_of),
    }


class SeatDashboard405LogMiddleware:
    """ASGI middleware: log mutating attempts on /dashboard/seats (405s are
    raised by Starlette before any route handler runs, so a route wrapper
    never sees them — R2)."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        path = str(scope.get("path", ""))
        if scope.get("type") == "http" and (
            path.startswith("/dashboard/seats") or path == "/dashboard/plugins"
        ):
            method = str(scope.get("method", "GET"))
            if method not in ("GET", "HEAD", "OPTIONS"):
                logger.warning(
                    "seat_dashboard mutating attempt %s %s", method, scope.get("path")
                )
        await self.app(scope, receive, send)


router = APIRouter(
    prefix="/dashboard/seats", tags=["seat-dashboard"],
    dependencies=[Depends(require_admin_key)],
)

plugins_router = APIRouter(
    prefix="/dashboard", tags=["seat-dashboard"],
    dependencies=[Depends(require_admin_key)],
)



STATE_VOCABULARY = ("running", "starting", "stopped", "failed", "quarantined", "unknown")

_STATUS_TO_STATE = {
    "up": "running",
    "blocked": "running",
    "waiting_restart": "starting",
    "down": "stopped",
    "orphaned": "unknown",
    "needs_manual_intervention": "failed",
}


def dashboard_state_dir(request: Request) -> Path:
    """The seat state directory, honouring the same override as the CLI."""

    from ..seat_cli import _default_state_dir

    override = getattr(request.app.state, "seat_state_dir", None)
    return Path(override) if override is not None else _default_state_dir()


def _settings(request: Request) -> Any:
    config = getattr(getattr(request.app.state, "gateway", None), "config", None)
    return getattr(config, "seat_dashboard", None)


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


def _freshness(request: Request, *, as_of: datetime) -> dict[str, Any]:
    """Stale discipline: age beyond the refresh interval marks the panel."""

    settings = _settings(request)
    refresh_s = int(getattr(settings, "refresh_s", 5) or 5)
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=UTC)
    age_s = max(0.0, (datetime.now(UTC) - as_of).total_seconds())
    stale = age_s > refresh_s
    return {
        "as_of": as_of.isoformat(),
        "stale": stale,
        "age_s": round(age_s, 3),
        "refresh_s": refresh_s,
        "state_label": "Stale" if stale else "current",
    }


def _row_view(
    row: dict[str, Any],
    state_dir: Path | None = None,
    *,
    detected: str | None = None,
) -> dict[str, Any]:
    from ..harness.isolation import isolation_label, probe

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


def _ledger_view(request: Request, seat_id: str) -> dict[str, Any]:
    """Budget from the telemetry ledger file; unavailable means unknown."""

    from ..seat_cli import JsonlTelemetryStore

    state_dir = dashboard_state_dir(request)
    store = JsonlTelemetryStore(state_dir / "telemetry")
    try:
        from ..harness.telemetry import build_ledger

        entry = build_ledger(seat_id, store.samples_for(seat_id))
    except Exception as exc:  # noqa: BLE001 - ledger down means unknown, never $0.00
        return {"state": "unknown", "error_class": type(exc).__name__, "spend_usd": None}
    return {
        "state": "known",
        "request_count": entry.request_count,
        "prompt_tokens": entry.prompt_tokens,
        "completion_tokens": entry.completion_tokens,
        "estimated_cost_usd": str(entry.estimated_cost_usd),
        "provider_reported_cost_usd": str(entry.provider_reported_cost_usd),
        "unknown_cost_count": entry.unknown_cost_count,
        "unknown_token_count": entry.unknown_token_count,
    }


def _credit_ledger_view(
    request: Request, seat_id: str, *, limit: int = 50
) -> dict[str, Any]:
    """SC-T8-02: per-seat P-8 credit-ledger rows (T8-01 SPEND attribution).

    Reads the dashboard's injected ledger (``app.state.seat_credit_ledger``,
    duck-typed ``entries``/``balance_micro_usd``) when present; an
    un-injected or unreadable ledger is an honest ``unknown`` — never a
    fabricated empty sheet. Entries are newest-first, capped at ``limit``.
    """
    ledger = getattr(request.app.state, "seat_credit_ledger", None)
    if ledger is None or not seat_id:
        return {"state": "unknown", "entries": [], "spend_micro_usd": None}
    tenant = f"seat:{seat_id}"
    try:
        entries = ledger.entries(tenant)
        balance = ledger.balance_micro_usd(tenant)
    except Exception as exc:  # noqa: BLE001 - ledger down means unknown, never fake-empty
        return {
            "state": "unknown",
            "error_class": type(exc).__name__,
            "entries": [],
            "spend_micro_usd": None,
        }
    def _kind_value(entry: Any) -> str:
        kind = getattr(entry, "kind", "")
        return str(getattr(kind, "value", kind))

    spend_rows = [e for e in entries if _kind_value(e) == "spend"]
    rows = []
    for entry in reversed(entries[-limit:]):
        rows.append(
            {
                "entry_id": getattr(entry, "entry_id", None),
                "kind": _kind_value(entry),
                "amount_micro_usd": getattr(entry, "amount_micro_usd", None),
                "signed_amount_micro_usd": getattr(entry, "signed_amount", None),
                "reference": getattr(entry, "reference", None),
                "note": getattr(entry, "note", None),
                "recorded_at": (
                    entry.recorded_at.isoformat()
                    if getattr(entry, "recorded_at", None) is not None
                    else None
                ),
            }
        )
    return {
        "state": "known",
        "tenant_id": tenant,
        "entry_count": len(entries),
        "spend_entry_count": len(spend_rows),
        "spend_micro_usd": -balance if balance < 0 else 0,
        "balance_micro_usd": balance,
        "entries": rows,
    }


def _unknown_panel(request: Request, *, error: str) -> dict[str, Any]:
    return {
        "state": "unknown",
        "error": error,
        "seats": [],
        "count": {"total": 0, "by_state": {}, "needs_you": 0},
        "empty_reason": None,
        **_freshness(request, as_of=datetime.now(UTC)),
    }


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


@router.get("", include_in_schema=False)
@router.get("/")
def list_seats(request: Request, response: Response) -> dict[str, Any]:
    """Every seat row, or the honest empty/unknown panel."""

    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from ..harness.isolation import probe

    state_dir = dashboard_state_dir(request)
    rows, error = _read_state_file(state_dir)
    if rows is None:
        return _unknown_panel(request, error=error or "state unreadable")
    detected = probe().level
    seats = [
        _row_view(row, state_dir, detected=detected)
        for row in rows.values()
        if isinstance(row, dict)
    ]
    seats.sort(key=lambda s: str(s.get("name") or ""))
    as_of = datetime.now(UTC)
    # Age the panel by the state file's mtime when it exists.
    path = state_dir / "supervisor" / "supervisor.json"
    if path.exists():
        as_of = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
    return {
        "state": "known",
        "seats": seats,
        "count": _seat_count(seats),
        "empty_reason": "No seats running" if not seats else None,
        **_freshness(request, as_of=as_of),
    }


def _require_row(request: Request, name: str) -> tuple[Path, dict[str, Any]]:
    state_dir = dashboard_state_dir(request)
    rows, error = _read_state_file(state_dir)
    if rows is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": error or "state unreadable",
                    "type": "seat_state_unknown",
                }
            },
        )
    row = rows.get(name)
    if not isinstance(row, dict):
        raise HTTPException(
            status_code=404,
            detail={"error": {"message": f"seat {name!r} is unknown", "type": "seat_not_found"}},
        )
    return state_dir, row


@router.get("/{name}")
def seat_detail(name: str, request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    state_dir, row = _require_row(request, name)
    view = _row_view(row, state_dir)
    records, journal_error = _read_journal(state_dir, str(row.get("seat_id") or ""))
    view["journal_count"] = len(records) if journal_error is None else None
    if journal_error is not None:
        view["journal"] = {"state": "unknown", "error": journal_error}
    view.update(
            _freshness(
                request,
                as_of=_last_journal_at(records) if records else datetime.now(UTC),
            )
        )
    return view


@router.get("/{name}/journal")
def seat_journal(name: str, request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    state_dir, row = _require_row(request, name)
    settings = _settings(request)
    limit = int(getattr(settings, "journal_limit", 50) or 50)
    records, error = _read_journal(state_dir, str(row.get("seat_id") or ""))
    if error is not None:
        return {
            "state": "unknown", "error": error, "entries": [], "empty_reason": None,
            **_freshness(request, as_of=datetime.now(UTC)),
        }
    undone = {
        int(r["undo_of"])
        for r in records
        if isinstance(r.get("undo_of"), int)
    }
    entries: list[dict[str, Any]] = []
    for record in reversed(records):
        entry = dict(record)
        seq = entry.get("seq")
        # Journal write records carry after_sha256 (supervisor.undo_path
        # pending definition); a record already reversed by an undo_of
        # entry is final, not undoable.
        entry["undoable"] = bool(
            isinstance(seq, int)
            and "after_sha256" in entry
            and "undo_of" not in entry
            and seq not in undone
        )
        entries.append(entry)
    newest_first = entries[:limit]
    as_of = _last_journal_at(records) if records else datetime.now(UTC)
    return {
        "state": "known",
        "entries": newest_first,
        "empty_reason": None if newest_first else "No journal entries",
        **_freshness(request, as_of=as_of),
    }


@router.get("/{name}/budget")
def seat_budget(name: str, request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    state_dir, row = _require_row(request, name)
    ledger = _ledger_view(request, str(row.get("seat_id") or ""))
    ledger_path = state_dir / "telemetry" / "telemetry-samples.jsonl"
    budget_as_of = (
 datetime.fromtimestamp(ledger_path.stat().st_mtime, tz=UTC)
 if ledger_path.exists()
 else datetime.now(UTC)
 )
    spent = ledger.get("estimated_cost_usd") if ledger.get("state") == "known" else None
    cap = row.get("budget_usd")
    try:
        vs_cap: dict[str, Any] | None = (
            {
                "spent_usd": str(spent) if spent is not None else None,
                "cap_usd": str(cap) if cap is not None else None,
                "over_cap": bool(
                    spent is not None and cap is not None and float(spent) > float(cap)
                ),
            }
            if spent is not None or cap is not None
            else None
        )
    except (TypeError, ValueError):
        vs_cap = None
    credit_ledger = _credit_ledger_view(request, str(row.get("seat_id") or ""))
    ledger_spend_usd = (
        str(credit_ledger["spend_micro_usd"] / 1_000_000)
        if credit_ledger.get("state") == "known"
        and credit_ledger.get("spend_micro_usd") is not None
        else None
    )
    provenance: dict[str, Any] | None = None
    if spent is not None and ledger_spend_usd is not None:
        try:
            telemetry_usd = float(spent)
            ledger_usd = float(ledger_spend_usd)
            # Telemetry estimates and the P-8 ledger price overlapping but
            # distinct samples; a match within a cent is "consistent",
            # anything wider is reported, never silently reconciled.
            provenance = {
                "telemetry_spent_usd": str(spent),
                "ledger_spent_usd": ledger_spend_usd,
                "delta_usd": str(abs(telemetry_usd - ledger_usd)),
                "status": "consistent" if abs(telemetry_usd - ledger_usd) <= 0.01 else "mismatch",
            }
        except (TypeError, ValueError):
            provenance = None
    return {
        "name": name,
        "budget_usd": row.get("budget_usd"),
        "budget_vs_cap": vs_cap,
        "ledger": ledger,
        "credit_ledger": credit_ledger,
        "provenance": provenance,
        "empty_reason": None
        if ledger.get("state") == "known" and ledger.get("request_count")
        else ("No spend recorded" if ledger.get("state") == "known" else None),
        **_freshness(request, as_of=budget_as_of),
    }


@plugins_router.get("/plugins")
def list_plugins(request: Request, response: Response) -> dict[str, Any]:
    """SC-T2-05: plugin cards; data == ``sabiroute plugins --json`` + counts."""
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    return _plugins_view(request)
