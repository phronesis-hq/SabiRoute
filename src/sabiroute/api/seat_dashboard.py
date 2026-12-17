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

from ..harness.seat_dashboard_view import (  # noqa: F401 — shared FS-014 view helpers
    _STATUS_TO_STATE,
    STATE_VOCABULARY,
    _journal_path,
    _last_journal_at,
    _read_journal,
    _read_state_file,
    _row_view,
    _seat_count,
    model_divergence,
    observed_models_for_seat,
)
from ..security.auth import require_admin_key
from .freshness import HEALTH_MAX_AGE_SECONDS, declare_freshness

logger = logging.getLogger(__name__)

#: Manifest ids that count as "seats using this harness" per plugin card.
#: sabicrew is the harness plane itself; its seats are the live seats.
_PLUGIN_MANIFEST_IDS: dict[str, tuple[str, ...]] = {
    "sabicrew": ("opencode", "claude-code", "codex"),
}


def _plugins_view(request: Request) -> dict[str, Any]:
    """SC-T2-05 Plugins page data: one merged catalogue + seat counts.

    R2-P03: ``plugins`` is ``merged_catalogue()`` -- the ``plugins/``
    discovery system and the ``registry/`` static index in one list, each
    row carrying ``source`` (``plugin``, ``registry`` or ``both``). Each
    card adds ``seats_using`` counted from supervisor state rows by
    manifest id. A catalogue failure is an honest unknown panel, never a
    fake empty.
    """
    from ..harness.plugin import HarnessPluginError, merged_catalogue
    from ..harness.plugin_registry import RegistryError

    state_dir = dashboard_state_dir(request)
    rows, error = _read_state_file(state_dir)
    seat_counts: dict[str, int] = {}
    if rows is not None:
        for row in rows.values():
            if isinstance(row, dict):
                mid = str(row.get("manifest_id") or "")
                seat_counts[mid] = seat_counts.get(mid, 0) + 1
    # R2-P03: one catalogue over both discovery systems. The page used to
    # show only plugins/ (sabicrew) while the registry held three more
    # entries, so "what can I install" had two half answers.
    try:
        catalogue = merged_catalogue()
    except (HarnessPluginError, RegistryError) as exc:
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





def dashboard_state_dir(request: Request) -> Path:
    """The seat state directory, honouring the same override as the CLI."""

    from ..seat_cli import _default_state_dir

    override = getattr(request.app.state, "seat_state_dir", None)
    return Path(override) if override is not None else _default_state_dir()

def _settings(request: Request) -> Any:
    config = getattr(getattr(request.app.state, "gateway", None), "config", None)
    return getattr(config, "seat_dashboard", None)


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
    # SC-T8-11: observed-model evidence from the gateway request log,
    # joined to this seat's telemetry samples by request id. Absent
    # injection stays honest unknown (row default), never matching.
    request_log = getattr(request.app.state, "seat_request_log", None)
    if request_log is not None:
        try:
            from ..seat_cli import JsonlTelemetryStore

            samples = JsonlTelemetryStore(
                state_dir / "telemetry"
            ).samples_for(str(row.get("seat_id") or ""))
            entries = request_log.snapshot() if hasattr(
                request_log, "snapshot"
            ) else None
            if entries is not None:
                view["model_divergence"] = model_divergence(
                    row.get("virtual_model")
                    if isinstance(row.get("virtual_model"), str)
                    else None,
                    observed_models_for_seat(samples, entries),
                )
        except Exception: # noqa: BLE001 - evidence down means unknown
            pass
    from ..harness.progress import seat_progress as _seat_progress

    _records_for_progress, _ = _read_journal(
        state_dir, str(row.get("seat_id") or "")
    )
    view["progress"] = _seat_progress(
        row=row,
        journal_records=_records_for_progress,
        events=[],
    )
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


