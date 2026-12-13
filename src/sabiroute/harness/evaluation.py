"""SC-T6-06 (first slice): Agent Performance and Evaluation Engine.

The row asks for evaluating seats, harnesses, and model
configurations on *measured task outcomes*, with metrics that
reconcile with source task records and small samples labelled
insufficient. The evidence seams already exist: mission
task states (``harness/missions.py``), verified proof receipts
(``harness/receipts.py``, SC-T6-08), and telemetry ledger
entries (``harness/telemetry.py``).

This slice is the measured-outcome core:

- :func:`evaluate_seat` aggregates one seat's mission tasks
  into outcome counts (completed / failed / cancelled /
  live), carries the *verified completion rate* (verified
  receipts over completions — an unverified completion is
  measured but never counted as proven), reconciles task
  outcomes against receipt outcomes (completed tasks without
  verified receipts are named, not hidden), and folds in the
  telemetry ledger totals when present (unknown counts stay
  unknown, never zero-filled);
- samples below ``min_samples`` are labelled
  ``insufficient`` with the sample size named — a verdict on
  two tasks is not a verdict;
- :func:`evaluate_all` ranks seats only within the sufficient
  cohort (insufficient seats are listed, never ranked into a
  false ordering), unknown state renders ``state: unknown``.

No new tables: evaluation is computed from the state payload
(``missions``) plus injected ledger entries; receipts are
verified through the existing SC-T6-08 verifier. Longitudinal
trend/engine slices remain the Large remainder.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

DEFAULT_MIN_SAMPLES = 5

_TERMINAL = frozenset({"completed", "failed", "cancelled"})
_LIVE = frozenset({"pending", "assigned", "running", "paused"})

def _tasks_for_seat(payload: dict[str, Any], seat: str) -> list[dict[str, Any]]:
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
            if str(raw.get("seat") or "") != seat:
                continue
            out.append({
                "mission_id": str(mission_id),
                "task_id": str(task_id),
                "status": str(raw.get("status") or "pending"),
                "receipt_id": raw.get("receipt_id"),
                "title": str(raw.get("title") or ""),
"created_at": str(raw.get("created_at") or ""),
"updated_at": str(raw.get("updated_at") or ""),
            })
    return out

def _money(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return str(Decimal(str(value)))
    except Exception:  # noqa: BLE001 - money rendering never crashes eval
        return None

def evaluate_seat(
    payload: dict[str, Any],
    seat: str,
    *,
    ledger: dict[str, Any] | None = None,
    verified_receipt_ids: Any = None,
    min_samples: int = DEFAULT_MIN_SAMPLES,
) -> dict[str, Any]:
    """Measured outcome sheet for one seat (pure).

    ``verified_receipt_ids`` is the set of receipt ids the
    SC-T6-08 verifier accepted (injected by the caller/route —
    evaluation never re-verifies silently). Completed tasks
    carrying a verified receipt id count as proven; completions
    without one are named in ``unverified_completions``.
    """
    tasks = _tasks_for_seat(payload or {}, seat)
    verified = set(verified_receipt_ids or ())
    by_status: dict[str, int] = {}
    for task in tasks:
        by_status[task["status"]] = by_status.get(task["status"], 0) + 1
    completed = by_status.get("completed", 0)
    proven = [
        t for t in tasks
        if t["status"] == "completed"
        and t.get("receipt_id") and str(t["receipt_id"]) in verified
    ]
    unverified = [
        {"mission_id": t["mission_id"], "task_id": t["task_id"],
         "receipt_id": t.get("receipt_id")}
        for t in tasks
        if t["status"] == "completed"
        and not (t.get("receipt_id") and str(t["receipt_id"]) in verified)
    ]
    terminal = sum(by_status.get(s, 0) for s in _TERMINAL)
    live = sum(by_status.get(s, 0) for s in _LIVE)
    samples = len(tasks)
    sufficient = samples >= min_samples
    sheet: dict[str, Any] = {
        "seat": seat,
        "state": "ok" if sufficient else "insufficient",
        "samples": samples,
        "min_samples": min_samples,
        "by_status": dict(sorted(by_status.items())),
        "terminal": terminal,
        "live": live,
        "completed": completed,
        "proven_completions": len(proven),
        "verified_rate": (
            (len(proven) / completed) if completed else None),
        "failure_rate": (
            (by_status.get("failed", 0) / terminal) if terminal else None),
        "unverified_completions": unverified,
        "ledger": None,
    }
    if ledger is not None:
        sheet["ledger"] = {
            "request_count": ledger.get("request_count"),
            "prompt_tokens": ledger.get("prompt_tokens"),
            "completion_tokens": ledger.get("completion_tokens"),
            "estimated_cost_usd": _money(ledger.get("estimated_cost_usd")),
            "unknown_cost_count": ledger.get("unknown_cost_count"),
            "unknown_token_count": ledger.get("unknown_token_count"),
        }
    return sheet

def evaluate_all(
    payload: dict[str, Any] | None,
    seats: list[str],
    *,
    ledgers: dict[str, dict[str, Any]] | None = None,
    verified_receipt_ids: Any = None,
    min_samples: int = DEFAULT_MIN_SAMPLES,
) -> dict[str, Any]:
    """Rank seats within the sufficient cohort only.

    Insufficient seats are listed with their sample sizes,
    never ranked into a false ordering. ``payload=None`` means
    the evidence could not be read: ``state: unknown``.
    """
    if payload is None:
        return {"state": "unknown", "ranked": [], "insufficient": []}
    sheets = [
        evaluate_seat(
            payload, seat,
            ledger=(ledgers or {}).get(seat),
            verified_receipt_ids=verified_receipt_ids,
            min_samples=min_samples)
        for seat in seats
    ]
    ranked = [s for s in sheets if s["state"] == "ok"]
    ranked.sort(
        key=lambda s: (
            -(s["verified_rate"] or 0.0),
            (s["failure_rate"] if s["failure_rate"] is not None else 1.0),
            s["seat"]))
    insufficient = [s for s in sheets if s["state"] != "ok"]
    return {
        "state": "ok",
        "ranked": ranked,
        "insufficient": insufficient,
        "counts": {
            "seats": len(sheets),
            "ranked": len(ranked),
            "insufficient": len(insufficient),
        },
    }


def _parse_stamp(value: Any) -> datetime | None:
    """Parse an ISO stamp to an aware datetime; None if unusable."""
    from datetime import UTC

    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)

def _iso_now(clock: Any) -> str:
    """Render the injected clock’s instant as ISO text."""
    moment = clock() if callable(clock) else clock
    isoformat = getattr(moment, "isoformat", None)
    return str(isoformat()) if callable(isoformat) else str(moment)

def _bucket_day(stamp: str) -> str | None:
    """ISO date bucket for a task stamp; None when unparseable."""
    text = str(stamp or "").strip()
    if not text:
        return None
    try:
        from datetime import datetime

        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.date().isoformat()

def seat_trend(
    payload: dict[str, Any],
    seat: str,
    *,
    verified_receipt_ids: Any = None,
    min_samples: int = DEFAULT_MIN_SAMPLES,
) -> dict[str, Any]:
    """Day-bucketed outcome history for one seat (pure).

    Terminal tasks bucket by ``updated_at`` day (when the
    outcome landed); unparseable stamps count as ``undated``
    — never silently dropped or invented into a day. Each
    bucket carries the same honest rates as the sheet
    (verified rate over completions, failure rate over
    terminal); buckets below ``min_samples`` are labelled
    ``insufficient``. ``direction`` compares the latest two
    sufficient buckets''' verified rates (``improving`` /
    ``declining`` / ``flat``), and is ``insufficient`` when
    fewer than two suffice — a one-bucket trend is not a trend.
    """
    verified = set(verified_receipt_ids or ())
    tasks = _tasks_for_seat(payload or {}, seat)
    buckets: dict[str, dict[str, Any]] = {}
    undated = 0
    for task in tasks:
        if task["status"] not in _TERMINAL:
            continue
        day = _bucket_day(task["updated_at"]) or _bucket_day(task["created_at"])
        if day is None:
            undated += 1
            continue
        bucket = buckets.setdefault(day, {
            "day": day, "samples": 0, "completed": 0, "failed": 0,
            "cancelled": 0, "proven": 0,
        })
        bucket["samples"] += 1
        bucket[task["status"]] = bucket.get(task["status"], 0) + 1
        if (task["status"] == "completed" and task.get("receipt_id")
                and str(task["receipt_id"]) in verified):
            bucket["proven"] += 1
    ordered = [buckets[day] for day in sorted(buckets)]
    for bucket in ordered:
        bucket["verified_rate"] = (
            bucket["proven"] / bucket["completed"]
            if bucket["completed"] else None)
        terminal = bucket["samples"]
        bucket["failure_rate"] = (
            bucket["failed"] / terminal if terminal else None)
        bucket["state"] = (
            "ok" if bucket["samples"] >= min_samples else "insufficient")
    sufficient = [b for b in ordered if b["state"] == "ok"
                  and b["verified_rate"] is not None]
    if len(sufficient) >= 2:
        delta = sufficient[-1]["verified_rate"] - sufficient[-2]["verified_rate"]
        direction = ("improving" if delta > 0 else
                     "declining" if delta < 0 else "flat")
    else:
        delta = None
        direction = "insufficient"
    return {
        "seat": seat,
        "state": "ok" if ordered else "unknown",
        "buckets": ordered,
        "undated_terminal": undated,
        "direction": direction,
        "verified_rate_delta": delta,
    }

def evaluate_trends(
    payload: dict[str, Any] | None,
    seats: list[str],
    *,
    verified_receipt_ids: Any = None,
    min_samples: int = DEFAULT_MIN_SAMPLES,
) -> dict[str, Any]:
    """Trends per seat; ``payload=None`` renders unknown."""
    if payload is None:
        return {"state": "unknown", "trends": []}
    return {
        "state": "ok",
        "trends": [
            seat_trend(payload, seat,
                       verified_receipt_ids=verified_receipt_ids,
                       min_samples=min_samples)
            for seat in seats
        ],
    }


def compare_configurations(
    payload: dict[str, Any] | None,
    configs: dict[str, str | None],
    *,
    verified_receipt_ids: Any = None,
    min_samples: int = DEFAULT_MIN_SAMPLES,
) -> dict[str, Any]:
    """Outcome sheets grouped by declared model configuration.

    ``configs`` maps seat -> its declared ``virtual_model``
    (``None``/missing = unconfigured: listed by name, never
    guessed into a group). Each configured group aggregates
    its seats''' sheets under the same honest rules: samples
    sum, verified rate counts only proven completions (pooled
    proven / pooled completed), failure rate over pooled
    terminal. Groups below ``min_samples`` are labelled
    ``insufficient`` and never ranked; sufficient groups rank
    by verified rate desc, failure rate asc — same cohort rule
    as seats, one level up. ``payload=None`` renders unknown.
    """
    if payload is None:
        return {"state": "unknown", "ranked": [], "insufficient": [],
                "unconfigured": []}
    sheets = {
        seat: evaluate_seat(payload, seat,
                            verified_receipt_ids=verified_receipt_ids,
                            min_samples=min_samples)
        for seat in configs
    }
    groups: dict[str, list[str]] = {}
    unconfigured: list[str] = []
    for seat, model in configs.items():
        name = str(model).strip() if model else ""
        if name:
            groups.setdefault(name, []).append(seat)
        else:
            unconfigured.append(seat)
    ranked: list[dict[str, Any]] = []
    insufficient: list[dict[str, Any]] = []
    for model, seats in sorted(groups.items()):
        members = [sheets[s] for s in seats]
        samples = sum(m["samples"] for m in members)
        completed = sum(m["completed"] for m in members)
        proven = sum(m["proven_completions"] for m in members)
        terminal = sum(m["terminal"] for m in members)
        failed = sum(
            int(m["by_status"].get("failed", 0)) for m in members)
        group = {
            "configuration": model,
            "seats": sorted(seats),
            "state": "ok" if samples >= min_samples else "insufficient",
            "samples": samples,
            "min_samples": min_samples,
            "completed": completed,
            "proven_completions": proven,
            "verified_rate": (proven / completed) if completed else None,
            "failure_rate": (failed / terminal) if terminal else None,
            "unverified_completions": [
                item for m in members
                for item in m["unverified_completions"]
            ],
        }
        (ranked if group["state"] == "ok" else insufficient).append(group)
    ranked.sort(
        key=lambda g: (
            -(g["verified_rate"] or 0.0),
            (g["failure_rate"] if g["failure_rate"] is not None else 1.0),
            g["configuration"]))
    return {
        "state": "ok",
        "ranked": ranked,
        "insufficient": insufficient,
        "unconfigured": sorted(unconfigured),
        "counts": {
            "configurations": len(ranked) + len(insufficient),
            "ranked": len(ranked),
            "insufficient": len(insufficient),
            "unconfigured_seats": len(unconfigured),
        },
    }


def list_evaluations(
    payload: dict[str, Any] | None,
    seats: list[str],
    *,
    verified_receipt_ids: Any = None,
    min_samples: int = DEFAULT_MIN_SAMPLES,
) -> dict[str, Any]:
    """Flat per-seat evaluation records (pure).

    One record per seat in input order — the list view the
    evaluations surface serves. Each record carries the full
    outcome sheet (same honest rules as :func:`evaluate_seat`:
    verified rates count only proven completions, small
    samples labelled ``insufficient`` with sizes named,
    unverified completions named by receipt id) plus the
    trend ``direction`` from :func:`seat_trend` when the seat
    carries, so a flat list still shows trajectory without
    inventing one (``direction`` is ``insufficient`` below two
    sufficient buckets). ``payload=None`` renders
    ``state: unknown`` with an empty list — unknown evidence is
    never rendered as an empty ok board.
    """
    if payload is None:
        return {"state": "unknown", "evaluations": []}
    records: list[dict[str, Any]] = []
    for seat in seats:
        sheet = evaluate_seat(
            payload, seat,
            verified_receipt_ids=verified_receipt_ids,
            min_samples=min_samples)
        trend = seat_trend(
            payload, seat,
            verified_receipt_ids=verified_receipt_ids,
            min_samples=min_samples)
        records.append({
            **sheet,
            "direction": trend.get("direction"),
            "trend_buckets": trend.get("buckets"),
        })
    return {
        "state": "ok",
        "evaluations": records,
        "counts": {
            "seats": len(records),
            "ok": sum(1 for r in records if r["state"] == "ok"),
            "insufficient": sum(
                1 for r in records if r["state"] != "ok"),
        },
    }


class EvaluationRefused(Exception):
    """Typed refusal for benchmark-suite misuse."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

