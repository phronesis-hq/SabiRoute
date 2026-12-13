"""The SQLite queue (FS-013 §3, §4, §5).

One file, one table, one process. The store is deliberately boring: every
state transition is a single UPDATE, replay is a read-then-write per entry, and
a storage failure is raised rather than swallowed so the caller can return the
original error instead of a false receipt (D-7).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ..security.redaction import redact_secrets

PENDING = "pending"
REPLAYING = "replaying"
DELIVERED = "delivered"
FAILED = "failed"
EXPIRED = "expired"
PAUSED = "paused"
CANCELLED = "cancelled"

STATES = (PENDING, REPLAYING, DELIVERED, FAILED, EXPIRED, PAUSED, CANCELLED)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS queue_entries (
    queue_id         TEXT PRIMARY KEY,
    idempotency_key  TEXT NOT NULL,
    client_scope     TEXT NOT NULL,
    body_sha256      TEXT NOT NULL,
    body             TEXT NOT NULL,
    enqueued_at      TEXT NOT NULL,
    expires_at       TEXT NOT NULL,
    attempts         INTEGER NOT NULL DEFAULT 0,
    last_error_class TEXT,
    state            TEXT NOT NULL,
    UNIQUE (client_scope, idempotency_key)
);
CREATE INDEX IF NOT EXISTS ix_queue_scope_state
    ON queue_entries (client_scope, state, enqueued_at);
CREATE INDEX IF NOT EXISTS ix_queue_state
    ON queue_entries (state, enqueued_at);
"""

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ulid_state = {"ms": 0, "random": 0}


class QueueError(RuntimeError):
    """A queue operation that must not be reported as success."""

    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True, slots=True)
class QueueEntry:
    queue_id: str
    idempotency_key: str
    client_scope: str
    body_sha256: str
    body: str
    enqueued_at: str
    expires_at: str
    attempts: int
    last_error_class: str | None
    state: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "queue_id": self.queue_id,
            "idempotency_key": self.idempotency_key,
            "client_scope": self.client_scope,
            "body_sha256": self.body_sha256,
            "enqueued_at": self.enqueued_at,
            "expires_at": self.expires_at,
            "attempts": self.attempts,
            "last_error_class": self.last_error_class,
            "state": self.state,
        }