@plugins_router.get("/mission-control")
def mission_control(request: Request, response: Response) -> dict[str, Any]:
    """SC-T1-09: every team on this host in one aggregate view.

    Per-team counts + seat rows, whole-host mission/lease totals,
    roster parity against CLI `ps`, and the P-8 credit-ledger
    totals when injected — under the seat dashboard's freshness
    discipline. Unreadable state is an honest `unknown` panel;
    injected-ledger absence stays `unknown`, never zero.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from ..harness.isolation import probe
    from ..harness.mission_control import aggregate

    state_dir = dashboard_state_dir(request)
    rows, error = _read_state_file(state_dir)
    if rows is None:
        panel = _unknown_panel(request, error=error or "state unreadable")
        panel["ps_parity"] = {"clean": False, "drifts": ["state unreadable"]}
        panel["credit_ledger"] = {"state": "unknown", "spend_micro_usd": None}
        return panel
    detected = probe().level
    seat_views = [
        _row_view(row, state_dir, detected=detected)
        for row in rows.values()
        if isinstance(row, dict)
    ]
    # Payload slices for missions/leases ride beside the rows in the
    # same state file (MissionStore/LeaseStore payload).
    payload: dict[str, Any] = {}
    state_path = state_dir / "supervisor" / "supervisor.json"
    if state_path.exists():
        try:
            payload = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
    # Roster parity inputs: the ps shape maps row status through the
    # same vocabulary the dashboard uses (daemon.ps() is supervisor-
    # process state; here we derive the same fields from state rows).
    ps_rows = [
        {"name": row.get("name"), "status": row.get("status")}
        for row in rows.values()
        if isinstance(row, dict)
    ]
    credit_totals = _credit_totals_view(request)
    body = aggregate(
        seat_views,
        ps_rows=ps_rows,
        missions=payload.get("missions") or {},
        leases=payload.get("leases") or {},
        now_iso=datetime.now(UTC).isoformat(),
        credit_totals=credit_totals,
    )
    as_of = datetime.now(UTC)
    if state_path.exists():
        as_of = datetime.fromtimestamp(state_path.stat().st_mtime, tz=UTC)
    return {
        **body,
        "state": "known",
        "empty_reason": "No seats running" if not seat_views else None,
        **_freshness(request, as_of=as_of),
    }


def _digest_inputs(
    request: Request,
) -> tuple[Path, dict[str, Any], dict[str, Any] | None, str | None]:
    """(state_dir, payload, rows, error) for the For You routes.

    Same loading as mission-control: rows via ``_read_state_file``,
    the rest of the payload (missions/approvals/dismissals) from the
    same supervisor.json beside the rows.
    """
    from ..harness.seat_dashboard_view import _read_state_file

    state_dir = dashboard_state_dir(request)
    rows, error = _read_state_file(state_dir)
    payload: dict[str, Any] = {}
    state_path = state_dir / "supervisor" / "supervisor.json"
    if state_path.exists():
        try:
            raw = json.loads(state_path.read_text(encoding="utf-8"))
            payload = raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            payload = {}
    return state_dir, payload, rows, error


def _digest_body(request: Request, payload: dict[str, Any], rows: dict[str, Any]) -> dict[str, Any]:
    from ..harness.attention_digest import attention_digest
    from ..harness.isolation import probe

    state_dir = dashboard_state_dir(request)
    detected = probe().level
    seat_views = [
        _row_view(row, state_dir, detected=detected)
        for row in rows.values()
        if isinstance(row, dict)
    ]
    digest = attention_digest(
        seat_views,
        missions=payload.get("missions") or {},
        payload=payload,
        dismissed_ids=payload.get("digest_dismissed") or [],
    )
    state_path = state_dir / "supervisor" / "supervisor.json"
    as_of = datetime.now(UTC)
    if state_path.exists():
        as_of = datetime.fromtimestamp(state_path.stat().st_mtime, tz=UTC)
    return {
        "state": digest["state"],
        "count": digest["count"],
        "categories": digest["categories"],
        "dismissed_count": digest["dismissed_count"],
        "as_of": as_of.isoformat(),
        **_freshness(request, as_of=as_of),
    }


@plugins_router.get("/approvals")
def approvals_panel(request: Request, response: Response) -> dict[str, Any]:
    """SC-T6-04 (UI remainder): the approval intervention centre.

    Read model over the same ``pending_approvals`` queue the gate
    consumes: live pendings oldest-first (longest waiting first),
    expired pendings shown as expired (never answerable), and
    recently decided rows newest-first. The panel sweeps stale
    pendings to ``expired`` in the stored queue before shaping
    (its one recorded mutation besides answers, via the existing
    POST answer route). Unreadable state renders the honest
    unknown board — never a false "all clear".
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from datetime import datetime as _dt

    from ..harness.approval_panel import panel_view, sweep_expired

    state_dir, payload, _rows, error = _digest_inputs(request)
    if payload is None:
        return {
            "state": "unknown",
            "error": error or "state unreadable",
            "pending": [], "expired": [], "recent": [],
            "counts": {"pending": 0, "expired": 0, "total": 0},
        }
    now = _dt.now(UTC)
    raw = payload.get("pending_approvals")
    queue: list[dict[str, Any]] = [
        dict(r) for r in raw if isinstance(r, dict)] if isinstance(raw, list) else []
    if raw is not None and not isinstance(raw, list):
        return {
            "state": "unknown",
            "error": "pending_approvals malformed (not a list)",
            "pending": [], "expired": [], "recent": [],
            "counts": {"pending": 0, "expired": 0, "total": 0},
        }
    swept_queue, swept_ids = sweep_expired([dict(r) for r in queue], now=now)
    if swept_ids:
        from ..harness.render import atomic_write

        updated = dict(payload)
        updated["pending_approvals"] = swept_queue
        state_path = state_dir / "supervisor" / "supervisor.json"
        atomic_write(
            state_path,
            json.dumps(updated, indent=2, sort_keys=True).encode("utf-8"),
            "0600",
        )
    return panel_view(swept_queue, now=now)


