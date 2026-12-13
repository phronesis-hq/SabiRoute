"""SC-T5-04: memory governance — scopes, provenance, retention.

Memories are separated into four scopes (``personal``, ``project``,
``team``, ``seat``) plus ``mission`` for recap/compaction packets.
Every memory carries *provenance* (who produced it, when, from what
evidence) and a *retention* rule (a TTL after which it expires and
must not be served). Access is permission-checked per scope:
:func:`judge_read` decides whether a reader (seat/team/role) may
read a memory, fail-closed — no grant, no read.

The recap/compaction sub-item rides the same machinery: a recap is
just a ``mission``-scoped memory whose provenance cites the seat
journal range it compacts, written under the same
provenance/retention/redaction policy — no parallel memory store.

This module is pure: it stamps, judges and expires rows. The CLI
(``seat memory write|read|list|expire``) persists rows under the
state payload key ``memories`` (no new DB tables), ledgers every
decision, and serves reads only through :func:`judge_read`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

#: Memory scopes, narrowest first.
SCOPES = ("personal", "project", "team", "seat", "mission")

#: Scopes a memory may be written into by a seat directly; ``personal``
#: is owner-only by construction (see _SCOPE_GRANTS defaults in CLI).
WRITABLE_SCOPES = ("project", "team", "seat", "mission")

class MemoryRefused(Exception):
    """Typed refusal for memory-governance decisions."""

    def __init__(self, code: str, reason: str, **extra: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.extra = extra

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, **self.extra}

def _parse_ts(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed

def _canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

@dataclass(frozen=True)
class MemoryRow:
    """One governed memory: content plus provenance and retention."""

    memory_id: str
    scope: str
    title: str
    body: str
    producer_seat: str
    producer_team: str
    created_at: str
    ttl_days: int | None = None
    evidence: tuple[dict[str, str], ...] = ()
    tags: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)
    checksum: str = ""

    def payload(self) -> dict[str, Any]:
        return {
            "memory_id": self.memory_id,
            "scope": self.scope,
            "title": self.title,
            "body": self.body,
            "producer_seat": self.producer_seat,
            "producer_team": self.producer_team,
            "created_at": self.created_at,
            "ttl_days": self.ttl_days,
            "evidence": [dict(e) for e in self.evidence],
            "tags": list(self.tags),
            **self.extra,
        }

    def computed_checksum(self) -> str:
        return hashlib.sha256(_canonical(self.payload())).hexdigest()

    def as_dict(self) -> dict[str, Any]:
        return {**self.payload(), "checksum": self.checksum}

    def expires_at(self) -> str:
        if self.ttl_days is None:
            return ""
        created = _parse_ts(self.created_at)
        if created is None:
            return ""
        return (created + timedelta(days=self.ttl_days)).isoformat()

    def is_expired(self, now: datetime | str) -> bool:
        """Expired rows must never be served as live memory."""
        if self.ttl_days is None:
            return False
        created = _parse_ts(self.created_at)
        if created is None:
            return True  # unparseable provenance cannot be trusted live
        moment = _parse_ts(now) if isinstance(now, str) else now
        if moment is None:
            return True
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return moment >= created + timedelta(days=self.ttl_days)

def plan_memory(
    *,
    memory_id: str,
    scope: str,
    title: str,
    body: str,
    producer_seat: str,
    producer_team: str,
    created_at: datetime | str,
    ttl_days: int | None = None,
    evidence: list[dict[str, Any]] | None = None,
    tags: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> MemoryRow:
    """Stamp one governed memory, or refuse with a typed code.

    Refusals: ``usage`` (missing identity/title/body/provenance),
    ``unknown_scope``, ``scope_not_writable`` (``personal`` is
    owner-only and refuses seat writes), ``bad_ttl`` (non-positive),
    ``bad_evidence`` (malformed entry).
    """
    if not memory_id or not title or not body:
        raise MemoryRefused(
            "usage", "a memory requires an id, a title and a body")
    if not producer_seat or not producer_team:
        raise MemoryRefused(
            "usage", "a memory requires --from-seat and --from-team provenance")
    if scope not in SCOPES:
        raise MemoryRefused(
            "unknown_scope",
            f"scope {scope!r} is outside the vocabulary {SCOPES}")
    if scope not in WRITABLE_SCOPES:
        raise MemoryRefused(
            "scope_not_writable",
            f"scope {scope!r} is owner-only; seats cannot write it")
    if ttl_days is not None and ttl_days <= 0:
        raise MemoryRefused(
            "bad_ttl", f"ttl_days must be positive when set, got {ttl_days}")
    cited: list[dict[str, str]] = []
    for item in evidence or []:
        if not isinstance(item, dict):
            raise MemoryRefused(
                "bad_evidence", f"evidence entry {item!r} is not an object")
        kind = str(item.get("kind") or "")
        ref = str(item.get("ref") or "")
        if kind not in ("receipt", "artifact") or not ref:
            raise MemoryRefused(
                "bad_evidence",
                f"evidence entry needs kind receipt|artifact and a ref; "
                f"got kind={kind!r} ref={ref!r}")
        cited.append({"kind": kind, "ref": ref})
    stamp = created_at if isinstance(created_at, str) else created_at.isoformat()
    row = MemoryRow(
        memory_id=memory_id, scope=scope, title=title, body=body,
        producer_seat=producer_seat, producer_team=producer_team,
        created_at=stamp, ttl_days=ttl_days,
        evidence=tuple(cited), tags=tuple(tags or ()),
        extra=dict(extra or {}))
    return MemoryRow(
        memory_id=memory_id, scope=scope, title=title, body=body,
        producer_seat=producer_seat, producer_team=producer_team,
        created_at=stamp, ttl_days=ttl_days,
        evidence=row.evidence, tags=row.tags, extra=row.extra,
        checksum=row.computed_checksum())

@dataclass(frozen=True)
class ReadVerdict:
    """Permission outcome for one (memory, reader) pair."""

    ok: bool
    code: str
    reason: str
    memory_id: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "code": self.code, "reason": self.reason,
                "memory_id": self.memory_id}

def judge_read(
    row: MemoryRow,
    *,
    reader_seat: str = "",
    reader_team: str = "",
    reader_role: str = "",
    now: datetime | str | None = None,
    team_grants: dict[str, tuple[str, ...]] | None = None,
) -> ReadVerdict:
    """Fail-closed read check: expired or ungranted memories refuse.

    Scope rules:
    - ``personal``: owner role only;
    - ``project``: any producer-team member or a team in
      ``team_grants[producer_team]``;
    - ``team``: same team as the producer;
    - ``seat``: the producing seat itself;
    - ``mission``: any named reader (recap packets serve the mission).
    Expired rows refuse ``memory_expired`` before any scope check.
    """
    mid = row.memory_id
    if now is not None and row.is_expired(now):
        return ReadVerdict(
            False, "memory_expired",
            f"memory {mid!r} expired at {row.expires_at() or 'unknown'}; "
            "expired memories are never served live", mid)
    if row.scope == "personal":
        if reader_role == "owner":
            return ReadVerdict(True, "ok", "owner read", mid)
        return ReadVerdict(
            False, "read_denied",
            f"personal memory {mid!r} is owner-only", mid)
    if row.scope == "seat":
        if reader_seat and reader_seat == row.producer_seat:
            return ReadVerdict(True, "ok", "own seat memory", mid)
        return ReadVerdict(
            False, "read_denied",
            f"seat memory {mid!r} belongs to seat "
            f"{row.producer_seat!r}", mid)
    if row.scope == "team":
        if reader_team and reader_team == row.producer_team:
            return ReadVerdict(True, "ok", "same-team read", mid)
        return ReadVerdict(
            False, "read_denied",
            f"team memory {mid!r} belongs to team "
            f"{row.producer_team!r}", mid)
    if row.scope == "project":
        grants = (team_grants or {}).get(row.producer_team, ())
        if reader_team and (reader_team == row.producer_team
                            or reader_team in grants):
            return ReadVerdict(True, "ok", "project read", mid)
        return ReadVerdict(
            False, "read_denied",
            f"project memory {mid!r} is not granted to team "
            f"{reader_team!r}", mid)
    if row.scope == "mission":
        if reader_seat or reader_team or reader_role:
            return ReadVerdict(True, "ok", "mission-scoped read", mid)
        return ReadVerdict(
            False, "read_denied",
            f"mission memory {mid!r} requires a named reader", mid)
    return ReadVerdict(False, "read_denied", f"unknown scope {row.scope!r}", mid)

def expire_stale(
    rows: list[MemoryRow], now: datetime | str
) -> tuple[list[MemoryRow], list[MemoryRow]]:
    """Partition rows into (live, expired) at ``now``."""
    live: list[MemoryRow] = []
    expired: list[MemoryRow] = []
    for row in rows:
        (expired if row.is_expired(now) else live).append(row)
    return live, expired

_ROW_FIELDS = frozenset({
    "memory_id", "scope", "title", "body", "producer_seat",
    "producer_team", "created_at", "ttl_days", "evidence", "tags",
    "checksum",
})

def row_from_dict(data: dict[str, Any]) -> MemoryRow:
    """Rebuild a row from its stored dict (checksum recomputed on read).

    Any stored keys outside the row fields round-trip into ``extra``
    so the recomputed checksum covers exactly what was sealed.
    """
    extra = {k: v for k, v in data.items() if k not in _ROW_FIELDS}
    return MemoryRow(
        memory_id=str(data.get("memory_id") or ""),
        scope=str(data.get("scope") or ""),
        title=str(data.get("title") or ""),
        body=str(data.get("body") or ""),
        producer_seat=str(data.get("producer_seat") or ""),
        producer_team=str(data.get("producer_team") or ""),
        created_at=str(data.get("created_at") or ""),
        ttl_days=data.get("ttl_days"),
        evidence=tuple(dict(e) for e in data.get("evidence") or []),
        tags=tuple(data.get("tags") or ()),
        extra=extra,
        checksum=str(data.get("checksum") or ""),
    )

__all__ = [
    "SCOPES",
    "WRITABLE_SCOPES",
    "MemoryRefused",
    "MemoryRow",
    "ReadVerdict",
    "expire_stale",
    "judge_read",
    "plan_memory",
    "row_from_dict",
]
