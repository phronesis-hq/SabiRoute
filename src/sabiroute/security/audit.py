"""P-6 (phase 54) slice 3 — append-only audit of admin writes.

Spec §3: every admin write records actor, action, target, before/after
digest and timestamp. The trail is append-only: a correction is a new row
that supersedes an earlier one, never an edit of it.

What is recorded, and what is deliberately not:

* **Actor** is the role the credential carried (``viewer``/``operator``/
  ``admin``) plus a short digest of the credential itself — never the
  secret, and never a raw key.
* **Target** is the request path.
* **Before/after digests** are sha256 of the request body and of the
  response body. The bodies themselves are never stored: an admin write can
  carry a key or a secret, and an audit trail that keeps it is a leak.
* **Outcome** is the HTTP status, so a refused write is audited too.

The store is bounded and in-memory by default; ``AuditTrail`` is the
interface a durable store would implement. Nothing here is on the client
``/v1`` path: the middleware only observes ``/admin`` and the gateway
lifecycle routes.
"""

from __future__ import annotations

import hashlib
import threading
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

#: Paths whose writes are audited. Reads are not writes and are not audited.
AUDITED_PREFIXES = ("/admin", "/gateway/restart", "/gateway/shutdown")

#: Methods that are not writes.
_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

#: The largest body digest input kept; a larger body is digested by prefix
#: and marked truncated rather than buffered without bound.
MAX_DIGEST_BYTES = 1_000_000


def is_audited(method: str, path: str) -> bool:
    """True when this request is an admin write that must be audited."""
    if method.upper() in _READ_METHODS:
        return False
    return any(path.startswith(prefix) for prefix in AUDITED_PREFIXES)


def digest_bytes(payload: bytes) -> tuple[str, bool]:
    """(sha256 hex, truncated) for a body. Empty body digests to the empty hash."""
    truncated = len(payload) > MAX_DIGEST_BYTES
    material = payload[:MAX_DIGEST_BYTES] if truncated else payload
    return hashlib.sha256(material).hexdigest(), truncated


def credential_digest(supplied: str | None) -> str | None:
    """A short, non-reversible label for the presented credential."""
    if not supplied:
        return None
    return hashlib.sha256(supplied.encode("utf-8")).hexdigest()[:12]


class AuditConfig(BaseModel):
    """Phase 54: admin-audit opt-in carried on the gateway config.

    Off by default so an unconfigured deployment's request path is
    byte-identical to before. The ``SABIROUTE_ADMIN_AUDIT`` env var
    remains an independent opt-in checked alongside this flag.
    """

    enabled: bool = False
    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True)
class AuditEntry:
    """One admin write. Immutable: a correction is a new entry."""

    entry_id: str
    recorded_at: str
    actor_role: str
    actor_digest: str | None
    action: str
    target: str
    status: int
    before_digest: str
    after_digest: str
    before_truncated: bool = False
    after_truncated: bool = False
    supersedes: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "recorded_at": self.recorded_at,
            "actor_role": self.actor_role,
            "actor_digest": self.actor_digest,
            "action": self.action,
            "target": self.target,
            "status": self.status,
            "before_digest": self.before_digest,
            "after_digest": self.after_digest,
            "before_truncated": self.before_truncated,
            "after_truncated": self.after_truncated,
            "supersedes": self.supersedes,
        }


@dataclass
class AuditTrail:
    """A bounded, append-only, thread-safe trail. Corrections supersede."""

    max_entries: int = 10_000
    _entries: deque[AuditEntry] = field(default_factory=deque, repr=False)
    _superseded: set[str] = field(default_factory=set, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _counter: int = field(default=0, repr=False)

    def __post_init__(self) -> None:
        if self.max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        self._entries = deque(maxlen=self.max_entries)

    def append(
        self,
        *,
        actor_role: str,
        actor_digest: str | None,
        action: str,
        target: str,
        status: int,
        before_digest: str,
        after_digest: str,
        before_truncated: bool = False,
        after_truncated: bool = False,
        supersedes: str | None = None,
        now: datetime | None = None,
    ) -> AuditEntry:
        """Append one entry. There is no update and no delete."""
        moment = now or datetime.now(UTC)
        with self._lock:
            self._counter += 1
            entry = AuditEntry(
                entry_id=f"audit-{self._counter:08d}",
                recorded_at=moment.isoformat(),
                actor_role=actor_role,
                actor_digest=actor_digest,
                action=action,
                target=target,
                status=status,
                before_digest=before_digest,
                after_digest=after_digest,
                before_truncated=before_truncated,
                after_truncated=after_truncated,
                supersedes=supersedes,
            )
            if supersedes is not None:
                self._superseded.add(supersedes)
            self._entries.append(entry)
            return entry

    def entries(self) -> list[AuditEntry]:
        """Every entry, oldest first, including superseded ones."""
        with self._lock:
            return list(self._entries)

    def current(self) -> list[AuditEntry]:
        """Entries not superseded by a later correction."""
        with self._lock:
            return [entry for entry in self._entries if entry.entry_id not in self._superseded]

    def is_superseded(self, entry_id: str) -> bool:
        with self._lock:
            return entry_id in self._superseded

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "entries": len(self._entries),
                "superseded": len(self._superseded),
                "max_entries": self.max_entries,
            }


def record_admin_write(
    trail: AuditTrail,
    *,
    method: str,
    path: str,
    status: int,
    actor_role: str,
    actor_digest: str | None,
    request_body: bytes,
    response_body: bytes,
    now: datetime | None = None,
) -> AuditEntry:
    """Record one admin write from what the middleware observed."""
    before, before_truncated = digest_bytes(request_body)
    after, after_truncated = digest_bytes(response_body)
    return trail.append(
        actor_role=actor_role,
        actor_digest=actor_digest,
        action=method.upper(),
        target=path,
        status=status,
        before_digest=before,
        after_digest=after,
        before_truncated=before_truncated,
        after_truncated=after_truncated,
        now=now,
    )


def summarise(entries: Iterable[AuditEntry]) -> dict[str, Any]:
    """Counts by action and status. Never a body, never a credential."""
    by_action: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for entry in entries:
        by_action[entry.action] = by_action.get(entry.action, 0) + 1
        key = str(entry.status)
        by_status[key] = by_status.get(key, 0) + 1
    return {
        "by_action": dict(sorted(by_action.items())),
        "by_status": dict(sorted(by_status.items())),
    }


__all__ = [
    "AUDITED_PREFIXES",
    "AuditEntry",
    "AuditTrail",
    "credential_digest",
    "digest_bytes",
    "is_audited",
    "record_admin_write",
    "summarise",
]