@plugins_router.get("/workflows")
def workflows(request: Request, response: Response) -> dict[str, Any]:
    """SC-T4-10 (first slice): declared workflow specs + run state.

    Read model over ``workflow_specs`` / ``workflow_runs`` in the
    state payload: specs validate (DAG, known stages/gates)
    or refuse by name; runs replay their ledger events into
    current state — a failed verification gate halts
    ``needs_owner``, never auto-retried. Read-only; unreadable
    state renders the honest unknown board.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from ..harness.workflow import WorkflowRefused, plan_workflow, replay_run

    _state_dir, payload, rows, error = _digest_inputs(request)
    if rows is None:
        return {"state": "unknown", "error": error or "state unreadable",
                "specs": [], "runs": []}
    specs_out: list[dict[str, Any]] = []
    raw_specs = payload.get("workflow_specs")
    if isinstance(raw_specs, list):
        for raw in raw_specs:
            if not isinstance(raw, dict):
                continue
            try:
                specs_out.append(plan_workflow(raw))
            except WorkflowRefused as exc:
                specs_out.append({
                    "workflow_id": str(raw.get("workflow_id") or ""),
                    "state": "refused", "code": exc.code, "reason": exc.reason})
    events = payload.get("mission_events")
    events = events if isinstance(events, list) else []
    runs_out: list[dict[str, Any]] = []
    raw_runs = payload.get("workflow_runs")
    if isinstance(raw_runs, list):
        for raw in raw_runs:
            if not isinstance(raw, dict):
                continue
            run_events = [
                e for e in events
                if isinstance(e, dict)
                and str(e.get("mission_id") or "") == str(raw.get("run_id") or "x")
            ]
            runs_out.append(replay_run(raw, run_events))
    return {"state": "ok", "specs": specs_out, "runs": runs_out}


@plugins_router.get("/images")
def agent_images(request: Request, response: Response) -> dict[str, Any]:
    """SC-T6-10 (first slice): declared seat images + readiness.

    Read model over seat rows carrying a declared ``image``
    ref: digest-pinned specs validate and manifest-check;
    mutable tags refuse by name (``mutable_tag``); a missing
    container tool is named, never assumed. Fresh-host
    readiness needs a verified manifest + tool + smoke pass —
    smoke evidence is not invented here, so images report
    ``not_ready`` with the gap named until a runner records one.
    Read-only; unreadable state renders the honest unknown board.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    import shutil as _shutil

    from ..harness.agent_image import (
        ImageRefused,
        fresh_host_check,
        plan_image,
        smoke_for_digest,
    )

    _state_dir, _payload, rows, error = _digest_inputs(request)
    if rows is None:
        return {"state": "unknown", "error": error or "state unreadable",
                "images": []}
    tool = _shutil.which("docker") or _shutil.which("podman")
    images: list[dict[str, Any]] = []
    for name in sorted(rows):
        row = rows.get(name)
        if not isinstance(row, dict):
            continue
        ref = str(row.get("image") or "")
        if not ref:
            continue
        try:
            spec = plan_image(
                ref,
                harness=str(row.get("image_harness") or row.get("harness") or ""),
                tools=list(row.get("image_tools") or []),
                skills=list(row.get("image_skills") or []),
            )
        except ImageRefused as exc:
            images.append({"seat": name, "ref": ref, "state": "refused",
                           "code": exc.code, "reason": exc.reason})
            continue
        smoke_records = _payload.get("image_smoke") if isinstance(_payload, dict) else None
        smoke_record = smoke_for_digest(
            smoke_records if isinstance(smoke_records, list) else [],
            digest=str(spec.get("digest") or ""),
            manifest=str(spec.get("manifest") or "") or None)
        smoke_outcome = (
            str(smoke_record.get("result") or "") if smoke_record else None)
        images.append({
            "seat": name,
            "spec": spec,
            "smoke": smoke_record,
            "fresh_host": fresh_host_check(
                    spec, container_tool=tool, smoke=smoke_outcome),
        })
    return {"state": "ok", "container_tool": tool, "images": images}


