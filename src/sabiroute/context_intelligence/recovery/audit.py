"""Recovery audit events (spec §9 SCIE-05: "Encryption and audit events").

Every store operation records a bounded, append-only event. Events carry
tenant id, opaque reference digest, object digest and byte counts only —
**never content**. ``reference_digest`` is a short digest of the reference so
the log does not itself become a directory of usable references.

Sinks: :class:`RecoveryAuditLog` is the bounded in-memory log used by the
dev/test ``LocalRecoveryStore``. Persistent backends use durable sinks so
audit history survives restarts and is visible to every worker sharing the
backend: :class:`FileRecoveryAuditSink` (JSON lines beside the objects),
:class:`PostgresRecoveryAuditSink` (audit table in the same database) and
:class:`RedisRecoveryAuditSink` (trimmed list in Redis).
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from sqlalchemy import (
    Column,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    delete,
    insert,
    select,
)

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

DEFAULT_MAX_EVENTS = 4096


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


def _build_event(
    event: str,
    *,
    tenant_id: str,
    outcome: str,
    reference: str | None,
    object_sha256: str | None,
    content_bytes: int | None,
    reason: str | None,
    now: float | None,
    clock: Callable[[], float],
) -> RecoveryAuditEvent:
    if event not in ALL_EVENTS:
        raise ValueError(f"unknown recovery audit event: {event}")
    return RecoveryAuditEvent(
        event=event,
        tenant_id=tenant_id,
        outcome=outcome,
        recorded_at=clock() if now is None else now,
        reference_digest=(
            reference_digest(reference) if reference is not None else None
        ),
        object_sha256=object_sha256,
        content_bytes=content_bytes,
        reason=reason,
    )


def _event_from_dict(data: Any) -> RecoveryAuditEvent:
    if not isinstance(data, dict):
        raise TypeError("audit event is not an object")
    content_bytes = data.get("content_bytes")
    return RecoveryAuditEvent(
        event=str(data["event"]),
        tenant_id=str(data["tenant_id"]),
        outcome=str(data["outcome"]),
        recorded_at=float(data["recorded_at"]),
        reference_digest=data.get("reference_digest"),
        object_sha256=data.get("object_sha256"),
        content_bytes=int(content_bytes) if content_bytes is not None else None,
        reason=data.get("reason"),
    )


def _summarise(
    events: Sequence[RecoveryAuditEvent], max_events: int
) -> dict[str, Any]:
    by_event: dict[str, int] = {}
    by_outcome: dict[str, int] = {}
    for entry in events:
        by_event[entry.event] = by_event.get(entry.event, 0) + 1
        by_outcome[entry.outcome] = by_outcome.get(entry.outcome, 0) + 1
    return {
        "events": len(events),
        "by_event": dict(sorted(by_event.items())),
        "by_outcome": dict(sorted(by_outcome.items())),
        "max_events": max_events,
    }


@runtime_checkable
class RecoveryAuditSink(Protocol):
    """Bounded, append-only audit destination for a recovery store."""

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
    ) -> RecoveryAuditEvent: ...

    def events(self) -> tuple[RecoveryAuditEvent, ...]: ...

    def summarise(self) -> dict[str, Any]: ...

    def clear(self) -> None: ...


class RecoveryAuditLog:
    """Bounded in-memory audit log. Thread-safe. Append-only (ring trim)."""

    def __init__(
        self,
        max_events: int = DEFAULT_MAX_EVENTS,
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
        entry = _build_event(
            event,
            tenant_id=tenant_id,
            outcome=outcome,
            reference=reference,
            object_sha256=object_sha256,
            content_bytes=content_bytes,
            reason=reason,
            now=now,
            clock=self._clock,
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
            return _summarise(list(self._events), self._max)

    def clear(self) -> None:
        """Test seam only; production audit is append-only."""

        with self._lock:
            self._events.clear()


# --- durable sinks -----------------------------------------------------------

AUDIT_FILE_NAME = "audit.jsonl"
_JSON_SEPARATORS = (",", ":")


class FileRecoveryAuditSink:
    """Durable audit log shared by every worker on one recovery directory.

    One JSON object per line in ``<directory>/audit.jsonl`` (mode 0o600,
    ``O_APPEND`` + ``fsync`` per event) so audit history survives restarts and
    is visible to every ``FileRecoveryStore`` instance over the same
    directory. Reads are bounded to the newest ``max_events`` events; the
    file is trimmed to that bound when it grows past it. Events hold digests
    only — never content.
    """

    def __init__(
        self,
        directory: str | os.PathLike[str],
        max_events: int = DEFAULT_MAX_EVENTS,
        *,
        clock: Any = None,
    ) -> None:
        if max_events <= 0:
            raise ValueError("max_events must be positive")
        self._directory = Path(directory)
        self._max = max_events
        self._clock = clock or time.time
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self._directory / AUDIT_FILE_NAME

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        """Cross-process advisory lock shared by every sink on this dir.

        Held across append + trim (and reads/clear) so concurrent workers
        cannot interleave an append with another worker's whole-file
        replacement, which would silently drop the appended event.
        """

        self._directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock_path = self._directory / ".audit.lock"
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            os.chmod(lock_path, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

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
        entry = _build_event(
            event,
            tenant_id=tenant_id,
            outcome=outcome,
            reference=reference,
            object_sha256=object_sha256,
            content_bytes=content_bytes,
            reason=reason,
            now=now,
            clock=self._clock,
        )
        line = json.dumps(entry.as_dict(), separators=_JSON_SEPARATORS, sort_keys=True)
        with self._lock, self._file_lock():
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, (line + "\n").encode("utf-8"))
                os.fsync(fd)
            finally:
                os.close(fd)
            os.chmod(self.path, 0o600)
            self._trim_locked()
        return entry

    def _trim_locked(self) -> None:
        try:
            if self.path.stat().st_size <= self._max * 512:
                return
            lines = self.path.read_bytes().splitlines()
            kept = lines[-self._max :]
            payload = b"\n".join(kept) + b"\n"
            fd, temp_name = tempfile.mkstemp(
                prefix=".audit-", suffix=".jsonl", dir=str(self._directory)
            )
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp_name, self.path)
                os.chmod(self.path, 0o600)
            except BaseException:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise
        except OSError:
            return

    def _load(self) -> list[RecoveryAuditEvent]:
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return []
        events: list[RecoveryAuditEvent] = []
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                events.append(_event_from_dict(json.loads(line.decode("utf-8"))))
            except (ValueError, TypeError, KeyError):
                continue
        return events[-self._max :]

    def events(self) -> tuple[RecoveryAuditEvent, ...]:
        with self._lock, self._file_lock():
            return tuple(self._load())

    def summarise(self) -> dict[str, Any]:
        with self._lock, self._file_lock():
            return _summarise(self._load(), self._max)

    def clear(self) -> None:
        with self._lock, self._file_lock():
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass


RECOVERY_AUDIT_TABLE_NAME = "sabiroute_recovery_audit"
_AUDIT_METADATA = MetaData()

RECOVERY_AUDIT_TABLE = Table(
    RECOVERY_AUDIT_TABLE_NAME,
    _AUDIT_METADATA,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("event", String(64), nullable=False),
    Column("tenant_id", String(256), nullable=False),
    Column("outcome", String(32), nullable=False),
    Column("recorded_at", Float, nullable=False),
    Column("reference_digest", String(32), nullable=True),
    Column("object_sha256", String(64), nullable=True),
    Column("content_bytes", Integer, nullable=True),
    Column("reason", String(256), nullable=True),
)


class PostgresRecoveryAuditSink:
    """Durable audit table in the configured SQL database.

    Shared by every worker using the database; history survives restarts.
    Reads are bounded to the newest ``max_events`` rows (ordered by the
    auto-incrementing ``seq``).
    """

    def __init__(
        self,
        engine: Any,
        max_events: int = DEFAULT_MAX_EVENTS,
        *,
        clock: Any = None,
        create_table: bool = True,
    ) -> None:
        if max_events <= 0:
            raise ValueError("max_events must be positive")
        self._engine = engine
        self._max = max_events
        self._clock = clock or time.time
        self._lock = threading.Lock()
        if create_table:
            _AUDIT_METADATA.create_all(
                engine, tables=[RECOVERY_AUDIT_TABLE], checkfirst=True
            )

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
        entry = _build_event(
            event,
            tenant_id=tenant_id,
            outcome=outcome,
            reference=reference,
            object_sha256=object_sha256,
            content_bytes=content_bytes,
            reason=reason,
            now=now,
            clock=self._clock,
        )
        with self._lock, self._engine.begin() as connection:
            connection.execute(
                insert(RECOVERY_AUDIT_TABLE).values(
                    event=entry.event,
                    tenant_id=entry.tenant_id,
                    outcome=entry.outcome,
                    recorded_at=entry.recorded_at,
                    reference_digest=entry.reference_digest,
                    object_sha256=entry.object_sha256,
                    content_bytes=entry.content_bytes,
                    reason=entry.reason,
                )
            )
        return entry

    @staticmethod
    def _event_from_row(row: Any) -> RecoveryAuditEvent:
        content_bytes = row["content_bytes"]
        return RecoveryAuditEvent(
            event=str(row["event"]),
            tenant_id=str(row["tenant_id"]),
            outcome=str(row["outcome"]),
            recorded_at=float(row["recorded_at"]),
            reference_digest=row["reference_digest"],
            object_sha256=row["object_sha256"],
            content_bytes=(
                int(content_bytes) if content_bytes is not None else None
            ),
            reason=row["reason"],
        )

    def events(self) -> tuple[RecoveryAuditEvent, ...]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(RECOVERY_AUDIT_TABLE)
                    .order_by(RECOVERY_AUDIT_TABLE.c.seq.desc())
                    .limit(self._max)
                )
                .mappings()
                .all()
            )
        ordered = list(reversed(rows))
        return tuple(self._event_from_row(row) for row in ordered)

    def summarise(self) -> dict[str, Any]:
        return _summarise(self.events(), self._max)

    def clear(self) -> None:
        with self._engine.begin() as connection:
            connection.execute(delete(RECOVERY_AUDIT_TABLE))


class RedisRecoveryAuditSink:
    """Durable audit list in Redis, bounded to the newest ``max_events``."""

    def __init__(
        self,
        client: Any,
        *,
        prefix: str,
        max_events: int = DEFAULT_MAX_EVENTS,
        clock: Any = None,
    ) -> None:
        if max_events <= 0:
            raise ValueError("max_events must be positive")
        self._client = client
        self._key = f"{prefix}audit"
        self._max = max_events
        self._clock = clock or time.time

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
        entry = _build_event(
            event,
            tenant_id=tenant_id,
            outcome=outcome,
            reference=reference,
            object_sha256=object_sha256,
            content_bytes=content_bytes,
            reason=reason,
            now=now,
            clock=self._clock,
        )
        payload = json.dumps(
            entry.as_dict(), separators=_JSON_SEPARATORS, sort_keys=True
        )
        self._client.lpush(self._key, payload)
        self._client.ltrim(self._key, 0, self._max - 1)
        return entry

    def events(self) -> tuple[RecoveryAuditEvent, ...]:
        raw = self._client.lrange(self._key, 0, self._max - 1) or []
        events: list[RecoveryAuditEvent] = []
        for item in reversed(list(raw)):
            try:
                text = item.decode("utf-8") if isinstance(item, bytes) else str(item)
                events.append(_event_from_dict(json.loads(text)))
            except (ValueError, TypeError, KeyError):
                continue
        return tuple(events)

    def summarise(self) -> dict[str, Any]:
        return _summarise(self.events(), self._max)

    def clear(self) -> None:
        self._client.delete(self._key)