def run_benchmark(
    payload: dict[str, Any] | None,
    suite: dict[str, Any],
    *,
    verified_receipt_ids: Any = None,
    min_samples: int = DEFAULT_MIN_SAMPLES,
) -> dict[str, Any]:
    """Run a declared benchmark suite over measured outcomes (pure).

    A suite is ``{"cases": [{"case_id", "task_id"}...]}`` — the
    declared, versioned probe set. Each case maps to one
    measured task record (by ``task_id`` across missions); the
    seat under test is derived from the task''s assigned seat,
    never claimed by the suite. Each case scores honestly:
    terminal tasks count their by-status outcome, live tasks
    score ``live`` (never a result), missing tasks score
    ``missing`` (the suite probed work that never ran — named,
    never dropped). Completed without a verified receipt
    scores ``unverified`` naming the receipt id. Per-seat
    aggregates follow the sheet rules (``verified_rate`` over
    completed, ``failure_rate`` over terminal) and rank only
    suites with at least ``min_samples`` scored cases; seats
    count their case memberships once per case.

    Refusals (typed, before any scoring): a suite with no
    cases refuses ``empty_suite`` (an empty benchmark is not a
    pass); duplicate case ids refuse ``duplicate_case``;
    malformed cases refuse ``malformed_case``. ``payload=None``
    renders ``state: unknown`` — unknown evidence is never an
    empty ok board.
    """
    if payload is None:
        return {"state": "unknown", "cases": [], "seats": []}
    if not isinstance(suite, dict):
        raise EvaluationRefused(
            "malformed_case", "suite must be an object with cases")
    cases_in = suite.get("cases")
    if not isinstance(cases_in, list) or not cases_in:
        raise EvaluationRefused(
            "empty_suite",
            "benchmark suite declares no cases; an empty suite "
            "is not a result — declare the probe set first")
    seen: set[str] = set()
    normalised: list[tuple[str, str]] = []
    for case in cases_in:
        if not isinstance(case, dict):
            raise EvaluationRefused(
                "malformed_case", f"case {case!r} is not an object")
        case_id = str(case.get("case_id") or "").strip()
        task_id = str(case.get("task_id") or "").strip()
        if not case_id or not task_id:
            raise EvaluationRefused(
                "malformed_case",
                f"case {case!r} needs both case_id and task_id")
        if case_id in seen:
            raise EvaluationRefused(
                "duplicate_case",
                f"case {case_id!r} declared twice; suites name "
                "each probe once")
        seen.add(case_id)
        normalised.append((case_id, task_id))
    # Index tasks by id across missions (first record wins;
    # task ids are unique per mission by construction).
    by_task: dict[str, dict[str, Any]] = {}
    missions = payload.get("missions")
    missions = missions if isinstance(missions, dict) else {}
    for mission in missions.values():
        if not isinstance(mission, dict):
            continue
        tasks = mission.get("tasks")
        if not isinstance(tasks, dict):
            continue
        for task_id, raw in tasks.items():
            if isinstance(raw, dict) and str(task_id) not in by_task:
                by_task[str(task_id)] = raw
    verified = set(verified_receipt_ids or ())
    scored: list[dict[str, Any]] = []
    per_seat: dict[str, dict[str, Any]] = {}
    for case_id, task_id in normalised:
        raw = by_task.get(task_id)
        if raw is None:
            scored.append({
                "case_id": case_id, "task_id": task_id, "seat": None,
                "outcome": "missing", "status": None,
                "receipt_id": None})
            continue
        seat = str(raw.get("seat") or "") or None
        status = str(raw.get("status") or "")
        receipt_id = str(raw.get("receipt_id") or "") or None
        if status == "completed":
            outcome = "verified" if receipt_id in verified else "unverified"
        elif status == "failed":
            outcome = "failed"
        elif status == "cancelled":
            outcome = "cancelled"
        elif status in ("pending", "assigned", "running", "paused"):
            outcome = "live"
        else:
            outcome = "live"
        scored.append({
            "case_id": case_id, "task_id": task_id, "seat": seat,
            "outcome": outcome, "status": status,
            "receipt_id": receipt_id})
        if seat is not None:
            agg = per_seat.setdefault(seat, {
                "seat": seat, "cases": 0, "verified": 0,
                "unverified": 0, "failed": 0, "cancelled": 0,
                "live": 0, "completed": 0, "terminal": 0})
            agg["cases"] += 1
            if outcome in agg:
                agg[outcome] += 1
            if status == "completed":
                agg["completed"] += 1
            if status in ("completed", "failed", "cancelled"):
                agg["terminal"] += 1
    seats_out: list[dict[str, Any]] = []
    for seat in sorted(per_seat):
        agg = per_seat[seat]
        agg["verified_rate"] = (
            agg["verified"] / agg["completed"]) if agg["completed"] else None
        agg["failure_rate"] = (
            agg["failed"] / agg["terminal"]) if agg["terminal"] else None
        agg["state"] = ("ok" if agg["cases"] >= min_samples
                        else "insufficient")
        agg["min_samples"] = min_samples
        seats_out.append(agg)
    ranked = sorted(
        (a for a in seats_out if a["state"] == "ok"),
        key=lambda a: (-(a["verified_rate"] or 0.0),
                       (a["failure_rate"]
                        if a["failure_rate"] is not None else 1.0),
                       a["seat"]))
    return {
        "state": "ok",
        "cases": scored,
        "seats": seats_out,
        "ranked": [a["seat"] for a in ranked],
        "counts": {
            "cases": len(scored),
            "verified": sum(1 for c in scored if c["outcome"] == "verified"),
            "unverified": sum(1 for c in scored if c["outcome"] == "unverified"),
            "missing": sum(1 for c in scored if c["outcome"] == "missing"),
            "live": sum(1 for c in scored if c["outcome"] == "live"),
            "seats": len(seats_out),
        },
    }