@plugins_router.get("/evaluation/configurations")
def evaluation_configurations(request: Request, response: Response) -> dict[str, Any]:
    """SC-T6-06 (configurations slice): outcomes by declared model config.

    Seats group by their row'''s declared ``virtual_model``;
    unconfigured seats are listed by name, never guessed into
    a group. Groups rank only within the sufficient cohort
    (pooled verified rate, pooled failure rate); small groups
    are labelled ``insufficient``. Receipts re-verify through
    the same SC-T6-08 seam as /evaluation. Read-only;
    unreadable state renders the unknown board.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from ..harness.evaluation import compare_configurations

    _state_dir, payload, rows, error = _digest_inputs(request)
    if rows is None:
        return {"state": "unknown", "error": error or "state unreadable",
                "ranked": [], "insufficient": [], "unconfigured": []}
    verified_ids: set[str] = set()
    receipts_dir = _state_dir / "receipts"
    if receipts_dir.is_dir():
        from ..harness.receipts import ProofReceipt, verify_receipt
        from ..seat_cli import JsonlTelemetryStore

        seat_id_by_name = {
            str(r.get("name") or ""): str(r.get("seat_id") or "")
            for r in rows.values() if isinstance(r, dict)
        }
        telemetry = JsonlTelemetryStore(_state_dir / "telemetry")
        for path in sorted(receipts_dir.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                receipt = ProofReceipt.from_dict(raw)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            seat_id = seat_id_by_name.get(receipt.seat_id, "")
            journal_records: list[dict[str, Any]] = []
            if seat_id:
                records, journal_error = _read_journal(_state_dir, seat_id)
                if not journal_error:
                    journal_records = records
            try:
                samples = telemetry.samples_for(seat_id) if seat_id else []
            except Exception:  # noqa: BLE001 - telemetry down = unverified
                samples = []
            result = verify_receipt(
                receipt, journal_records=journal_records, samples=samples)
            if result.ok:
                verified_ids.add(receipt.receipt_id or receipt.computed_digest())
    configs: dict[str, str | None] = {}
    for row in rows.values():
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "")
        if not name:
            continue
        declared = row.get("virtual_model")
        configs[name] = (
            str(declared) if isinstance(declared, str) and declared.strip()
            else None)
    return compare_configurations(
        payload, configs, verified_receipt_ids=verified_ids)


@plugins_router.get("/evaluation/trends")
def evaluation_trends(request: Request, response: Response) -> dict[str, Any]:
    """SC-T6-06 (trends slice): day-bucketed outcome history per seat.

    Terminal tasks bucket by outcome day; undated tasks count
    as ``undated_terminal``, never dropped or invented into a
    day. Buckets below the sample minimum are labelled
    ``insufficient``; direction compares the latest two
    sufficient buckets''' verified rates. Receipts re-verify
    through the same SC-T6-08 seam as /evaluation. Read-only;
    unreadable state renders the unknown board.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from ..harness.evaluation import evaluate_trends

    _state_dir, payload, rows, error = _digest_inputs(request)
    if rows is None:
        return {"state": "unknown", "error": error or "state unreadable",
                "trends": []}
    # Same verified-receipt computation as /evaluation (digest +
    # journal/ledger re-verification); factored inline by reuse
    # of the stored-receipts scan.
    verified_ids: set[str] = set()
    receipts_dir = _state_dir / "receipts"
    if receipts_dir.is_dir():
        from ..harness.receipts import ProofReceipt, verify_receipt
        from ..seat_cli import JsonlTelemetryStore

        seat_id_by_name = {
            str(r.get("name") or ""): str(r.get("seat_id") or "")
            for r in rows.values() if isinstance(r, dict)
        }
        telemetry = JsonlTelemetryStore(_state_dir / "telemetry")
        for path in sorted(receipts_dir.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                receipt = ProofReceipt.from_dict(raw)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            seat_id = seat_id_by_name.get(receipt.seat_id, "")
            journal_records: list[dict[str, Any]] = []
            if seat_id:
                records, journal_error = _read_journal(_state_dir, seat_id)
                if not journal_error:
                    journal_records = records
            try:
                samples = telemetry.samples_for(seat_id) if seat_id else []
            except Exception:  # noqa: BLE001 - telemetry down = unverified
                samples = []
            result = verify_receipt(
                receipt, journal_records=journal_records, samples=samples)
            if result.ok:
                verified_ids.add(receipt.receipt_id or receipt.computed_digest())
    seats = sorted(
        str(r.get("name") or "") for r in rows.values()
        if isinstance(r, dict) and r.get("name"))
    return evaluate_trends(
        payload, seats, verified_receipt_ids=verified_ids)


@plugins_router.get("/evaluations/schedule")
def evaluations_schedule(request: Request, response: Response) -> dict[str, Any]:
    """SC-T6-06 (scheduled slice): due suites + stored run records.

    Read-only: plans which declared schedules are due at request
    time (never-run / interval elapsed) from the supervisor
    payload's `evaluation_schedules`, and lists `evaluation_runs`
    records. Unreadable state renders the honest unknown board;
    duplicate schedules surface as a typed error field, never a
    fabricated empty plan.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from datetime import UTC, datetime

    from ..harness.evaluation import (
        EvaluationRefused,
        list_evaluation_runs,
        plan_scheduled_evaluations,
    )

    _state_dir, payload, rows, error = _digest_inputs(request)
    if rows is None:
        return {"state": "unknown", "error": error or "state unreadable",
                "due": [], "not_due": [], "invalid": [], "runs": []}
    schedules = payload.get("evaluation_schedules") if payload else None
    schedules = schedules if isinstance(schedules, list) else []
    try:
        plan = plan_scheduled_evaluations(
            payload, schedules, now=datetime.now(UTC))
    except EvaluationRefused as exc:
        return {"state": "unknown", "error": f"{exc.code}: {exc.reason}",
                "due": [], "not_due": [], "invalid": [], "runs": []}
    runs = list_evaluation_runs(payload)
    return {**plan, "runs": runs.get("runs", [])}

@plugins_router.get("/evaluations")
def evaluations(request: Request, response: Response) -> dict[str, Any]:
    """SC-T6-06 (evaluations slice): flat per-seat evaluation list.

    One record per seat in row order carrying its outcome sheet
    plus trend direction — the list view behind the dashboard
    evaluations surface. Receipts re-verify through the same
    SC-T6-08 seam as /evaluation (digest + journal/telemetry);
    unverifiable completions stay named, never assumed proven.
    Read-only; unreadable state renders the honest unknown board.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from ..harness.evaluation import list_evaluations

    _state_dir, payload, rows, error = _digest_inputs(request)
    if rows is None:
        return {"state": "unknown", "error": error or "state unreadable",
                "evaluations": []}
    seats = sorted(
        str(r.get("name") or "") for r in rows.values()
        if isinstance(r, dict) and r.get("name"))
    verified_ids: set[str] = set()
    receipts_dir = _state_dir / "receipts"
    if receipts_dir.is_dir():
        from ..harness.receipts import ProofReceipt, verify_receipt
        from ..seat_cli import JsonlTelemetryStore

        seat_id_by_name = {
            str(r.get("name") or ""): str(r.get("seat_id") or "")
            for r in rows.values() if isinstance(r, dict)
        }
        telemetry = JsonlTelemetryStore(_state_dir / "telemetry")
        for path in sorted(receipts_dir.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                receipt = ProofReceipt.from_dict(raw)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            seat_id = seat_id_by_name.get(receipt.seat_id, "")
            journal_records: list[dict[str, Any]] = []
            if seat_id:
                records, journal_error = _read_journal(_state_dir, seat_id)
                if not journal_error:
                    journal_records = records
            try:
                samples = telemetry.samples_for(seat_id) if seat_id else []
            except Exception: # noqa: BLE001 - telemetry down = unverified
                samples = []
            result = verify_receipt(
                receipt, journal_records=journal_records, samples=samples)
            if result.ok:
                verified_ids.add(receipt.receipt_id or receipt.computed_digest())
    return list_evaluations(
        payload, seats, verified_receipt_ids=verified_ids)

@plugins_router.get("/evaluation")
def evaluation(request: Request, response: Response) -> dict[str, Any]:
    """SC-T6-06 (first slice): measured outcomes per seat.

    Aggregates mission task outcomes + verified-receipt rates
    (receipt ids verified through the SC-T6-08 seam when a
    receipts dir is readable; otherwise completions stay
    unproven, never assumed) + telemetry ledger totals when a
    ledger is injected. Read-only; small samples are labelled
    ``insufficient`` and never ranked; unreadable state renders
    the honest unknown board.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from ..harness.evaluation import evaluate_all

    _state_dir, payload, rows, error = _digest_inputs(request)
    if rows is None:
        return {"state": "unknown", "error": error or "state unreadable",
                "ranked": [], "insufficient": []}
    seats = sorted(
        str(r.get("name") or "") for r in rows.values()
        if isinstance(r, dict) and r.get("name"))
    # Verified receipt ids: receipts on disk re-verified against the
    # seat's current journal + telemetry samples (the SC-T6-08
    # verifier seam the CLI uses); anything unverifiable simply
    # does not count as proven — completions stay named, not assumed.
    verified_ids: set[str] = set()
    receipts_dir = _state_dir / "receipts"
    if receipts_dir.is_dir():
        from ..harness.receipts import ProofReceipt, verify_receipt
        from ..seat_cli import JsonlTelemetryStore

        seat_id_by_name = {
            str(r.get("name") or ""): str(r.get("seat_id") or "")
            for r in rows.values() if isinstance(r, dict)
        }
        telemetry = JsonlTelemetryStore(_state_dir / "telemetry")
        for path in sorted(receipts_dir.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                receipt = ProofReceipt.from_dict(raw)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            seat_id = seat_id_by_name.get(receipt.seat_id, "")
            journal_records: list[dict[str, Any]] = []
            if seat_id:
                records, journal_error = _read_journal(_state_dir, seat_id)
                if not journal_error:
                    journal_records = records
            try:
                samples = telemetry.samples_for(seat_id) if seat_id else []
            except Exception:  # noqa: BLE001 - telemetry down = unverified
                samples = []
            result = verify_receipt(
                receipt, journal_records=journal_records, samples=samples)
            if result.ok:
                verified_ids.add(receipt.receipt_id or receipt.computed_digest())
    ledgers: dict[str, dict[str, Any]] = {}
    ledger_obj = getattr(request.app.state, "seat_credit_ledger", None)
    if ledger_obj is not None:
        try:
            for seat in seats:
                entries = ledger_obj.entries(seat)
                ledgers[seat] = {
                    "request_count": len(entries),
                    "prompt_tokens": sum(
                        int(getattr(e, "prompt_tokens", 0) or 0) for e in entries),
                    "completion_tokens": sum(
                        int(getattr(e, "completion_tokens", 0) or 0) for e in entries),
                    "estimated_cost_usd": None,
                    "unknown_cost_count": None,
                    "unknown_token_count": None,
                }
        except Exception:  # noqa: BLE001 - ledger down means unknown
            ledgers = {}
    return evaluate_all(
        payload, seats, ledgers=ledgers,
        verified_receipt_ids=verified_ids)


@plugins_router.get("/checkpoints")
def checkpoints(request: Request, response: Response) -> dict[str, Any]:
    """SC-T3-05 (checkpoints slice): applied-operation indexes per seat.

    Folds each seat'''s journal into the idempotency index
    (``scan_operations``): applied op_id -> latest seq,
    duplicates named with all their seqs, unsequenced op
    records counted (position unknown, never invented).
    Unreadable journals render ``state: unknown`` per seat —
    "already applied" is never claimed from absent evidence.
    Read-only.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from ..harness.checkpoints import scan_operations

    state_dir, _payload, rows, error = _digest_inputs(request)
    if rows is None:
        return {"state": "unknown", "error": error or "state unreadable",
                "seats": []}
    seats_out: list[dict[str, Any]] = []
    for name in sorted(rows):
        row = rows.get(name)
        if not isinstance(row, dict):
            continue
        seat_id = str(row.get("seat_id") or "")
        if not seat_id:
            continue

        if not _journal_path(state_dir, seat_id).exists():
            seats_out.append({
                "seat": name, "state": "unknown",
                "error": "journal missing; applied operations "
                         "cannot be claimed from absent evidence"})
            continue
        records, journal_error = _read_journal(state_dir, seat_id)
        if journal_error:
            seats_out.append({"seat": name, "state": "unknown",
                              "error": journal_error})
            continue
        index = scan_operations(records)
        seats_out.append({
            "seat": name,
            "state": "ok",
            "applied": index["applied"],
            "duplicates": index["duplicates"],
            "unsequenced": index["unsequenced"],
            "operations": index["operations"],
        })
    return {"state": "ok", "seats": seats_out}


