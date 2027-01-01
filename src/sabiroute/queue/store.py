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
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ..providers.protocol import EngineError
from ..security.redaction import redact_secrets
from .eligibility import (
    ADMIN_JOB_ORIGIN,
    DURABLE_ORIGIN,
    ORDINARY_COMPLETION_ORIGIN,
    _origin_pair_valid,
    is_origin_provenance_eligible,
    is_replay_eligible,
)

PENDING = "pending"
REPLAYING = "replaying"
DELIVERED = "delivered"
FAILED = "failed"
EXPIRED = "expired"
PAUSED = "paused"
CANCELLED = "cancelled"
#: OD-1 (owner decision 2026-12-31): a terminal parking label. Never authority,
#: never replayable, set only by the guarded ``quarantine`` operation.
QUARANTINED = "quarantined"

STATES = (
    PENDING,
    REPLAYING,
    DELIVERED,
    FAILED,
    EXPIRED,
    PAUSED,
    CANCELLED,
    QUARANTINED,
)
#: OD-1 fixed reason enum: classification of what the row *is*, never a
#: claim about what it might have been (no provenance inference).
QUARANTINE_REASONS = (
    "null_scope",
    "null_origin",
    "pair_mismatch",
    "owner_review",
    "reconciliation_pending",
)
ORDINARY_EXECUTION_SCOPE = "ordinary"
DURABLE_EXECUTION_SCOPE = "durable"
ADMIN_JOB_EXECUTION_SCOPE = "admin_unkeyed"
EXECUTION_SCOPES = (
    ORDINARY_EXECUTION_SCOPE,
    DURABLE_EXECUTION_SCOPE,
    ADMIN_JOB_EXECUTION_SCOPE,
)
REPLAYABLE_EXECUTION_SCOPES = (
    ORDINARY_EXECUTION_SCOPE,
    ADMIN_JOB_EXECUTION_SCOPE,
)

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
    execution_scope  TEXT,
    admission_origin TEXT,
    authority_operation_id TEXT,
    authority_owner TEXT,
    authority_lease_id TEXT,
    authority_generation INTEGER,
    authority_organisation_id TEXT,
    authority_workspace_id TEXT,
    authority_key_lineage_id TEXT,
    authority_authenticated_key_id TEXT,
    authority_fingerprint TEXT,
    quarantine_reason TEXT,
    quarantine_snapshot_ref TEXT,
    quarantined_at TEXT,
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
    execution_scope: str | None
    admission_origin: str | None
    authority_operation_id: str | None = None
    authority_owner: str | None = None
    authority_lease_id: str | None = None
    authority_generation: int | None = None
    authority_organisation_id: str | None = None
    authority_workspace_id: str | None = None
    authority_key_lineage_id: str | None = None
    authority_authenticated_key_id: str | None = None
    authority_fingerprint: str | None = None
    quarantine_reason: str | None = None
    quarantine_snapshot_ref: str | None = None
    quarantined_at: str | None = None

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
            "execution_scope": self.execution_scope,
            "admission_origin": self.admission_origin,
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


def _quarantine_shape_matches(entry: QueueEntry, reason: str) -> bool:
    """OD-3 guard: the reason must describe what the row already is.

    No inference and no backfill: a reason that does not match the row's
    stored shape is refused rather than recorded.
    """
    scope = entry.execution_scope
    origin = entry.admission_origin
    if reason == "null_scope":
        return scope is None
    if reason == "null_origin":
        return origin is None
    if reason == "pair_mismatch":
        return scope is not None and origin is not None and not _origin_pair_valid(scope, origin)
    if reason == "owner_review":
        # An admin-like row already identified by owner review, or any row
        # whose provenance shape is already unprovable.
        return scope == ADMIN_JOB_EXECUTION_SCOPE or not is_origin_provenance_eligible(entry)
    if reason == "reconciliation_pending":
        return entry.last_error_class == "provider_outcome_unknown"
    return False


