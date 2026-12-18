"""Recovery audit events (spec §9 SCIE-05: "Encryption and audit events").

Every store operation records a bounded, append-only event. Events carry
tenant id, opaque reference digest, object digest and byte counts only —
**never content**. ``reference_digest`` is a short digest of the reference so
the log does not itself become a directory of usable references.
"""

from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass
from typing import Any

# Event names (stable; used by telemetry and tests).
STORED = "recovery_stored"
RETRIEVED = "recovery_retrieved"
ACCESS_DENIED = "recovery_access_denied"
EXPIRED = "recovery_expired"
PURGED = "recovery_purged"
DELETED = "recovery_deleted"
CORRUPT = "recovery_corrupt"
STORAGE_FAILED = "recovery_storage_failed"

ALL_EVENTS: frozenset[str] = frozenset(
    {
        STORED,
        RETRIEVED,
        ACCESS_DENIED,
        EXPIRED,
        PURGED,
        DELETED,
        CORRUPT,
        STORAGE_FAILED,
    }
)


def reference_digest(reference: str) -> str:
    """A short, non-reversible label for a reference."""

    return hashlib.sha256(reference.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class RecoveryAuditEvent:
    event: str
    tenant_id: str
    outcome: str
    recorded_at: float
    reference_digest: str | None = None
    object_sha256: str | None = None
    content_bytes: int | None = None
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "event": self.event,
            "tenant_id": self.tenant_id,
            "outcome": self.outcome,
            "recorded_at": self.recorded_at,
            "reference_digest": self.reference_digest,
            "object_sha256": self.object_sha256,
            "content_bytes": self.content_bytes,
            "reason": self.reason,
        }


class RecoveryAuditLog:
    """Bounded in-memory audit log. Thread-safe. Append-only (ring trim)."""

    def __init__(
        self,
        max_events: int = 4096,
        *,
        clock: Any = None,
    ) -> None:
        if max_events <= 0:
            raise ValueError("max_events must be positive")
        self._max = max_events
        self._clock = clock or time.time
        self._events: list[RecoveryAuditEvent] = []
        self._lock = threading.Lock()

    def record(
        self,
        event: str,
        *,
        tenant_id: str,
        outcome: str,
        reference: str | None = None,
        object_sha256: str | None = None,
        content_bytes: int | None = None,
        reason: str | None = None,
        now: float | None = None,
    ) -> RecoveryAuditEvent:
        if event not in ALL_EVENTS:
            raise ValueError(f"unknown recovery audit event: {event}")
        entry = RecoveryAuditEvent(
            event=event,
            tenant_id=tenant_id,
            outcome=outcome,
            recorded_at=self._clock() if now is None else now,
            reference_digest=(
                reference_digest(reference) if reference is not None else None
            ),
            object_sha256=object_sha256,
            content_bytes=content_bytes,
            reason=reason,
        )
        with self._lock:
            self._events.append(entry)
            if len(self._events) > self._max:
                del self._events[: len(self._events) - self._max]
        return entry

    def events(self) -> tuple[RecoveryAuditEvent, ...]:
        with self._lock:
            return tuple(self._events)

    def summarise(self) -> dict[str, Any]:
        with self._lock:
            events = list(self._events)
        by_event: dict[str, int] = {}
        by_outcome: dict[str, int] = {}
        for entry in events:
            by_event[entry.event] = by_event.get(entry.event, 0) + 1
            by_outcome[entry.outcome] = by_outcome.get(entry.outcome, 0) + 1
        return {
            "events": len(events),
            "by_event": dict(sorted(by_event.items())),
            "by_outcome": dict(sorted(by_outcome.items())),
            "max_events": self._max,
        }

    def clear(self) -> None:
        """Test seam only; production audit is append-only."""

        with self._lock:
            self._events.clear()