@plugins_router.get("/recovery")
def recovery_plan(request: Request, response: Response) -> dict[str, Any]:
    """SC-T3-05 (first slice): continuity plans for interrupted seats.

    Joins watchdog verdicts + mission task states + leases +
    journal presence into one resume/needs-owner/blocked/skip
    plan per seat with live work. Read-only; unreadable state or
    journals render ``blocked``/unknown honestly — nothing
    resumes from absent evidence. Actual restart stays with the
    supervisor; apply via ``seat recover``.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from datetime import datetime as _dt

    from ..harness.recovery import plan_recovery

    state_dir, payload, rows, error = _digest_inputs(request)
    if rows is None:
        return {"state": "unknown", "error": error or "state unreadable",
                "plans": [], "counts": {"resume": 0, "needs_owner": 0,
                                         "blocked": 0, "skip": 0}}
    row_list = [r for r in rows.values() if isinstance(r, dict)]
    journals: dict[str, list[dict[str, Any]] | None] = {}
    journal_errors: dict[str, str] = {}
    for row in row_list:
        seat_id = str(row.get("seat_id") or "")
        name = str(row.get("name") or "")
        if not seat_id or not name:
            continue
        records, journal_error = _read_journal(state_dir, seat_id)
        if journal_error:
            journal_errors[name] = journal_error
        else:
            journals[name] = records
    return plan_recovery(
        payload, row_list, journals=journals,
        journal_errors=journal_errors, now=_dt.now(UTC))


@plugins_router.get("/for-you")
def for_you(request: Request, response: Response) -> dict[str, Any]:
    """SC-T1-05: the For You attention digest over this host.

    Aggregates blocked seats, pending approval rows, failed/
    quarantined seats, and completed-but-unverified tasks from the
    same state files the seat dashboard reads. Dismissals the
    owner recorded (``digest_dismissed`` in the state payload)
    filter items out; "all clear" is explicit only when the
    evidence slices are present and every category is empty —
    otherwise ``unknown``.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    _state_dir, payload, rows, error = _digest_inputs(request)
    if rows is None:
        panel = _unknown_panel(request, error=error or "state unreadable")
        panel["count"] = None
        panel["categories"] = {}
        panel["dismissed_count"] = 0
        return panel
    return _digest_body(request, payload, rows)


