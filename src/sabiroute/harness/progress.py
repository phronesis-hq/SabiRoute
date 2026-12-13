"""SC-T1-08: per-seat progress and work slices.

Progress *within* a task, derived only from recorded evidence: the
seat's file journal (writes with undoable seqs still live), its
supervisor event stream (latest lifecycle transition), and its
mailbox (unconsumed messages awaiting it). Nothing is invented: a
seat with no journal, no events and no mail reports empty slices and
an honest ``unknown`` phase — never a percentage.

Work slices are the journal's own write groups keyed by relative
path: one slice per touched file, each with its live (not-yet-undone)
write count and latest recorded time. A slice is one unit of work a
reviewer can inspect or undo.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any


def _parse_ts(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None

def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None

def work_slices(
    journal_records: Iterable[dict[str, Any]],
    *,
    undone_seqs: Iterable[int] = (),
) -> list[dict[str, Any]]:
    """Group live journal writes into per-file work slices.

    Write records carry ``after_sha256`` (the Journal contract);
    undo records name the seqs they reverse. Only writes survive as
    slice evidence; a slice whose writes are all undone disappears.
    """
    undone = {int(s) for s in undone_seqs}
    slices: dict[str, dict[str, Any]] = {}
    for record in journal_records:
        if "after_sha256" not in record:
            continue  # undo/meta records are not work evidence
        raw_seq = record.get("seq")
        if raw_seq is None:
            continue
        try:
            seq = int(raw_seq)
        except (TypeError, ValueError):
            continue
        if seq in undone:
            continue
        path = str(record.get("relative_path") or "<unknown>")
        ts = _parse_ts(record.get("ts"))
        bucket = slices.setdefault(path, {
            "path": path, "writes": 0, "live_seqs": [],
            "first_at": None, "last_at": None,
            "_times": [],
        })
        bucket["writes"] += 1
        bucket["live_seqs"].append(seq)
        if ts is not None:
            bucket["_times"].append(ts)
    out: list[dict[str, Any]] = []
    for path in sorted(slices):
        bucket = slices[path]
        times: list[datetime] = bucket.pop("_times")
        bucket["first_at"] = _iso(min(times)) if times else None
        bucket["last_at"] = _iso(max(times)) if times else None
        out.append(bucket)
    return out

def latest_event(events: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    tail = [e for e in events if isinstance(e, dict)]
    return tail[-1] if tail else None

def derive_phase(
    row_status: str | None,
    *,
    has_slices: bool,
    last_write_at: datetime | None,
    last_event: dict[str, Any] | None,
    now: datetime,
    idle_after_s: float = 300.0,
) -> str:
    """Name the seat's phase from evidence only (never a percentage).

    running + recent write = working; running + slices but stale
    write = idle-in-task; freshly started with no writes = starting;
    parked/down/failed statuses pass through as the phase.
    """
    status = (row_status or "unknown").lower()
    if status in {"parked", "down", "failed", "quarantined", "blocked"}:
        return status
    if status != "up" and status != "running":
        return "unknown" if status == "unknown" else status
    if last_write_at is not None:
        age = (now - last_write_at).total_seconds()
        if age <= idle_after_s:
            return "working"
        return "idle-in-task" if has_slices else "idle"
    if has_slices:
        return "idle-in-task"
    return "starting"

def seat_progress(
    *,
    row: dict[str, Any] | None,
    journal_records: Iterable[dict[str, Any]] = (),
    events: Iterable[dict[str, Any]] = (),
    inbox_count: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Assemble one seat's progress view from recorded evidence only."""
    records = [r for r in journal_records if isinstance(r, dict)]
    undone: set[int] = set()
    for record in records:
        raw = record.get("undoes_seq")
        if isinstance(raw, (int, str)) and str(raw).lstrip("-").isdigit():
            undone.add(int(raw))
    slices = work_slices(records, undone_seqs=undone)
    writes = [r for r in records if "after_sha256" in r]
    undone_writes = sum(1 for r in writes if _seq(r) in undone)
    parsed_times: list[datetime | None] = [_parse_ts(r.get("ts")) for r in writes]
    write_times: list[datetime] = [t for t in parsed_times if t is not None]
    last_write: datetime | None = max(write_times) if write_times else None
    event_list = [e for e in events if isinstance(e, dict)]
    last_event = latest_event(event_list)
    current = now or datetime.now(UTC)
    status = str((row or {}).get("status") or "unknown")
    phase = derive_phase(
        status, has_slices=bool(slices), last_write_at=last_write,
        last_event=last_event, now=current,
    )
    return {
        "name": (row or {}).get("name"),
        "seat_id": (row or {}).get("seat_id"),
        "status": status,
        "phase": phase,
        "slices": slices,
        "slice_count": len(slices),
        "writes_live": len(writes) - undone_writes,
        "writes_undone": undone_writes,
        "last_write_at": _iso(last_write),
        "last_event": (
            {"kind": last_event.get("kind"), "at": last_event.get("at")}
            if last_event else None
        ),
        "event_count": len(event_list),
        "inbox_pending": inbox_count,
        "evidence": {
            "journal_records": len(records),
            "has_journal": len(records) > 0,
            "has_events": len(event_list) > 0,
        },
    }

def _seq(record: dict[str, Any]) -> int | None:
    try:
        return int(record.get("seq"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None

def progress_summary(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Fleet rollup: phase counts only — no invented completion rate."""
    counts: Counter[str] = Counter(str(r.get("phase") or "unknown") for r in rows)
    return {"phases": dict(sorted(counts.items())), "seats": sum(counts.values())}

__all__ = [
    "derive_phase",
    "latest_event",
    "progress_summary",
    "seat_progress",
    "work_slices",
]