def _encode(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(_ALPHABET[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def new_queue_id(now: datetime | None = None) -> str:
    """A monotonic ULID: 48-bit millisecond time, then 80 bits of counter.

    Monotonic within a millisecond so FIFO ordering by ``queue_id`` is exact
    even when two entries are enqueued in the same tick.
    """
    moment = now or datetime.now(UTC)
    ms = int(moment.timestamp() * 1000)
    if ms <= _ulid_state["ms"]:
        _ulid_state["random"] += 1
        ms = _ulid_state["ms"]
    else:
        _ulid_state["ms"] = ms
        _ulid_state["random"] = int.from_bytes(os.urandom(10), "big")
    return _encode(ms, 10) + _encode(_ulid_state["random"], 16)


def client_scope(identity: str) -> str:
    """A stable, non-reversible scope for one authenticated client.

    The raw key never reaches the queue: a queue that stores keys is a second
    credential store with weaker controls than the first.
    """
    return hashlib.sha256(f"sabiroute-queue:{identity}".encode()).hexdigest()


def redact_body(body: Any) -> str:
    """Serialise a request body with the phase 17 redaction path applied (D-5)."""
    return redact_secrets(json.dumps(body, sort_keys=True, default=str))


def default_path() -> Path:
    return Path(".sabiroute") / "queue.db"


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


def _row(row: sqlite3.Row) -> QueueEntry:
    return QueueEntry(
        queue_id=row["queue_id"],
        idempotency_key=row["idempotency_key"],
        client_scope=row["client_scope"],
        body_sha256=row["body_sha256"],
        body=row["body"],
        enqueued_at=row["enqueued_at"],
        expires_at=row["expires_at"],
        attempts=row["attempts"],
        last_error_class=row["last_error_class"],
        state=row["state"],
    )


class QueueStore:
    """A single-file SQLite queue. Not thread-safe by design: one process."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else default_path()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path)
        except (sqlite3.Error, OSError) as exc:
            raise QueueError("storage_unavailable", str(exc)) from exc
        connection.row_factory = sqlite3.Row
        try:
            connection.executescript(_SCHEMA)
            yield connection
            connection.commit()
        except sqlite3.DatabaseError as exc:
            connection.rollback()
            raise QueueError("corrupt", str(exc)) from exc
        finally:
            connection.close()

    # -- writes ---------------------------------------------------------

    def enqueue(
        self,
        *,
        idempotency_key: str,
        scope: str,
        body: Any,
        ttl_hours: float,
        now: datetime | None = None,
    ) -> QueueEntry:
        """Store one entry, or raise ``duplicate_idempotency_key``."""
        moment = now or datetime.now(UTC)
        stored = redact_body(body)
        entry = QueueEntry(
            queue_id=new_queue_id(moment),
            idempotency_key=idempotency_key,
            client_scope=scope,
            body_sha256=hashlib.sha256(stored.encode()).hexdigest(),
            body=stored,
            enqueued_at=_iso(moment),
            expires_at=_iso(moment + timedelta(hours=ttl_hours)),
            attempts=0,
            last_error_class=None,
            state=PENDING,
        )
        with self._connect() as connection:
            try:
                connection.execute(
                    "INSERT INTO queue_entries (queue_id, idempotency_key,"
                    " client_scope, body_sha256, body, enqueued_at, expires_at,"
                    " attempts, last_error_class, state)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, 0, NULL, ?)",
                    (
                        entry.queue_id,
                        entry.idempotency_key,
                        entry.client_scope,
                        entry.body_sha256,
                        entry.body,
                        entry.enqueued_at,
                        entry.expires_at,
                        entry.state,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise QueueError(
                    "duplicate_idempotency_key", idempotency_key
                ) from exc
        return entry

    def purge(self, *, now: datetime | None = None) -> dict[str, int]:
        """Mark past-TTL entries ``expired`` and delete every expired row."""
        moment = now or datetime.now(UTC)
        with self._connect() as connection:
            marked = connection.execute(
                "UPDATE queue_entries SET state = ?"
                " WHERE state IN (?, ?) AND expires_at <= ?",
                (EXPIRED, PENDING, REPLAYING, _iso(moment)),
            ).rowcount
            deleted = connection.execute(
                "DELETE FROM queue_entries WHERE state = ?", (EXPIRED,)
            ).rowcount
        return {"marked_expired": marked, "deleted": deleted}

    # -- reads ----------------------------------------------------------

    def count(self, *, state: str | None = None) -> int:
        with self._connect() as connection:
            if state is None:
                row = connection.execute(
                    "SELECT COUNT(*) AS n FROM queue_entries"
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT COUNT(*) AS n FROM queue_entries WHERE state = ?",
                    (state,),
                ).fetchone()
        return int(row["n"])

    def entries(
        self,
        *,
        scope: str | None = None,
        state: str | None = None,
        limit: int | None = None,
    ) -> list[QueueEntry]:
        query = "SELECT * FROM queue_entries"
        clauses: list[str] = []
        params: list[Any] = []
        if scope is not None:
            clauses.append("client_scope = ?")
            params.append(scope)
        if state is not None:
            clauses.append("state = ?")
            params.append(state)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY enqueued_at, queue_id"
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [_row(row) for row in rows]

    def status(self, *, now: datetime | None = None) -> dict[str, Any]:
        """Counts by state, plus the duplicate-replay risk the spec must state."""
        moment = now or datetime.now(UTC)
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    "SELECT state, COUNT(*) AS n FROM queue_entries GROUP BY state"
                ).fetchall()
                oldest = connection.execute(
                    "SELECT MIN(enqueued_at) AS oldest FROM queue_entries"
                    " WHERE state = ?",
                    (PENDING,),
                ).fetchone()
        except QueueError as exc:
            if exc.kind == "corrupt":
                return {"state": "corrupt", "detail": exc.detail, "counts": {}}
            raise
        counts = {state: 0 for state in STATES}
        for row in rows:
            counts[str(row["state"])] = int(row["n"])
        return {
            "state": "ok",
            "path": str(self.path),
            "counts": counts,
            "total": sum(counts.values()),
            "oldest_pending": oldest["oldest"] if oldest else None,
            "now": _iso(moment),
            # Stated, not hidden: where the provider has no idempotency
            # support, a replay can duplicate work (§4).
            "duplicate_risk": (
                "replay is at-least-once; entries are deduplicated by"
                " idempotency_key only where the downstream provider honours it"
            ),
        }

    # -- replay ---------------------------------------------------------

    def get(self, queue_id: str) -> QueueEntry | None:
        """One entry by id, or ``None``. The poll primitive for the job facade."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM queue_entries WHERE queue_id = ?", (queue_id,)
            ).fetchone()
        return _row(row) if row is not None else None

    def _transition(
        self, queue_id: str, *, to_state: str, from_states: tuple[str, ...]
    ) -> QueueEntry:
        """Single guarded UPDATE; refuses with a named kind, never a no-op."""
        current = self.get(queue_id)
        if current is None:
            raise QueueError("unknown_job")
        if current.state not in from_states:
            raise QueueError("invalid_state", current.state)
        with self._connect() as connection:
            connection.execute(
                "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
                (to_state, queue_id),
            )
        assert (updated := self.get(queue_id)) is not None
        return updated

    def pause(self, queue_id: str) -> QueueEntry:
        """Hold a pending job out of drain. Paused jobs never replay."""
        return self._transition(queue_id, to_state=PAUSED, from_states=(PENDING,))

    def resume(self, queue_id: str) -> QueueEntry:
        """Return a paused job to pending, eligible for drain again."""
        return self._transition(queue_id, to_state=PENDING, from_states=(PAUSED,))

    def cancel(self, queue_id: str) -> QueueEntry:
        """Terminal: a pending or paused job will never replay."""
        return self._transition(queue_id, to_state=CANCELLED, from_states=(PENDING, PAUSED))


    def record_outcome(
        self, queue_id: str, *, state: str, attempts: int, error_class: str | None
    ) -> None:
        """Record one replay outcome (Phase 55 scheduled-drain path).

        Mirrors the UPDATE drain performs after its executor returns, so
        the scheduled path and the serial path leave identical rows.
        """
        with self._connect() as connection:
            connection.execute(
                "UPDATE queue_entries SET state = ?, attempts = ?,"
                " last_error_class = ? WHERE queue_id = ?",
                (state, attempts, error_class, queue_id),
            )

    def drain_one(
        self,
        queue_id: str,
        executor: Callable[[QueueEntry], bool],
        *,
        now: datetime | None = None,
        max_attempts: int = 3,
    ) -> str:
        """Claim, replay, and record one entry (Phase 55 scheduled path).

        Mirrors ``drain`` for a single entry: recover stranded REPLAYING
        rows, expire an expired target instead of replaying it, write
        REPLAYING before executing, then record delivered/retained/failed.
        Returns the resulting state, or the entry's current state when it
        is not pending (never double-delivers a claimed entry).
        """
        moment = now or datetime.now(UTC)
        stranded = self.entries(state=REPLAYING)
        if stranded:
            with self._connect() as connection:
                connection.executemany(
                    "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
                    [(PENDING, entry.queue_id) for entry in stranded],
                )
        entry = self.get(queue_id)
        if entry is None:
            return FAILED
        if entry.state != PENDING:
            return entry.state
        if entry.expires_at <= _iso(moment):
            with self._connect() as connection:
                connection.execute(
                    "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
                    (EXPIRED, entry.queue_id),
                )
            return EXPIRED
        with self._connect() as connection:
            cur = connection.execute(
                "UPDATE queue_entries SET state = ? WHERE queue_id = ? AND state = ?",
                (REPLAYING, entry.queue_id, PENDING),
            )
            if cur.rowcount == 0:
                current = self.get(queue_id)
                return current.state if current else FAILED
        claimed = self.get(queue_id)
        assert claimed is not None
        try:
            ok = executor(claimed)
        except Exception as exc:  # noqa: BLE001 - a replay must not crash a drain
            ok = False
            error_class: str | None = type(exc).__name__
        else:
            error_class = None if ok else "replay_failed"
        attempts = claimed.attempts + 1
        if ok:
            new_state = DELIVERED
        elif attempts >= max_attempts:
            new_state = FAILED
        else:
            new_state = PENDING
        self.record_outcome(
            entry.queue_id, state=new_state, attempts=attempts, error_class=error_class
        )
        return new_state

    def drain(
        self,
        executor: Callable[[QueueEntry], bool],
        *,
        now: datetime | None = None,
        limit: int | None = None,
        dry_run: bool = False,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        """Replay pending entries FIFO per client scope.

        ``executor`` returns ``True`` when the entry was delivered (including
        the case where the provider had already seen the idempotency key) and
        ``False`` when the replay failed. It is never called on a dry run.
        """
        moment = now or datetime.now(UTC)
        # F44-4: an entry left in ``replaying`` is a crash leftover — the
        # process died between the state write and the outcome write. Replay
        # is at-least-once, so returning it to ``pending`` is safe: the worst
        # case is a duplicate replay, which is the risk ``queue status``
        # already states. Without this, such an entry is never retried and
        # only ``purge`` eventually expires it.
        stranded = self.entries(state=REPLAYING)
        if stranded and not dry_run:
            with self._connect() as connection:
                connection.executemany(
                    "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
                    [(PENDING, entry.queue_id) for entry in stranded],
                )
        pending = self.entries(state=PENDING)
        expired = [entry for entry in pending if entry.expires_at <= _iso(moment)]
        live = [entry for entry in pending if entry.expires_at > _iso(moment)]

        # FIFO per client scope: entries of one client keep their order, and
        # clients do not block each other.
        by_scope: dict[str, list[QueueEntry]] = {}
        for entry in live:
            by_scope.setdefault(entry.client_scope, []).append(entry)
        ordered = [
            entry
            for scope in sorted(by_scope)
            for entry in by_scope[scope]
        ]
        selected = ordered if limit is None else ordered[:limit]

        if dry_run:
            return {
                "dry_run": True,
                "would_replay": [entry.as_dict() for entry in selected],
                "would_expire": [entry.as_dict() for entry in expired],
                "would_recover": [entry.as_dict() for entry in stranded],
                "replayed": 0,
            }

        if expired:
            with self._connect() as connection:
                connection.executemany(
                    "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
                    [(EXPIRED, entry.queue_id) for entry in expired],
                )

        delivered: list[str] = []
        failed: list[str] = []
        retained: list[str] = []
        for entry in selected:
            with self._connect() as connection:
                connection.execute(
                    "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
                    (REPLAYING, entry.queue_id),
                )
            error_class: str | None
            try:
                ok = executor(entry)
            except Exception as exc:  # noqa: BLE001 - a replay must not crash a drain
                ok = False
                error_class = type(exc).__name__
            else:
                error_class = None if ok else "replay_failed"

            attempts = entry.attempts + 1
            if ok:
                state = DELIVERED
                delivered.append(entry.queue_id)
            elif attempts >= max_attempts:
                # Retained, never dropped (D-8).
                state = FAILED
                failed.append(entry.queue_id)
            else:
                state = PENDING
                retained.append(entry.queue_id)
            with self._connect() as connection:
                connection.execute(
                    "UPDATE queue_entries SET state = ?, attempts = ?,"
                    " last_error_class = ? WHERE queue_id = ?",
                    (state, attempts, error_class, entry.queue_id),
                )

        return {
            "dry_run": False,
            "replayed": len(selected),
            "delivered": delivered,
            "failed": failed,
            "retained": retained,
            "expired": [entry.queue_id for entry in expired],
            "recovered": [entry.queue_id for entry in stranded],
        }


def utcnow() -> datetime:
    """Indirection so tests can freeze time without patching ``datetime``."""
    return datetime.now(UTC)


def monotonic_ms() -> int:
    return int(time.monotonic() * 1000)