@plugins_router.get("/activity")
def activity_feed(
    request: Request, response: Response,
    limit: int = 20, category: str = "",
) -> dict[str, Any]:
    """SC-T1-05 (feed half): live activity feed over seat journals.

    Read-only roll-up of each seat's journal tail (newest first,
    bounded by ``limit`` 1..100, optional closed-vocabulary
    ``category`` filter). A seat whose journal is missing reports
    ``journal_state: missing`` with no entries; a corrupt journal
    reports ``journal_state: unknown`` with the error — an unread
    journal is never rendered as a clean empty feed. Unknown
    categories and out-of-range limits refuse by name.
    """
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    from ..harness.activity_feed import (
        CATEGORIES,
        FeedRefused,
        shape_feed,
    )
    from ..harness.seat_dashboard_view import _read_journal, _read_state_file

    if category and category not in CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail=f"unknown category {category!r}; vocabulary is {CATEGORIES}")
    state_dir = dashboard_state_dir(request)
    rows, error = _read_state_file(state_dir)
    if rows is None:
        return {
            "state": "unknown",
            "error": error or "state unreadable",
            "seats": [],
            "seats_known": 0,
            "seats_total": 0,
            "limit": limit,
            "categories": list(CATEGORIES),
        }
    per_seat: dict[str, list[dict[str, Any]] | None] = {}
    states: dict[str, str] = {}
    errors: dict[str, str] = {}
    for row in rows.values():
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "")
        seat_id = str(row.get("seat_id") or "")
        if not name:
            continue
        records, journal_error = _read_journal(state_dir, seat_id)
        if journal_error:
            per_seat[name] = None
            states[name] = "unknown"
            errors[name] = journal_error
        elif not records:
            per_seat[name] = []
            states[name] = "missing"
        else:
            per_seat[name] = records
            states[name] = "ok"
    try:
        body = shape_feed(
            per_seat, limit=limit,
            categories=(category,) if category else None,
            journal_states=states, errors=errors)
    except FeedRefused as exc:
        raise HTTPException(status_code=400, detail=exc.reason) from exc
    return body


