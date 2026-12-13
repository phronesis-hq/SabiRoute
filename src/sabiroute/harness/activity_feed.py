"""SC-T1-05 (feed half): the live activity feed, honestly partial.

The dashboard answers "what is true of each seat right now" from
row snapshots; the For You digest answers "what needs me". This
feeds the third question — "what have seats been *doing*" — from
the per-seat journals (``Journal`` JSONL written by the render
path and telemetry) without a streaming daemon: the feed is a
bounded, read-only roll-up over the journal tails the host
already persists.

Design rules:

- **Unknown is a state, not an empty list.** A seat whose journal
  is missing or unreadable reports ``journal_unknown`` with
  ``entries: []`` and ``complete: false`` — never a clean empty
  feed that reads as "nothing happened".
- **Categories are closed vocabulary.** ``write`` (journal file
  mutations), ``undo``, ``telemetry`` (seat lifecycle events),
  and ``other`` (anything else, kept visible rather than
  dropped). ``waiting``/``escalating`` states themselves remain
  the digest's job; the feed shows the events behind them.
- **Bounded and newest-first.** At most ``limit`` entries per
  seat (default 20, hard cap 100), newest seq first. ``complete``
  is true only when the returned tail covers the whole journal.
- **No invention.** Entries carry the journal's own fields
  (kind, seq, path, ts when the record carries one); seq-less
  records sort after sequenced ones in file order and are flagged
  ``sequenced: false`` rather than given invented positions.

Pure over plain dicts: the API route loads journals, this module
decides. No writes, no new tables, no daemon required.
"""

from __future__ import annotations

from typing import Any

CATEGORIES = ("write", "undo", "telemetry", "other")
DEFAULT_LIMIT = 20
MAX_LIMIT = 100

class FeedRefused(Exception):
    """Typed refusal for feed-shaping decisions."""

    def __init__(self, code: str, reason: str, **extra: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.extra = extra

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, **self.extra}

def _category(record: dict[str, Any]) -> str:
    kind = str(record.get("kind") or record.get("event") or record.get("type") or "")
    if kind == "undo" or record.get("undo_of") is not None:
        return "undo"
    if kind in ("write", "create", "modify", "append"):
        return "write"
    if kind.startswith("seat.") or kind.startswith("telemetry"):
        return "telemetry"
    return "other"

def _entry(record: dict[str, Any]) -> dict[str, Any]:
    seq = record.get("seq")
    kind = str(record.get("kind") or record.get("event") or record.get("type") or "")
    entry: dict[str, Any] = {
        "category": _category(record),
        "kind": kind,
        "sequenced": isinstance(seq, int),
        "seq": seq if isinstance(seq, int) else None,
    }
    for field_name in ("path", "ts", "at", "detail", "op"):
        if record.get(field_name) is not None:
            entry[field_name] = record[field_name]
    return entry

def shape_seat_feed(
    seat: str,
    records: list[dict[str, Any]] | None,
    *,
    limit: int = DEFAULT_LIMIT,
    categories: tuple[str, ...] | None = None,
    journal_state: str = "ok",
    error: str = "",
) -> dict[str, Any]:
    """Shape one seat's feed panel (pure).

    ``records=None`` means the journal could not be read: the
    panel reports ``journal_unknown`` explicitly. ``journal_state``
    is ``ok`` | ``unknown`` | ``missing`` from the loader.
    """
    if limit < 1 or limit > MAX_LIMIT:
        raise FeedRefused(
            "bad_limit",
            f"limit must be within 1..{MAX_LIMIT}; got {limit}")
    wanted = set(categories or CATEGORIES)
    unknown_kinds = wanted - set(CATEGORIES)
    if unknown_kinds:
        raise FeedRefused(
            "unknown_category",
            f"categories outside {CATEGORIES}: {sorted(unknown_kinds)}")
    if records is None:
        return {
            "seat": seat,
            "state": "unknown",
            "journal_state": journal_state or "unknown",
            "error": error or "journal unreadable",
            "entries": [],
            "total": None,
            "complete": False,
        }
    if not records:
        # A readable-but-empty journal is "missing" evidence, not a
        # clean ok: the seat has produced no journal activity yet.
        return {
            "seat": seat,
            "state": "ok",
            "journal_state": "missing",
            "error": "",
            "entries": [],
            "total": 0,
            "complete": True,
        }
    sequenced = [r for r in records if isinstance(r.get("seq"), int)]
    unsequenced = [r for r in records if not isinstance(r.get("seq"), int)]
    sequenced.sort(key=lambda r: int(r["seq"]), reverse=True)
    ordered = sequenced + unsequenced
    entries = [_entry(r) for r in ordered if _category(r) in wanted]
    total = len(entries)
    return {
        "seat": seat,
        "state": "ok",
        "journal_state": "ok",
        "error": "",
        "entries": entries[:limit],
        "total": total,
        "complete": total <= limit,
    }

def shape_feed(
    per_seat: dict[str, list[dict[str, Any]] | None],
    *,
    limit: int = DEFAULT_LIMIT,
    categories: tuple[str, ...] | None = None,
    journal_states: dict[str, str] | None = None,
    errors: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Roll up every seat's feed panel into one response body."""
    states = journal_states or {}
    errs = errors or {}
    seats = [
        shape_seat_feed(
            seat, records, limit=limit, categories=categories,
            journal_state=states.get(seat, "unknown" if records is None else "ok"),
            error=errs.get(seat, ""))
        for seat, records in sorted((per_seat or {}).items())
    ]
    known = [s for s in seats if s["state"] == "ok"]
    return {
        "state": "ok" if known or not seats else "unknown",
        "seats": seats,
        "seats_known": len(known),
        "seats_total": len(seats),
        "limit": limit,
        "categories": sorted(set(categories or CATEGORIES)),
    }

__all__ = [
    "CATEGORIES",
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "FeedRefused",
    "shape_feed",
    "shape_seat_feed",
]
