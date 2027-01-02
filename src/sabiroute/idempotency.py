"""PL12-T5: gateway-side ``Idempotency-Key`` dedupe for chat completions.

Exactly one provider execution per (tenant, key) within the retention
window: a duplicate request carrying the same key and the same payload
fingerprint replays the stored successful response instead of executing
again. The same key with a *different* payload is a conflict (409), the
Stripe-style rule the SDK retry contract depends on.

Bounded and expirable: at most ``max_entries`` completed records and a
``ttl_seconds`` lifetime, both from the store defaults. In-memory only —
a restart forgets records, which degrades to ordinary re-execution,
never to a wrong replay. Keys are scoped by ``(project_id, key_id)`` so
one tenant can never replay another tenant's response, and the key
value itself is never logged or stored in plaintext beyond the dict
key of this process-local store.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, create_engine, insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.exc import IntegrityError

from .security.store import (
    _IDEMPOTENCY_ACTIVATION,
    _IDEMPOTENCY_OPERATIONS,
)

#: Retention window for a completed record. Long enough to cover client
#: retries after a lost response, short enough to bound memory.
DEFAULT_TTL_SECONDS = 600.0
#: Hard cap on completed records; oldest evicted first.
DEFAULT_MAX_ENTRIES = 1024
#: Header name (case-insensitive per HTTP).
IDEMPOTENCY_HEADER = "idempotency-key"
IDEMPOTENCY_FINGERPRINT_SCHEMA_VERSION = "1"
IDEMPOTENCY_LEASE_SECONDS = 30.0
IDEMPOTENCY_COMPLETED_TTL_SECONDS = 600.0
IDEMPOTENCY_PROTOCOL_VERSION = "wp-idem-06-v1"
IDEMPOTENCY_HEDGE_POLICY_DIGEST = "durable-idempotency-plain-execution-v1"
QUEUE_REPLAY_PROTOCOL_VERSION = "wp-idem-07a-s4rb-v1"
IDEMPOTENCY_SCHEMA_REVISION = "0019-wp-idem-07a-s4rb"
IDEMPOTENCY_BLIND_INDEX_ENV = "SABIROUTE_IDEMPOTENCY_BLIND_INDEX_KEY"
_BLIND_INDEX_DOMAIN = b"sabiroute:v1:idempotency-key:"


@dataclass(frozen=True, slots=True)
class RecoveryDecision:
    """Read-only durable recovery contract for one exact queue operation."""

    status: str
    action: str
    claimable: bool
    invocation_allowed: bool
    automatic_replay_allowed: bool
    owner_reconciliation_required: bool
    terminal: bool
    row: dict[str, Any] | None


class BlindIndexKeyError(ValueError):
    pass


def parse_blind_index_key(raw: str | None) -> bytes:
    """Parse the owner-approved canonical 32-byte blind-index key."""
    if raw is None:
        raise BlindIndexKeyError("SABIROUTE_IDEMPOTENCY_BLIND_INDEX_KEY is missing")
    value = raw.strip()
    try:
        if value.startswith("hex:"):
            encoded = value[4:]
            if len(encoded) != 64:
                raise BlindIndexKeyError("blind-index hex key must encode exactly 32 bytes")
            key = bytes.fromhex(encoded)
        elif value.startswith("base64:"):
            encoded = value[7:]
            if not encoded:
                raise BlindIndexKeyError("blind-index base64 key is empty")
            key = base64.b64decode(encoded.encode("ascii"), validate=True)
        else:
            raise BlindIndexKeyError(
                "blind-index key must use the hex:<64> or base64:<44> canonical prefix"
            )
    except (binascii.Error, UnicodeEncodeError, ValueError) as exc:
        raise BlindIndexKeyError("blind-index key is malformed") from exc
    if len(key) != 32:
        raise BlindIndexKeyError("blind-index key must encode exactly 32 bytes")
    return key


def blind_index(key_material: bytes, client_key: str) -> str:
    return hmac.new(
        key_material,
        _BLIND_INDEX_DOMAIN + client_key.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def blind_index_key_fingerprint(key_material: bytes) -> str:
    return hashlib.sha256(b"sabiroute:blind-index:key-fingerprint:v1:" + key_material).hexdigest()


def payload_fingerprint(payload: Any) -> str:
    """Stable digest of a request payload for mismatch detection.

    Canonical JSON (sorted keys) over the parsed payload; falls back to
    ``repr`` for non-serializable shapes so fingerprinting never raises
    into the request path.
    """
    try:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        canonical = repr(payload)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class _Entry:
    fingerprint: str
    state: str  # "in_flight" | "complete"
    body: dict[str, Any] | None = None
    deployment: str | None = None
    stored_at: float = 0.0


@dataclass
class IdempotencyStore:
    """Claim/store/replay for (tenant, key) pairs. Thread-safe."""

    ttl_seconds: float = DEFAULT_TTL_SECONDS
    max_entries: int = DEFAULT_MAX_ENTRIES
    _clock: Any = field(default=time.monotonic, repr=False)
    _entries: OrderedDict[tuple[str, str, str], _Entry] = field(default_factory=OrderedDict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @staticmethod
    def _scope(project_id: str, key_id: str, key: str) -> tuple[str, str, str]:
        return (project_id, key_id, key)

    def _purge_expired(self) -> None:
        now = self._clock()
        expired = [
            scope
            for scope, entry in self._entries.items()
            if entry.state == "complete" and now - entry.stored_at > self.ttl_seconds
        ]
        for scope in expired:
            del self._entries[scope]

    def claim(
        self, project_id: str, key_id: str, key: str, fingerprint: str
    ) -> tuple[str, _Entry | None]:
        """Reserve ``key`` for execution, or report the existing state.

        Returns ``("claimed", entry)`` when the caller now owns execution,
        ``("replay", entry)`` for a completed record with a matching
        fingerprint, ``("conflict", entry)`` for a fingerprint mismatch,
        and ``("in_flight", entry)`` when another request owns the key.
        """
        scope = self._scope(project_id, key_id, key)
        with self._lock:
            self._purge_expired()
            existing = self._entries.get(scope)
            if existing is None:
                entry = _Entry(fingerprint=fingerprint, state="in_flight")
                self._entries[scope] = entry
                return "claimed", entry
            if existing.fingerprint != fingerprint:
                return "conflict", existing
            if existing.state == "complete":
                self._entries.move_to_end(scope)
                return "replay", existing
            return "in_flight", existing

    def complete(
        self,
        project_id: str,
        key_id: str,
        key: str,
        *,
        body: dict[str, Any],
        deployment: str,
    ) -> None:
        """Mark a claimed key complete with its successful response."""
        scope = self._scope(project_id, key_id, key)
        with self._lock:
            entry = self._entries.get(scope)
            if entry is None or entry.state != "in_flight":
                return
            entry.state = "complete"
            entry.body = body
            entry.deployment = deployment
            entry.stored_at = self._clock()
            self._entries.move_to_end(scope)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)

    def release(self, project_id: str, key_id: str, key: str) -> None:
        """Drop an in-flight claim whose execution did not succeed.

        Only the in-flight marker is removed; a completed record (the
        claim owner's own store racing a release) is kept.
        """
        scope = self._scope(project_id, key_id, key)
        with self._lock:
            entry = self._entries.get(scope)
            if entry is not None and entry.state == "in_flight":
                del self._entries[scope]

    def get(self, project_id: str, key_id: str, key: str) -> _Entry | None:
        scope = self._scope(project_id, key_id, key)
        with self._lock:
            entry = self._entries.get(scope)
            if entry is not None and entry.state == "complete":
                return entry
            return None

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


class PostgresIdempotencyStore:
    """PostgreSQL-authoritative idempotency reservation and replay store."""

    durable = True

    def __init__(self, database_url: str, *, blind_index_key: bytes | None = None):
        url = database_url
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
        elif url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url.removeprefix("postgres://")
        self._engine = create_engine(url, pool_pre_ping=True)
        self._blind_index_key: bytes | None
        try:
            self._blind_index_key = blind_index_key or parse_blind_index_key(
                __import__("os").environ.get(IDEMPOTENCY_BLIND_INDEX_ENV)
            )
        except BlindIndexKeyError as exc:
            self._blind_index_key = None
            self._key_error = str(exc)
        else:
            self._key_error = ""
        self._key_fingerprint = (
            blind_index_key_fingerprint(self._blind_index_key)
            if self._blind_index_key is not None
            else ""
        )

    def ready(self) -> bool:
        if self._blind_index_key is None:
            return False
        try:
            with self._engine.connect() as connection:
                row = connection.execute(
                    select(_IDEMPOTENCY_ACTIVATION).where(
                        _IDEMPOTENCY_ACTIVATION.c.id == "batch-a"
                    )
                ).mappings().one_or_none()
                from sqlalchemy import inspect

                operation_columns = {
                    column["name"]
                    for column in inspect(connection).get_columns(
                        _IDEMPOTENCY_OPERATIONS.name
                    )
                }
                required_queue_columns = {
                    "queue_id",
                    "queue_fingerprint",
                    "queue_protocol_version",
                    "queue_admission_class",
                    "queue_bound_at",
                }
                if not required_queue_columns.issubset(operation_columns):
                    return False
        except Exception:
            return False
        if row is None:
            return False
        return bool(
            row["state"] == "ACTIVATED"
            and row["blind_index_key_fingerprint"] == self._key_fingerprint
            and row["schema_revision"] == IDEMPOTENCY_SCHEMA_REVISION
            and row["protocol_version"] == IDEMPOTENCY_PROTOCOL_VERSION
            and row["hedge_policy_digest"] == IDEMPOTENCY_HEDGE_POLICY_DIGEST
        )

    def activate(self) -> bool:
        if self._blind_index_key is None:
            return False
        now = datetime.now(UTC)
        with self._engine.begin() as connection:
            existing = connection.execute(
                select(_IDEMPOTENCY_ACTIVATION).where(
                    _IDEMPOTENCY_ACTIVATION.c.id == "batch-a"
                )
            ).mappings().one_or_none()
            # shortcut: refuse incompatible activation; key rotation needs a separate migration.
            if existing is not None and (
                (
                    existing["blind_index_key_fingerprint"] is not None
                    and existing["blind_index_key_fingerprint"] != self._key_fingerprint
                )
                or (
                    existing["state"] == "ACTIVATED"
                    and (
                        existing["schema_revision"] != IDEMPOTENCY_SCHEMA_REVISION
                        or existing["protocol_version"] != IDEMPOTENCY_PROTOCOL_VERSION
                        or existing["hedge_policy_digest"]
                        != IDEMPOTENCY_HEDGE_POLICY_DIGEST
                    )
                )
            ):
                return False
            result = connection.execute(
                update(_IDEMPOTENCY_ACTIVATION)
                .where(_IDEMPOTENCY_ACTIVATION.c.id == "batch-a")
                .values(
                    state="ACTIVATED",
                    blind_index_key_fingerprint=self._key_fingerprint,
                    blind_index_key_id="active",
                    schema_revision=IDEMPOTENCY_SCHEMA_REVISION,
                    protocol_version=IDEMPOTENCY_PROTOCOL_VERSION,
                    hedge_policy_digest=IDEMPOTENCY_HEDGE_POLICY_DIGEST,
                    updated_at=now,
                )
            )
            if result.rowcount == 0:
                connection.execute(
                    insert(_IDEMPOTENCY_ACTIVATION).values(
                        id="batch-a",
                        state="ACTIVATED",
                        blind_index_key_fingerprint=self._key_fingerprint,
                        blind_index_key_id="active",
                        schema_revision=IDEMPOTENCY_SCHEMA_REVISION,
                        protocol_version=IDEMPOTENCY_PROTOCOL_VERSION,
                        hedge_policy_digest=IDEMPOTENCY_HEDGE_POLICY_DIGEST,
                        created_at=now,
                        updated_at=now,
                    )
                )
        return self.ready()

    def claim(
        self,
        *,
        organisation_id: str,
        workspace_id: str,
        key_lineage_id: str,
        authenticated_key_id: str,
        operation_class: str,
        client_key: str,
        fingerprint: str,
    ) -> tuple[str, dict[str, Any] | None]:
        if not self.ready():
            return "store_unavailable", None
        if not organisation_id or not workspace_id or not key_lineage_id:
            return "tenant_identity_unavailable", None

        if self._blind_index_key is None:
            return "store_unavailable", None
        stable_index = blind_index(self._blind_index_key, client_key)
        now = datetime.now(UTC)
        lease_expires = now + timedelta(seconds=IDEMPOTENCY_LEASE_SECONDS)
        owner = uuid.uuid4().hex
        lease_id = uuid.uuid4().hex

        with self._engine.begin() as connection:
            values = {
                "organisation_id": organisation_id,
                "workspace_id": workspace_id,
                "key_lineage_id": key_lineage_id,
                "authenticated_key_id": authenticated_key_id,
                "operation_class": operation_class,
                "blind_index": stable_index,
                "fingerprint": fingerprint,
                "fingerprint_schema_version": IDEMPOTENCY_FINGERPRINT_SCHEMA_VERSION,
                "state": "RESERVED",
                "execution_phase": "RESERVED",
                "reservation_owner": owner,
                "lease_id": lease_id,
                "lease_expires_at": lease_expires,
                "fencing_generation": 1,
                "created_at": now,
                "updated_at": now,
                "replay_expires_at": now + timedelta(seconds=IDEMPOTENCY_COMPLETED_TTL_SECONDS),
                "replay_available": False,
            }
            operation_id = uuid.uuid4().hex
            values["operation_id"] = operation_id
            if connection.dialect.name == "postgresql":
                inserted_row = connection.execute(
                    postgres_insert(_IDEMPOTENCY_OPERATIONS)
                    .values(**values)
                    .on_conflict_do_nothing()
                    .returning(_IDEMPOTENCY_OPERATIONS.c.operation_id)
                ).mappings().first()
                inserted = inserted_row is not None
            else:
                inserted = connection.execute(
                    insert(_IDEMPOTENCY_OPERATIONS).values(**values)
                ).rowcount == 1
            row_mapping = connection.execute(
                select(_IDEMPOTENCY_OPERATIONS).where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.organisation_id == organisation_id,
                        _IDEMPOTENCY_OPERATIONS.c.workspace_id == workspace_id,
                        _IDEMPOTENCY_OPERATIONS.c.key_lineage_id == key_lineage_id,
                        _IDEMPOTENCY_OPERATIONS.c.operation_class == operation_class,
                        _IDEMPOTENCY_OPERATIONS.c.blind_index == stable_index,
                    )
                )
            ).mappings().one()
            row: dict[str, Any] = dict(row_mapping)

        if inserted:
            return "claimed", dict(row)
        if row["state"] == "COMPLETED":
            if row["fingerprint"] != fingerprint:
                return "conflict", dict(row)
            if (
                row["replay_expires_at"] is not None
                and row["replay_expires_at"] <= datetime.now(UTC)
            ):
                with self._engine.begin() as connection:
                    owner = uuid.uuid4().hex
                    lease_id = uuid.uuid4().hex
                    lease_expires = datetime.now(UTC) + timedelta(seconds=IDEMPOTENCY_LEASE_SECONDS)
                    updated = connection.execute(
                        update(_IDEMPOTENCY_OPERATIONS)
                        .where(
                            and_(
                                _IDEMPOTENCY_OPERATIONS.c.operation_id == row["operation_id"],
                                _IDEMPOTENCY_OPERATIONS.c.state == "COMPLETED",
                                _IDEMPOTENCY_OPERATIONS.c.fingerprint == fingerprint,
                                _IDEMPOTENCY_OPERATIONS.c.replay_expires_at <= datetime.now(UTC),
                            )
                        )
                        .values(
                            state="RESERVED",
                            execution_phase="RESERVED",
                            reservation_owner=owner,
                            lease_id=lease_id,
                            lease_expires_at=lease_expires,
                            fencing_generation=row["fencing_generation"] + 1,
                            response_body=None,
                            response_deployment=None,
                            response_fingerprint=None,
                            replay_available=False,
                            completed_at=None,
                            updated_at=datetime.now(UTC),
                        )
                    )
                    if updated.rowcount == 1:
                        row = dict(row)
                        row.update(
                            state="RESERVED",
                            execution_phase="RESERVED",
                            reservation_owner=owner,
                            lease_id=lease_id,
                            lease_expires_at=lease_expires,
                            fencing_generation=row["fencing_generation"] + 1,
                        )
                        return "claimed", row
                return "in_progress", dict(row)
            if not row["replay_available"] or row["response_body"] is None:
                return "response_not_replayable", dict(row)
            return "replay", dict(row)
        if row["fingerprint"] != fingerprint:
            return "conflict", dict(row)
        if row["state"] in {"UNKNOWN", "RECONCILIATION_REQUIRED"}:
            return "unresolved", dict(row)
        if row["state"] in {"RESERVED", "EXECUTION_AUTHORIZED", "INVOCATION_MAY_HAVE_STARTED",
                           "PROVIDER_ACCEPTED", "IN_PROGRESS"}:
            if row["lease_expires_at"] is not None and row["lease_expires_at"] > datetime.now(UTC):
                return "in_progress", dict(row)
            return "unresolved", dict(row)
        if row["state"] == "CONFIRMED_FAILURE":
            return "confirmed_failure", dict(row)
        if row["state"] == "CANCELLED":
            return "cancelled", dict(row)
        return "in_progress", dict(row)

    def bind_queue_authority(
        self,
        *,
        queue_id: str,
        organisation_id: str,
        workspace_id: str,
        key_lineage_id: str,
        authenticated_key_id: str,
        operation_class: str = "chat_completion",
        client_key: str,
        fingerprint: str,
    ) -> tuple[str, dict[str, Any] | None]:
        """Bind a new exact queue ID to an independently authoritative PG reservation."""
        if not self.ready():
            return "store_unavailable", None
        if not queue_id or not organisation_id or not workspace_id or not key_lineage_id:
            return "tenant_identity_unavailable", None
        if not client_key or not fingerprint:
            return "authority_invalid", None
        if self._blind_index_key is None:
            return "store_unavailable", None

        stable_index = blind_index(self._blind_index_key, client_key)
        now = datetime.now(UTC)
        owner = uuid.uuid4().hex
        lease_id = uuid.uuid4().hex
        with self._engine.begin() as connection:
            existing_queue = connection.execute(
                select(_IDEMPOTENCY_OPERATIONS).where(
                    _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
                )
            ).mappings().one_or_none()
            if existing_queue is not None:
                row = dict(existing_queue)
                if (
                    row["organisation_id"] == organisation_id
                    and row["workspace_id"] == workspace_id
                    and row["key_lineage_id"] == key_lineage_id
                    and row["authenticated_key_id"] == authenticated_key_id
                    and row["operation_class"] == operation_class
                    and row["fingerprint"] == fingerprint
                    and row["queue_fingerprint"] == fingerprint
                    and row["queue_protocol_version"] == QUEUE_REPLAY_PROTOCOL_VERSION
                    and row["queue_admission_class"] == "ordinary_completion"
                ):
                    return "bound", row
                return "authority_conflict", row

            existing_logical = connection.execute(
                select(_IDEMPOTENCY_OPERATIONS).where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.organisation_id == organisation_id,
                        _IDEMPOTENCY_OPERATIONS.c.workspace_id == workspace_id,
                        _IDEMPOTENCY_OPERATIONS.c.key_lineage_id == key_lineage_id,
                        _IDEMPOTENCY_OPERATIONS.c.operation_class == operation_class,
                        _IDEMPOTENCY_OPERATIONS.c.blind_index == stable_index,
                    )
                )
            ).mappings().one_or_none()
            if existing_logical is not None:
                row = dict(existing_logical)
                if row["queue_id"] is not None:
                    return "authority_conflict", row
                return "operation_already_authorized", row

            values = {
                "operation_id": uuid.uuid4().hex,
                "queue_id": queue_id,
                "queue_fingerprint": fingerprint,
                "queue_protocol_version": QUEUE_REPLAY_PROTOCOL_VERSION,
                "queue_admission_class": "ordinary_completion",
                "queue_bound_at": now,
                "organisation_id": organisation_id,
                "workspace_id": workspace_id,
                "key_lineage_id": key_lineage_id,
                "authenticated_key_id": authenticated_key_id,
                "operation_class": operation_class,
                "blind_index": stable_index,
                "fingerprint": fingerprint,
                "fingerprint_schema_version": IDEMPOTENCY_FINGERPRINT_SCHEMA_VERSION,
                "state": "RESERVED",
                "execution_phase": "RESERVED",
                "reservation_owner": owner,
                "lease_id": lease_id,
                "lease_expires_at": now + timedelta(seconds=IDEMPOTENCY_LEASE_SECONDS),
                "fencing_generation": 1,
                "replay_available": False,
                "created_at": now,
                "updated_at": now,
                "replay_expires_at": None,
            }
            try:
                connection.execute(insert(_IDEMPOTENCY_OPERATIONS).values(**values))
                # SQLAlchemy/DBAPI rowcount is not a portable success signal for
                # PostgreSQL inserts. A successful insert returning no rowcount
                # is still authoritative; exceptions remain conflict/unavailable.
                return "bound", dict(values)
            except IntegrityError:
                return "authority_conflict", None

    def claim_queue_authority(
        self,
        *,
        queue_id: str,
        organisation_id: str,
        workspace_id: str,
        key_lineage_id: str,
        authenticated_key_id: str,
        operation_class: str,
        fingerprint: str,
        client_key: str,
    ) -> tuple[str, dict[str, Any] | None]:
        """Create a replay-specific fenced claim for one exact queue record."""
        if not self.ready():
            return "store_unavailable", None
        now = datetime.now(UTC)
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_IDEMPOTENCY_OPERATIONS).where(
                    _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
                )
            ).mappings().one_or_none()
            if row is None:
                return "authority_missing", None
            current = dict(row)
            if not client_key:
                return "authority_invalid", current
            if (
                self._blind_index_key is not None
                and current["blind_index"] != blind_index(self._blind_index_key, client_key)
            ):
                return "authority_conflict", current
            if (
                current["organisation_id"] != organisation_id
                or current["workspace_id"] != workspace_id
                or current["key_lineage_id"] != key_lineage_id
                or current["authenticated_key_id"] != authenticated_key_id
                or current["operation_class"] != operation_class
                or current["fingerprint"] != fingerprint
                or current["queue_fingerprint"] != fingerprint
                or current["queue_protocol_version"] != QUEUE_REPLAY_PROTOCOL_VERSION
                or current["queue_admission_class"] != "ordinary_completion"
            ):
                return "authority_conflict", current
            if current["state"] != "RESERVED":
                if current["state"] in {"UNKNOWN", "RECONCILIATION_REQUIRED"}:
                    return "unresolved", current
                if current["state"] == "COMPLETED":
                    return "already_completed", current
                if current["state"] == "CONFIRMED_FAILURE":
                    return "confirmed_failure", current
                if current["state"] == "CANCELLED":
                    return "cancelled", current
                if current["state"] == "EXPIRED":
                    return "expired", current
                return "in_progress", current

            owner = uuid.uuid4().hex
            lease_id = uuid.uuid4().hex
            generation = int(current["fencing_generation"]) + 1
            lease_expires = now + timedelta(seconds=IDEMPOTENCY_LEASE_SECONDS)
            result = connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.operation_id == current["operation_id"],
                        _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id,
                        _IDEMPOTENCY_OPERATIONS.c.state == "RESERVED",
                        _IDEMPOTENCY_OPERATIONS.c.queue_fingerprint == fingerprint,
                    )
                )
                .values(
                    reservation_owner=owner,
                    lease_id=lease_id,
                    lease_expires_at=lease_expires,
                    fencing_generation=generation,
                    execution_phase="RESERVED",
                    updated_at=now,
                )
            )
            if result.rowcount != 1:
                return "authority_unresolved", current
            current.update(
                reservation_owner=owner,
                lease_id=lease_id,
                lease_expires_at=lease_expires,
                fencing_generation=generation,
            )
            return "claimed", current

    def queue_recovery_status(
        self,
        *,
        queue_id: str,
        organisation_id: str,
        workspace_id: str,
        key_lineage_id: str,
        authenticated_key_id: str,
        operation_class: str,
        fingerprint: str,
        client_key: str,
    ) -> tuple[str, dict[str, Any] | None]:
        """Read-only exact queue/PG recovery classification; never mutates state."""
        if not self.ready():
            return "store_unavailable", None
        if not client_key:
            return "authority_invalid", None
        with self._engine.connect() as connection:
            row = connection.execute(
                select(_IDEMPOTENCY_OPERATIONS).where(
                    _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
                )
            ).mappings().one_or_none()
        if row is None:
            return "authority_missing", None
        current = dict(row)
        if (
            self._blind_index_key is None
            or current["blind_index"]
            != blind_index(self._blind_index_key, client_key)
            or current["organisation_id"] != organisation_id
            or current["workspace_id"] != workspace_id
            or current["key_lineage_id"] != key_lineage_id
            or current["authenticated_key_id"] != authenticated_key_id
            or current["operation_class"] != operation_class
            or current["fingerprint"] != fingerprint
            or current["queue_fingerprint"] != fingerprint
            or current["queue_protocol_version"] != QUEUE_REPLAY_PROTOCOL_VERSION
            or current["queue_admission_class"] != "ordinary_completion"
        ):
            return "authority_conflict", current
        state = current["state"]
        if state == "RESERVED":
            return "claimable", current
        if state in {"UNKNOWN", "RECONCILIATION_REQUIRED", "INVOCATION_MAY_HAVE_STARTED",
                     "PROVIDER_ACCEPTED"}:
            return "reconciliation_required", current
        if state == "COMPLETED":
            return "completed", current
        if state == "CONFIRMED_FAILURE":
            return "confirmed_failure", current
        if state == "CANCELLED":
            return "cancelled", current
        if state == "EXECUTION_AUTHORIZED":
            return "execution_authorized", current
        if state == "IN_PROGRESS":
            return "in_progress", current
        if state == "EXPIRED":
            return "expired", current
        return "unresolved", current

    def queue_recovery_decision(
        self,
        *,
        queue_id: str,
        organisation_id: str,
        workspace_id: str,
        key_lineage_id: str,
        authenticated_key_id: str,
        operation_class: str,
        fingerprint: str,
        client_key: str,
        now: datetime | None = None,
    ) -> RecoveryDecision:
        """Return the safe recovery action for an exact durable queue operation."""
        status, row = self.queue_recovery_status(
            queue_id=queue_id,
            organisation_id=organisation_id,
            workspace_id=workspace_id,
            key_lineage_id=key_lineage_id,
            authenticated_key_id=authenticated_key_id,
            operation_class=operation_class,
            fingerprint=fingerprint,
            client_key=client_key,
        )
        if status in {
            "store_unavailable",
            "authority_invalid",
            "authority_missing",
            "authority_conflict",
        }:
            return RecoveryDecision(
                status=status,
                action="fail_closed",
                claimable=False,
                invocation_allowed=False,
                automatic_replay_allowed=False,
                owner_reconciliation_required=status == "authority_conflict",
                terminal=False,
                row=row,
            )
        moment = now or datetime.now(UTC)
        if status == "claimable":
            return RecoveryDecision(
                status=status,
                action="claim",
                claimable=True,
                invocation_allowed=False,
                automatic_replay_allowed=False,
                owner_reconciliation_required=False,
                terminal=False,
                row=row,
            )
        if status == "execution_authorized":
            lease_expires = row["lease_expires_at"] if row else None
            active = isinstance(lease_expires, datetime) and lease_expires > moment
            return RecoveryDecision(
                status=status,
                action="wait" if active else "recover_after_expiry",
                claimable=False,
                invocation_allowed=False,
                automatic_replay_allowed=False,
                owner_reconciliation_required=False,
                terminal=False,
                row=row,
            )
        if status == "in_progress":
            lease_expires = row["lease_expires_at"] if row else None
            active = isinstance(lease_expires, datetime) and lease_expires > moment
            return RecoveryDecision(
                status=status,
                action="wait" if active else "reconcile",
                claimable=False,
                invocation_allowed=False,
                automatic_replay_allowed=False,
                owner_reconciliation_required=not active,
                terminal=False,
                row=row,
            )
        if status == "reconciliation_required":
            return RecoveryDecision(
                status=status,
                action="reconcile",
                claimable=False,
                invocation_allowed=False,
                automatic_replay_allowed=False,
                owner_reconciliation_required=True,
                terminal=False,
                row=row,
            )
        if status == "completed":
            return RecoveryDecision(
                status=status,
                action="terminal_completed",
                claimable=False,
                invocation_allowed=False,
                automatic_replay_allowed=False,
                owner_reconciliation_required=False,
                terminal=True,
                row=row,
            )
        if status == "confirmed_failure":
            return RecoveryDecision(
                status=status,
                action="terminal_confirmed_failure",
                claimable=False,
                invocation_allowed=False,
                automatic_replay_allowed=False,
                owner_reconciliation_required=False,
                terminal=True,
                row=row,
            )
        if status == "cancelled":
            return RecoveryDecision(
                status=status,
                action="terminal_cancelled",
                claimable=False,
                invocation_allowed=False,
                automatic_replay_allowed=False,
                owner_reconciliation_required=False,
                terminal=True,
                row=row,
            )
        if status == "expired":
            return RecoveryDecision(
                status=status,
                action="terminal_expired",
                claimable=False,
                invocation_allowed=False,
                automatic_replay_allowed=False,
                owner_reconciliation_required=False,
                terminal=True,
                row=row,
            )
        return RecoveryDecision(
            status=status,
            action="reconcile",
            claimable=False,
            invocation_allowed=False,
            automatic_replay_allowed=False,
            owner_reconciliation_required=True,
            terminal=False,
            row=row,
        )

    def recover_execution_authorized(
        self,
        *,
        queue_id: str,
        organisation_id: str,
        workspace_id: str,
        key_lineage_id: str,
        authenticated_key_id: str,
        operation_class: str,
        fingerprint: str,
        client_key: str,
    ) -> tuple[str, dict[str, Any] | None]:
        """Recover EXECUTION_AUTHORIZED only after its lease expires.

        This state means a normal chat request was authorized but invocation
        was not marked started. A process crash there cannot prove provider
        execution, so an expired lease may be recovered to RESERVED with a
        new owner, lease and fencing generation. A live lease stays in_progress.
        """
        decision = self.queue_recovery_decision(
            queue_id=queue_id,
            organisation_id=organisation_id,
            workspace_id=workspace_id,
            key_lineage_id=key_lineage_id,
            authenticated_key_id=authenticated_key_id,
            operation_class=operation_class,
            fingerprint=fingerprint,
            client_key=client_key,
        )
        if decision.status != "execution_authorized":
            return decision.action, decision.row
        if decision.action == "wait":
            return "lease_active", decision.row
        now = datetime.now(UTC)
        owner = uuid.uuid4().hex
        lease_id = uuid.uuid4().hex
        lease_expires = now + timedelta(seconds=IDEMPOTENCY_LEASE_SECONDS)
        with self._engine.begin() as connection:
            current = connection.execute(
                select(_IDEMPOTENCY_OPERATIONS).where(
                    _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
                )
            ).mappings().one_or_none()
            if current is None:
                return "authority_missing", None
            row = dict(current)
            if row["state"] != "EXECUTION_AUTHORIZED":
                return "recovery_conflict", row
            result = connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.operation_id == row["operation_id"],
                        _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id,
                        _IDEMPOTENCY_OPERATIONS.c.organisation_id == organisation_id,
                        _IDEMPOTENCY_OPERATIONS.c.workspace_id == workspace_id,
                        _IDEMPOTENCY_OPERATIONS.c.key_lineage_id == key_lineage_id,
                        _IDEMPOTENCY_OPERATIONS.c.authenticated_key_id
                        == authenticated_key_id,
                        _IDEMPOTENCY_OPERATIONS.c.operation_class == operation_class,
                        _IDEMPOTENCY_OPERATIONS.c.fingerprint == fingerprint,
                        _IDEMPOTENCY_OPERATIONS.c.queue_fingerprint == fingerprint,
                        _IDEMPOTENCY_OPERATIONS.c.queue_protocol_version
                        == QUEUE_REPLAY_PROTOCOL_VERSION,
                        _IDEMPOTENCY_OPERATIONS.c.queue_admission_class
                        == "ordinary_completion",
                        _IDEMPOTENCY_OPERATIONS.c.state == "EXECUTION_AUTHORIZED",
                        _IDEMPOTENCY_OPERATIONS.c.lease_expires_at <= now,
                    )
                )
                .values(
                    state="RESERVED",
                    execution_phase="RESERVED",
                    reservation_owner=owner,
                    lease_id=lease_id,
                    lease_expires_at=lease_expires,
                    fencing_generation=int(row["fencing_generation"]) + 1,
                    updated_at=now,
                )
            )
            if result.rowcount != 1:
                return "recovery_conflict", row
            row.update(
                state="RESERVED",
                execution_phase="RESERVED",
                reservation_owner=owner,
                lease_id=lease_id,
                lease_expires_at=lease_expires,
                fencing_generation=int(row["fencing_generation"]) + 1,
                updated_at=now,
            )
            return "recovered", row

    def authorize_queue_invocation(
        self,
        *,
        queue_id: str,
        operation_id: str,
        owner: str,
        lease_id: str,
        generation: int,
        organisation_id: str,
        workspace_id: str,
        key_lineage_id: str,
        authenticated_key_id: str,
        operation_class: str,
        fingerprint: str,
    ) -> bool:
        """Final PG fence: exact queue/tenant/fingerprint claim to invocation."""
        if not self.ready():
            return False
        now = datetime.now(UTC)
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.operation_id == operation_id,
                        _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id,
                        _IDEMPOTENCY_OPERATIONS.c.organisation_id == organisation_id,
                        _IDEMPOTENCY_OPERATIONS.c.workspace_id == workspace_id,
                        _IDEMPOTENCY_OPERATIONS.c.key_lineage_id == key_lineage_id,
                        _IDEMPOTENCY_OPERATIONS.c.authenticated_key_id == authenticated_key_id,
                        _IDEMPOTENCY_OPERATIONS.c.operation_class == operation_class,
                        _IDEMPOTENCY_OPERATIONS.c.fingerprint == fingerprint,
                        _IDEMPOTENCY_OPERATIONS.c.queue_fingerprint == fingerprint,
                        _IDEMPOTENCY_OPERATIONS.c.queue_protocol_version
                        == QUEUE_REPLAY_PROTOCOL_VERSION,
                        _IDEMPOTENCY_OPERATIONS.c.queue_admission_class == "ordinary_completion",
                        _IDEMPOTENCY_OPERATIONS.c.reservation_owner == owner,
                        _IDEMPOTENCY_OPERATIONS.c.lease_id == lease_id,
                        _IDEMPOTENCY_OPERATIONS.c.fencing_generation == generation,
                        _IDEMPOTENCY_OPERATIONS.c.state == "RESERVED",
                        _IDEMPOTENCY_OPERATIONS.c.lease_expires_at > now,
                    )
                )
                .values(
                    state="INVOCATION_MAY_HAVE_STARTED",
                    execution_phase="INVOCATION_MAY_HAVE_STARTED",
                    updated_at=now,
                )
            )
            return result.rowcount == 1

    def authorize(self, operation_id: str, owner: str, lease_id: str, generation: int) -> bool:
        now = datetime.now(UTC)
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.operation_id == operation_id,
                        _IDEMPOTENCY_OPERATIONS.c.reservation_owner == owner,
                        _IDEMPOTENCY_OPERATIONS.c.lease_id == lease_id,
                        _IDEMPOTENCY_OPERATIONS.c.fencing_generation == generation,
                        _IDEMPOTENCY_OPERATIONS.c.state == "RESERVED",
                        _IDEMPOTENCY_OPERATIONS.c.lease_expires_at > now,
                    )
                )
                .values(
                    state="EXECUTION_AUTHORIZED",
                    execution_phase="EXECUTION_AUTHORIZED",
                    updated_at=now,
                )
            )
            return result.rowcount == 1

    def mark_invocation_started(
        self, operation_id: str, owner: str, lease_id: str, generation: int
    ) -> bool:
        now = datetime.now(UTC)
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.operation_id == operation_id,
                        _IDEMPOTENCY_OPERATIONS.c.reservation_owner == owner,
                        _IDEMPOTENCY_OPERATIONS.c.lease_id == lease_id,
                        _IDEMPOTENCY_OPERATIONS.c.fencing_generation == generation,
                        _IDEMPOTENCY_OPERATIONS.c.state == "EXECUTION_AUTHORIZED",
                    )
                )
                .values(
                    state="INVOCATION_MAY_HAVE_STARTED",
                    execution_phase="INVOCATION_MAY_HAVE_STARTED",
                    updated_at=now,
                )
            )
            return result.rowcount == 1

    def complete(
        self,
        operation_id: str,
        owner: str,
        lease_id: str,
        generation: int,
        *,
        body: dict[str, Any],
        deployment: str,
    ) -> bool:
        try:
            canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
            encoded = canonical.encode("utf-8")
        except (TypeError, ValueError):
            return False
        if len(encoded) > 1024 * 1024:
            now = datetime.now(UTC)
            with self._engine.begin() as connection:
                result = connection.execute(
                    update(_IDEMPOTENCY_OPERATIONS)
                    .where(
                        and_(
                            _IDEMPOTENCY_OPERATIONS.c.operation_id == operation_id,
                            _IDEMPOTENCY_OPERATIONS.c.reservation_owner == owner,
                            _IDEMPOTENCY_OPERATIONS.c.lease_id == lease_id,
                            _IDEMPOTENCY_OPERATIONS.c.fencing_generation == generation,
                            _IDEMPOTENCY_OPERATIONS.c.state.in_((
                                "INVOCATION_MAY_HAVE_STARTED",
                                "PROVIDER_ACCEPTED",
                            )),
                        )
                    )
                    .values(
                        state="COMPLETED",
                        execution_phase="COMPLETED",
                        replay_available=False,
                        response_body=None,
                        response_deployment=deployment,
                        completed_at=now,
                        updated_at=now,
                    )
                )
            return result.rowcount == 1
        now = datetime.now(UTC)
        response_fingerprint = hashlib.sha256(encoded).hexdigest()
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.operation_id == operation_id,
                        _IDEMPOTENCY_OPERATIONS.c.reservation_owner == owner,
                        _IDEMPOTENCY_OPERATIONS.c.lease_id == lease_id,
                        _IDEMPOTENCY_OPERATIONS.c.fencing_generation == generation,
                        _IDEMPOTENCY_OPERATIONS.c.state.in_((
                            "INVOCATION_MAY_HAVE_STARTED",
                            "PROVIDER_ACCEPTED",
                        )),
                    )
                )
                .values(
                    state="COMPLETED",
                    execution_phase="COMPLETED",
                    replay_available=True,
                    response_body=body,
                    response_deployment=deployment,
                    response_fingerprint=response_fingerprint,
                    completed_at=now,
                    replay_expires_at=now + timedelta(seconds=IDEMPOTENCY_COMPLETED_TTL_SECONDS),
                    updated_at=now,
                )
            )
            return result.rowcount == 1

    def mark_unknown(
        self, operation_id: str, owner: str, lease_id: str, generation: int
    ) -> bool:
        now = datetime.now(UTC)
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.operation_id == operation_id,
                        _IDEMPOTENCY_OPERATIONS.c.reservation_owner == owner,
                        _IDEMPOTENCY_OPERATIONS.c.lease_id == lease_id,
                        _IDEMPOTENCY_OPERATIONS.c.fencing_generation == generation,
                        _IDEMPOTENCY_OPERATIONS.c.state.in_((
                            "INVOCATION_MAY_HAVE_STARTED",
                            "PROVIDER_ACCEPTED",
                            "RESERVED",
                            "EXECUTION_AUTHORIZED",
                        )),
                    )
                )
                .values(
                    state="UNKNOWN",
                    execution_phase="OUTCOME_UNKNOWN",
                    updated_at=now,
                )
            )
            return result.rowcount == 1

    def mark_confirmed_failure(
        self, operation_id: str, owner: str, lease_id: str, generation: int
    ) -> bool:
        now = datetime.now(UTC)
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.operation_id == operation_id,
                        _IDEMPOTENCY_OPERATIONS.c.reservation_owner == owner,
                        _IDEMPOTENCY_OPERATIONS.c.lease_id == lease_id,
                        _IDEMPOTENCY_OPERATIONS.c.fencing_generation == generation,
                    )
                )
                .values(
                    state="CONFIRMED_FAILURE",
                    execution_phase="CONFIRMED_FAILURE",
                    updated_at=now,
                )
            )
            return result.rowcount == 1

    def release(
        self, operation_id: str, owner: str, lease_id: str, generation: int
    ) -> bool:
        now = datetime.now(UTC)
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(
                    and_(
                        _IDEMPOTENCY_OPERATIONS.c.operation_id == operation_id,
                        _IDEMPOTENCY_OPERATIONS.c.reservation_owner == owner,
                        _IDEMPOTENCY_OPERATIONS.c.lease_id == lease_id,
                        _IDEMPOTENCY_OPERATIONS.c.fencing_generation == generation,
                        _IDEMPOTENCY_OPERATIONS.c.state.in_((
                            "RESERVED",
                            "EXECUTION_AUTHORIZED",
                        )),
                    )
                )
                .values(
                    state="CANCELLED",
                    execution_phase="CANCELLED_NO_EXTERNAL_EXECUTION",
                    updated_at=now,
                )
            )
            return result.rowcount == 1