# --- scheduled re-evaluation runs ---------------------------------------

_EVAL_RUNS_KEY = "evaluation_runs"

def _eval_runs(payload: dict[str, Any]) -> dict[str, Any]:
    runs = payload.get(_EVAL_RUNS_KEY)
    if not isinstance(runs, dict):
        runs = {}
        payload[_EVAL_RUNS_KEY] = runs
    return runs

def plan_scheduled_evaluations(
    payload: dict[str, Any] | None,
    schedules: list[dict[str, Any]],
    *,
    now: datetime,
) -> dict[str, Any]:
    """Which scheduled suites are due at `now` (pure).

    A schedule is {"suite_id", "interval_s", "last_run_at"}.
    Due = never run, or interval elapsed since last run. Invalid
    schedules (missing id/interval) are listed in `invalid` by
    index and never run; duplicate suite_ids refuse
    `duplicate_schedule`. Payload None -> state unknown.
    """
    if payload is None:
        return {"state": "unknown", "due": [], "not_due": [], "invalid": []}
    seen: set[str] = set()
    due: list[dict[str, Any]] = []
    not_due: list[dict[str, Any]] = []
    invalid: list[int] = []
    for idx, sched in enumerate(schedules or []):
        if not isinstance(sched, dict):
            invalid.append(idx)
            continue
        suite_id = str(sched.get("suite_id") or "").strip()
        try:
            interval = float(sched.get("interval_s"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            interval = -1.0
        if not suite_id or interval <= 0:
            invalid.append(idx)
            continue
        if suite_id in seen:
            raise EvaluationRefused(
                "duplicate_schedule",
                f"schedule for suite {suite_id!r} declared twice")
        seen.add(suite_id)
        last = _parse_stamp(sched.get("last_run_at"))
        entry = {"suite_id": suite_id, "interval_s": interval,
                 "last_run_at": sched.get("last_run_at")}
        if last is None:
            due.append({**entry, "reason": "never_run"})
        else:
            elapsed = (now - last).total_seconds()
            entry["elapsed_s"] = elapsed
            if elapsed >= interval:
                due.append({**entry, "reason": "interval_elapsed"})
            else:
                not_due.append(entry)
    return {"state": "ok", "due": due, "not_due": not_due, "invalid": invalid}

def record_evaluation_run(
    payload_store: Any,
    suite_id: str,
    result: dict[str, Any],
    *,
    clock: Any,
) -> dict[str, Any]:
    """Ledger one benchmark run record in the supervisor payload.

    Refuses `usage` on empty suite_id; refuses storing a result
    whose state is not "ok" (`run_not_ok`) — unknown evidence is
    never recorded as a successful run. Record carries case
    counts and per-seat ranked list from the result.
    """
    sid = str(suite_id or "").strip()
    if not sid:
        raise EvaluationRefused("usage", "suite_id is required to record a run")
    if not isinstance(result, dict) or result.get("state") != "ok":
        raise EvaluationRefused(
            "run_not_ok",
            "only ok benchmark results are recorded as runs; "
            "unknown/failed evidence is never stored as success")
    stamp = _iso_now(clock)
    raw_counts = result.get("counts")
    counts: dict[str, Any] = dict(raw_counts) if isinstance(raw_counts, dict) else {}
    record = {
        "suite_id": sid,
        "ran_at": stamp,
        "ranked": list(result.get("ranked") or []),
        "counts": dict(counts),
    }
    with payload_store.transaction() as payload:
        _eval_runs(payload)[sid] = record
    return record

def list_evaluation_runs(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Stored run records sorted by suite_id. None -> unknown."""
    if payload is None:
        return {"state": "unknown", "runs": []}
    runs = payload.get(_EVAL_RUNS_KEY)
    runs = runs if isinstance(runs, dict) else {}
    return {"state": "ok",
            "runs": [runs[k] for k in sorted(runs)]}

__all__ = [
    "DEFAULT_MIN_SAMPLES",
    "evaluate_all",
    "evaluate_seat",
    "compare_configurations",
    "evaluate_trends",
    "list_evaluations",
    "EvaluationRefused",
    "run_benchmark",
    "plan_scheduled_evaluations",
    "record_evaluation_run",
    "list_evaluation_runs",
    "seat_trend",
]