@plugins_router.post("/for-you/dismiss")
def for_you_dismiss(
    request: Request, response: Response, body: dict[str, Any]
) -> dict[str, Any]:
    """SC-T1-05: record a dismissal (the digest's one recorded action).

    Body: ``{"dismiss": [ids], "undismiss": [ids]}`` — ids are the
    digest item ids from ``GET /dashboard/for-you``. Stored in the
    supervisor state payload (no new tables); nothing else is
    mutated, and the response carries the refreshed digest.
    """
    from ..harness.attention_digest import apply_dismissals
    from ..harness.render import atomic_write

    dismiss = body.get("dismiss") or []
    undismiss = body.get("undismiss") or []
    if not isinstance(dismiss, list) or not isinstance(undismiss, list):
        response.status_code = 400
        return {"error": "dismiss/undismiss must be lists of item ids"}
    state_dir, payload, rows, error = _digest_inputs(request)
    if rows is None:
        response.status_code = 409
        return {"error": f"no readable supervisor state: {error}"}
    state_path = state_dir / "supervisor" / "supervisor.json"
    if not state_path.exists():
        response.status_code = 409
        return {"error": "no supervisor state to record a dismissal in"}
    updated = apply_dismissals(dict(payload), dismiss=dismiss, undismiss=undismiss)
    atomic_write(
        state_path,
        json.dumps(updated, indent=2, sort_keys=True).encode("utf-8"),
        "0600",
    )
    _rows2, _err2 = rows, error
    body_out = _digest_body(request, updated, _rows2)
    body_out["dismissed_ids"] = updated.get("digest_dismissed") or []
    return body_out