def _row(row: sqlite3.Row) -> QueueEntry:
    try:
        execution_scope = row["execution_scope"]
    except (KeyError, sqlite3.ProgrammingError):
        execution_scope = None
    try:
        admission_origin = row["admission_origin"]
    except (KeyError, sqlite3.ProgrammingError):
        admission_origin = None
    def _optional(name: str) -> Any:
        try:
            return row[name]
        except (KeyError, sqlite3.ProgrammingError):
            return None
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
        execution_scope=execution_scope,
        admission_origin=admission_origin,
        authority_operation_id=_optional("authority_operation_id"),
        authority_owner=_optional("authority_owner"),
        authority_lease_id=_optional("authority_lease_id"),
        authority_generation=_optional("authority_generation"),
        authority_organisation_id=_optional("authority_organisation_id"),
        authority_workspace_id=_optional("authority_workspace_id"),
        authority_key_lineage_id=_optional("authority_key_lineage_id"),
        authority_authenticated_key_id=_optional("authority_authenticated_key_id"),
        authority_fingerprint=_optional("authority_fingerprint"),
        quarantine_reason=_optional("quarantine_reason"),
        quarantine_snapshot_ref=_optional("quarantine_snapshot_ref"),
        quarantined_at=_optional("quarantined_at"),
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
            columns = {
                str(column["name"])
                for column in connection.execute(
                    "PRAGMA table_info(queue_entries)"
                ).fetchall()
            }
            if "execution_scope" not in columns:
                connection.execute(
                    "ALTER TABLE queue_entries "
                    "ADD COLUMN execution_scope TEXT"
                )
            if "admission_origin" not in columns:
                connection.execute(
                    "ALTER TABLE queue_entries "
                    "ADD COLUMN admission_origin TEXT"
                )
            authority_columns = {
                "authority_operation_id": "TEXT",
                "authority_owner": "TEXT",
                "authority_lease_id": "TEXT",
                "authority_generation": "INTEGER",
                "authority_organisation_id": "TEXT",
                "authority_workspace_id": "TEXT",
                "authority_key_lineage_id": "TEXT",
                "authority_authenticated_key_id": "TEXT",
                "authority_fingerprint": "TEXT",
            }
            columns = {
                str(column["name"])
                for column in connection.execute(
                    "PRAGMA table_info(queue_entries)"
                ).fetchall()
            }
            for name, sql_type in authority_columns.items():
                if name not in columns:
                    connection.execute(
                        f"ALTER TABLE queue_entries ADD COLUMN {name} {sql_type}"
                    )
            # OD-3 additive quarantine columns: no DEFAULT, no backfill.
            quarantine_columns = {
                "quarantine_reason": "TEXT",
                "quarantine_snapshot_ref": "TEXT",
                "quarantined_at": "TEXT",
            }
            columns = {
                str(column["name"])
                for column in connection.execute(
                    "PRAGMA table_info(queue_entries)"
                ).fetchall()
            }
            for name, sql_type in quarantine_columns.items():
                if name not in columns:
                    connection.execute(
                        f"ALTER TABLE queue_entries ADD COLUMN {name} {sql_type}"
                    )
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
        execution_scope: str,
    ) -> QueueEntry:
        """Store a non-ordinary queue entry with explicit scope.

        Ordinary completion and admin jobs must use the dedicated admission
        methods below. This prevents a low-level caller from manufacturing
        replay-eligible scope/origin metadata.
        """
        if execution_scope not in EXECUTION_SCOPES:
            raise QueueError("invalid_execution_scope", execution_scope)
        if execution_scope in (ORDINARY_EXECUTION_SCOPE, ADMIN_JOB_EXECUTION_SCOPE):
            raise QueueError("trusted_admission_required", execution_scope)
        return self._enqueue(
            idempotency_key=idempotency_key,
            scope=scope,
            body=body,
            ttl_hours=ttl_hours,
            now=now,
            execution_scope=execution_scope,
            admission_origin=DURABLE_ORIGIN,
        )

    def _enqueue(
        self,
        *,
        idempotency_key: str,
        scope: str,
        body: Any,
        ttl_hours: float,
        now: datetime | None,
        execution_scope: str,
        admission_origin: str,
        queue_id: str | None = None,
        authority_operation_id: str | None = None,
        authority_owner: str | None = None,
        authority_lease_id: str | None = None,
        authority_generation: int | None = None,
        authority_organisation_id: str | None = None,
        authority_workspace_id: str | None = None,
        authority_key_lineage_id: str | None = None,
        authority_authenticated_key_id: str | None = None,
        authority_fingerprint: str | None = None,
    ) -> QueueEntry:
        if execution_scope == ADMIN_JOB_EXECUTION_SCOPE:
            raise QueueError(
                "admin_replay_not_supported",
                "admin replay requires independent provenance authority",
            )
        expected_origin = {
            ORDINARY_EXECUTION_SCOPE: ORDINARY_COMPLETION_ORIGIN,
            ADMIN_JOB_EXECUTION_SCOPE: ADMIN_JOB_ORIGIN,
            DURABLE_EXECUTION_SCOPE: DURABLE_ORIGIN,
        }[execution_scope]
        if admission_origin != expected_origin:
            raise QueueError("invalid_admission_origin", admission_origin)
        moment = now or datetime.now(UTC)
        stored = redact_body(body)
        entry = QueueEntry(
            queue_id=queue_id or new_queue_id(moment),
            idempotency_key=idempotency_key,
            client_scope=scope,
            body_sha256=hashlib.sha256(stored.encode()).hexdigest(),
            body=stored,
            enqueued_at=_iso(moment),
            expires_at=_iso(moment + timedelta(hours=ttl_hours)),
            attempts=0,
            last_error_class=None,
            state=PENDING,
            execution_scope=execution_scope,
            admission_origin=admission_origin,
            authority_operation_id=authority_operation_id,
            authority_owner=authority_owner,
            authority_lease_id=authority_lease_id,
            authority_generation=authority_generation,
            authority_organisation_id=authority_organisation_id,
            authority_workspace_id=authority_workspace_id,
            authority_key_lineage_id=authority_key_lineage_id,
            authority_authenticated_key_id=authority_authenticated_key_id,
            authority_fingerprint=authority_fingerprint,
        )
        with self._connect() as connection:
            try:
                connection.execute(
                    "INSERT INTO queue_entries (queue_id, idempotency_key,"
                    " client_scope, body_sha256, body, enqueued_at, expires_at,"
                    " attempts, last_error_class, state, execution_scope,"
                    " admission_origin, authority_operation_id, authority_owner,"
                    " authority_lease_id, authority_generation,"
                    " authority_organisation_id, authority_workspace_id,"
                    " authority_key_lineage_id, authority_authenticated_key_id,"
                    " authority_fingerprint)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                    " ?, ?, ?, ?, ?, ?)",
                    (
                        entry.queue_id,
                        entry.idempotency_key,
                        entry.client_scope,
                        entry.body_sha256,
                        entry.body,
                        entry.enqueued_at,
                        entry.expires_at,
                        entry.attempts,
                        entry.last_error_class,
                        entry.state,
                        entry.execution_scope,
                        entry.admission_origin,
                        entry.authority_operation_id,
                        entry.authority_owner,
                        entry.authority_lease_id,
                        entry.authority_generation,
                        entry.authority_organisation_id,
                        entry.authority_workspace_id,
                        entry.authority_key_lineage_id,
                        entry.authority_authenticated_key_id,
                        entry.authority_fingerprint,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise QueueError(
                    "duplicate_idempotency_key", idempotency_key
                ) from exc
        return entry

    def enqueue_ordinary_completion(
        self,
        *,
        idempotency_key: str,
        scope: str,
        body: Any,
        ttl_hours: float,
        now: datetime | None = None,
        authority: dict[str, Any] | None = None,
    ) -> QueueEntry:
        """Server-owned ordinary completion admission."""
        required = (
            "queue_id",
            "operation_id",
            "reservation_owner",
            "lease_id",
            "fencing_generation",
            "organisation_id",
            "workspace_id",
            "key_lineage_id",
            "authenticated_key_id",
            "fingerprint",
        )
        if authority is None or any(not authority.get(field) for field in required):
            raise QueueError(
                "durable_authority_required",
                "ordinary completion requires PostgreSQL replay authority",
            )
        queue_id = authority.get("queue_id")
        return self._enqueue(
            idempotency_key=idempotency_key,
            scope=scope,
            body=body,
            ttl_hours=ttl_hours,
            now=now,
            execution_scope=ORDINARY_EXECUTION_SCOPE,
            admission_origin=ORDINARY_COMPLETION_ORIGIN,
            queue_id=queue_id,
            authority_operation_id=authority.get("operation_id"),
            authority_owner=authority.get("reservation_owner"),
            authority_lease_id=authority.get("lease_id"),
            authority_generation=authority.get("fencing_generation"),
            authority_organisation_id=authority.get("organisation_id"),
            authority_workspace_id=authority.get("workspace_id"),
            authority_key_lineage_id=authority.get("key_lineage_id"),
            authority_authenticated_key_id=authority.get("authenticated_key_id"),
            authority_fingerprint=authority.get("fingerprint"),
        )

    def enqueue_admin_job(
        self,
        *,
        idempotency_key: str,
        scope: str,
        body: Any,
        ttl_hours: float,
        now: datetime | None = None,
    ) -> QueueEntry:
        """Reject new admin admission; existing rows remain evidence."""
        raise QueueError(
            "admin_replay_not_supported",
            "admin replay requires independent provenance authority",
        )

    def purge(self, *, now: datetime | None = None) -> dict[str, int]:
        """Mark past-TTL entries ``expired`` and delete every expired row."""
        moment = now or datetime.now(UTC)
        with self._connect() as connection:
            marked = 0
            deleted = 0
            for entry in self.entries():
                if entry.state == PENDING and entry.expires_at <= _iso(moment):
                    if not is_origin_provenance_eligible(entry):
                        continue
                    if entry.execution_scope == ADMIN_JOB_EXECUTION_SCOPE:
                        continue
                    connection.execute(
                        "UPDATE queue_entries SET state = ? "
                        "WHERE queue_id = ?",
                        (EXPIRED, entry.queue_id),
                    )
                    marked += 1
                elif entry.state == EXPIRED:
                    if not is_origin_provenance_eligible(entry):
                        continue
                    if entry.execution_scope in (
                        ORDINARY_EXECUTION_SCOPE,
                        ADMIN_JOB_EXECUTION_SCOPE,
                    ):
                        continue
                    connection.execute(
                        "DELETE FROM queue_entries WHERE queue_id = ?",
                        (entry.queue_id,),
                    )
                    deleted += 1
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
        current = self.get(queue_id)
        if current is not None and current.execution_scope == ADMIN_JOB_EXECUTION_SCOPE:
            raise QueueError("replay_not_allowed", "admin_replay_not_supported")
        return self._transition(queue_id, to_state=PAUSED, from_states=(PENDING,))

    def resume(self, queue_id: str) -> QueueEntry:
        """Return a paused job to pending, eligible for drain again."""
        current = self.get(queue_id)
        if current is None:
            raise QueueError("unknown_job")
        if current.state != PAUSED:
            raise QueueError("invalid_state", current.state)
        if current.execution_scope == ADMIN_JOB_EXECUTION_SCOPE:
            raise QueueError("replay_not_allowed", "admin_replay_not_supported")
        if not is_origin_provenance_eligible(current):
            raise QueueError("replay_not_allowed", "ambiguous_or_unverified_origin")
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE queue_entries SET state = ? "
                "WHERE queue_id = ? AND state = ? "
                "AND execution_scope = ? "
                "AND admission_origin = ?",
                (
                    PENDING,
                    queue_id,
                    PAUSED,
                    current.execution_scope,
                    current.admission_origin,
                ),
            )
            if cursor.rowcount != 1:
                raise QueueError("replay_not_allowed", "origin_changed_during_resume")
        updated = self.get(queue_id)
        assert updated is not None
        return updated

    def cancel(self, queue_id: str) -> QueueEntry:
        """Terminal: a pending or paused job will never replay."""
        current = self.get(queue_id)
        if current is not None and current.execution_scope == ADMIN_JOB_EXECUTION_SCOPE:
            raise QueueError("replay_not_allowed", "admin_replay_not_supported")
        return self._transition(queue_id, to_state=CANCELLED, from_states=(PENDING, PAUSED))

    def quarantine(
        self,
        queue_id: str,
        *,
        reason: str,
        snapshot_ref: str,
        authorized_by: str,
        now: datetime | None = None,
    ) -> QueueEntry:
        """OD-3 guarded single-row park: label only, never authority.

        Sets the terminal ``quarantined`` state and stores the fixed-enum reason
        plus the external evidence reference. It grants no authority, never
        replays, never infers provenance, and never sweeps: one row per call,
        from ``pending`` only, and only when the row is already in a
        quarantine-eligible shape.
        """
        if reason not in QUARANTINE_REASONS:
            raise QueueError("invalid_reason", reason)
        if not snapshot_ref or not authorized_by:
            raise QueueError(
                "quarantine_unauthorized", "missing_evidence_or_authority"
            )
        current = self.get(queue_id)
        if current is None:
            raise QueueError("unknown_job")
        if current.state != PENDING:
            raise QueueError("invalid_state", current.state)
        if not _quarantine_shape_matches(current, reason):
            raise QueueError("quarantine_not_applicable", reason)
        moment = _iso(now or datetime.now(UTC))
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE queue_entries SET state = ?, quarantine_reason = ?, "
                "quarantine_snapshot_ref = ?, quarantined_at = ? "
                "WHERE queue_id = ? AND state = ?",
                (QUARANTINED, reason, snapshot_ref, moment, queue_id, PENDING),
            )
            if cursor.rowcount != 1:
                raise QueueError("invalid_state", "quarantine_row_changed")
        updated = self.get(queue_id)
        assert updated is not None
        return updated

    def record_outcome(
        self, queue_id: str, *, state: str, attempts: int, error_class: str | None
    ) -> None:
        """Record one replay outcome (Phase 55 scheduled-drain path).

        Mirrors the UPDATE drain performs after its executor returns, so
        the scheduled path and the serial path leave identical rows.
        """
        with self._connect() as connection:
            cur = connection.execute(
                "UPDATE queue_entries SET state = ?, attempts = ?,"
                " last_error_class = ? WHERE queue_id = ? AND state = ?",
                (state, attempts, error_class, queue_id, REPLAYING),
            )
            if cur.rowcount == 0:
                raise QueueError("invalid_state", "record_outcome requires REPLAYING")

    def drain_one(
        self,
        queue_id: str,
        executor: Callable[..., bool],
        *,
        now: datetime | None = None,
        max_attempts: int = 3,
        provenance_verifier: Any | None = None,
        signed_admission_record: Any | None = None,
        evidence_object_reference: str | None = None,
    ) -> str:
        """Claim, replay, and record one entry (Phase 55 scheduled path).

        Mirrors ``drain`` for a single entry: expire an expired target
        instead of replaying it, atomically claim (PENDING->REPLAYING), write
        REPLAYING before executing, then record delivered/retained/failed.
        Returns the resulting state, or the entry's current state when it
        is not pending (never double-delivers a claimed entry).
        """
        moment = now or datetime.now(UTC)
        entry = self.get(queue_id)
        if entry is None:
            return FAILED
        if entry.state != PENDING:
            return entry.state
        if entry.expires_at <= _iso(moment):
            if entry.execution_scope == ADMIN_JOB_EXECUTION_SCOPE:
                return entry.state
            with self._connect() as connection:
                if is_origin_provenance_eligible(entry):
                    connection.execute(
                        "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
                        (EXPIRED, entry.queue_id),
                    )
                    return EXPIRED
            return entry.state
        if not is_replay_eligible(
            entry,
            now=moment,
            provenance_verifier=provenance_verifier,
            signed_admission_record=signed_admission_record,
            evidence_object_reference=evidence_object_reference,
        ):
            return entry.state
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM queue_entries WHERE queue_id = ?", (queue_id,)
            ).fetchone()
            if row is None:
                return FAILED
            claimed_entry = _row(row)
            if not is_replay_eligible(
                claimed_entry,
                now=moment,
                provenance_verifier=provenance_verifier,
                signed_admission_record=signed_admission_record,
                evidence_object_reference=evidence_object_reference,
            ):
                return claimed_entry.state
            cur = connection.execute(
                "UPDATE queue_entries SET state = ? "
                "WHERE queue_id = ? AND state = ?",
                (REPLAYING, queue_id, PENDING),
            )
            if cur.rowcount == 0:
                current = self.get(queue_id)
                return current.state if current else FAILED
        claimed = self.get(queue_id)
        assert claimed is not None
        if (
            claimed.execution_scope in (
                ORDINARY_EXECUTION_SCOPE,
                ADMIN_JOB_EXECUTION_SCOPE,
            )
        ):
            from ..commands import _replay_entry as canonical_replay

            if executor is not canonical_replay:
                self.record_outcome(
                    entry.queue_id,
                    state=REPLAYING,
                    attempts=claimed.attempts + 1,
                    error_class="unauthorized_executor",
                )
                return REPLAYING
        try:
            if (
                claimed.execution_scope in (
                    ORDINARY_EXECUTION_SCOPE,
                    ADMIN_JOB_EXECUTION_SCOPE,
                )
            ):
                replay_entry = replace(claimed, state=PENDING)
                if (
                    getattr(canonical_replay, "__module__", "") == "sabiroute.commands"
                    and getattr(canonical_replay, "__name__", "") == "_replay_entry"
                ):
                    ok = canonical_replay(
                        replay_entry,
                        queue_store=self,
                        now=moment,
                        provenance_verifier=provenance_verifier,
                        signed_admission_record=signed_admission_record,
                        evidence_object_reference=evidence_object_reference,
                    )
                else:
                    ok = canonical_replay(replay_entry)
            else:
                ok = executor(replace(claimed, state=PENDING))
        except Exception as exc:  # noqa: BLE001
            ok = False
            error_class: str | None = type(exc).__name__
            status_code = getattr(exc, "status_code", None)
            if isinstance(exc, EngineError) and (
                getattr(exc, "timed_out", False)
                or status_code is None
                or (isinstance(status_code, int) and status_code >= 500)
            ):
                self.record_outcome(
                    entry.queue_id,
                    state=REPLAYING,
                    attempts=claimed.attempts + 1,
                    error_class="provider_outcome_unknown",
                )
                return REPLAYING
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
        executor: Callable[..., bool],
        *,
        now: datetime | None = None,
        limit: int | None = None,
        dry_run: bool = False,
        max_attempts: int = 3,
        provenance_verifier: Any | None = None,
        signed_admission_record: Any | None = None,
        evidence_object_reference: str | None = None,
    ) -> dict[str, Any]:
        """Replay pending entries FIFO per client scope.

        ``executor`` returns ``True`` when the entry was delivered (including
        the case where the provider had already seen the idempotency key) and
        ``False`` when the replay failed. It is never called on a dry run.
        """
        moment = now or datetime.now(UTC)
        stranded = self.entries(state=REPLAYING)
        pending = self.entries(state=PENDING)
        expired = [entry for entry in pending if entry.expires_at <= _iso(moment)]
        live = [entry for entry in pending if entry.expires_at > _iso(moment)]
        blocked = [
            entry for entry in live
            if not is_replay_eligible(
                entry,
                now=moment,
                provenance_verifier=provenance_verifier,
                signed_admission_record=signed_admission_record,
                evidence_object_reference=evidence_object_reference,
            )
        ]
        live = [
            entry for entry in live
            if is_replay_eligible(
                entry,
                now=moment,
                provenance_verifier=provenance_verifier,
                signed_admission_record=signed_admission_record,
                evidence_object_reference=evidence_object_reference,
            )
        ]
        expired_safe = [
            entry for entry in expired
            if is_origin_provenance_eligible(entry)
            and entry.execution_scope != ADMIN_JOB_EXECUTION_SCOPE
        ]
        expired_blocked = [
            entry for entry in expired
            if not is_origin_provenance_eligible(entry)
            or entry.execution_scope == ADMIN_JOB_EXECUTION_SCOPE
        ]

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
                "would_expire": [entry.as_dict() for entry in expired_safe],
                "would_recover": [],
                "blocked": [entry.as_dict() for entry in blocked + expired_blocked],
                "stranded_replaying": [entry.as_dict() for entry in stranded],
                "replayed": 0,
            }

        if expired_safe:
            with self._connect() as connection:
                connection.executemany(
                    "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
                    [(EXPIRED, entry.queue_id) for entry in expired_safe],
                )

        delivered: list[str] = []
        failed: list[str] = []
        retained: list[str] = []
        for entry in selected:
            state = self.drain_one(
                entry.queue_id,
                executor,
                now=moment,
                max_attempts=max_attempts,
                provenance_verifier=provenance_verifier,
                signed_admission_record=signed_admission_record,
                evidence_object_reference=evidence_object_reference,
            )
            if state == DELIVERED:
                delivered.append(entry.queue_id)
            elif state == FAILED:
                failed.append(entry.queue_id)
            else:
                retained.append(entry.queue_id)

        return {
            "dry_run": False,
            "replayed": len(selected),
            "delivered": delivered,
            "failed": failed,
            "blocked": [entry.queue_id for entry in blocked + expired_blocked],
            "stranded_replaying": [entry.queue_id for entry in stranded],
            "retained": retained,
            "expired": [entry.queue_id for entry in expired_safe],
            "recovered": [],
        }


def utcnow() -> datetime:
    """Indirection so tests can freeze time without patching ``datetime``."""
    return datetime.now(UTC)


def monotonic_ms() -> int:
    return int(time.monotonic() * 1000)