@plugins_router.post("/approvals/{request_id}/answer")
def approval_answer(
    request_id: str, request: Request, response: Response, body: dict[str, Any]
) -> dict[str, Any]:
    """SC-T6-04 (seat-protocol slice): owner answers on the queue row.

    Body: ``{"answer": "allow-once"|"allow-session"|"deny",
    "by": <who, optional>}``. Closed vocabulary; expired rows
    refuse 409 ``request_expired`` and never grant. The answer is
    recorded on the row in the state payload and ledgered
    ``approval.answered``; unknown ids 404, bad vocabulary 400.
    """
    from ..harness.approvals import ApprovalRefused, ApprovalRequest, plan_answer
    from ..harness.render import atomic_write

    answer = str(body.get("answer") or "")
    answered_by = str(body.get("by") or "owner")
    state_dir, payload, rows, error = _digest_inputs(request)
    if rows is None:
        response.status_code = 409
        return {"error": f"no readable supervisor state: {error}"}
    state_path = state_dir / "supervisor" / "supervisor.json"
    queue = payload.get("pending_approvals")
    if not isinstance(queue, list):
        queue = []
    found = next(
        (r for r in queue if str(r.get("request_id")) == request_id), None)
    if found is None:
        response.status_code = 404
        return {"error": f"approval request {request_id!r} is unknown"}
    try:
        decided = plan_answer(
            ApprovalRequest.from_dict(found), answer, answered_by=answered_by)
    except ApprovalRefused as exc:
        response.status_code = 400 if exc.code == "unknown_answer" else 409
        return {"error": exc.reason, "code": exc.code}
    found.clear()
    found.update(decided.as_dict())
    payload["pending_approvals"] = queue
    events = payload.get("mission_events")
    if not isinstance(events, list):
        events = []
        payload["mission_events"] = events
    events.append({
        "mission_id": "", "task_id": "", "kind": "approval.answered",
        "at": decided.answered_at,
        "detail": f"request_id={request_id} answer={answer} by={answered_by}",
    })
    atomic_write(
        state_path,
        json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"),
        "0600",
    )
    return decided.as_dict()


def _credit_totals_view(request: Request) -> dict[str, Any]:
    """Whole-host P-8 totals when a ledger is injected; else unknown."""
    ledger = getattr(request.app.state, "seat_credit_ledger", None)
    if ledger is None:
        return {"state": "unknown", "spend_micro_usd": None, "entry_count": None}
    try:
        tenants = getattr(ledger, "tenants", None)
        names = list(tenants()) if callable(tenants) else []
    except Exception:  # noqa: BLE001 - ledger down means unknown
        return {"state": "unknown", "spend_micro_usd": None, "entry_count": None}
    spend = 0
    count = 0
    for tenant in names:
        try:
            entries = ledger.entries(tenant)
            balance = ledger.balance_micro_usd(tenant)
        except Exception:  # noqa: BLE001 - one bad tenant stays unknown
            return {"state": "unknown", "spend_micro_usd": None, "entry_count": None}
        count += len(entries)
        spend += -balance if balance < 0 else 0
    return {
        "state": "known",
        "spend_micro_usd": spend,
        "entry_count": count,
        "tenant_count": len(names),
    }


@plugins_router.get("/plugins")
def list_plugins(request: Request, response: Response) -> dict[str, Any]:
    """SC-T2-05: plugin cards; data == ``sabiroute plugins --json`` + counts."""
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    return _plugins_view(request)
