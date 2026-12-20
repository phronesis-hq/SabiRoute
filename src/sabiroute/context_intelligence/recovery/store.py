"""Recovery store interface, shared lifecycle, and in-memory dev backend
(spec §6.5, §9 SCIE-05).

The recovery store is where original content lives when a reversible-lossy
optimizer replaces it with a summary. Rules enforced at this boundary:

* Opaque, unguessable references (``rec_`` + 192 random bits); never
  sequential, never carrying tenant or content.
* Tenant-scoped retrieval: a reference presented by another tenant is
  denied and recorded as ``ACCESS_DENIED``; the object is untouched.
* Encryption at rest: ciphertext is bound to reference + tenant + sha256 via
  AEAD associated data, and the decrypted bytes are re-hashed before return.
* Bounded lifetime: per-object TTL clamped to ``max_ttl_seconds``; expired
  objects are rejected on read and removed by the deletion pass.
* Bounded capacity: global entry/byte caps plus per-tenant entry/byte quotas
  (default: a quarter of the global bound) so one tenant cannot exhaust
  storage and deny another tenant's first store operation.
* Audit: lifecycle events recorded with digests only — never content.

Backends:

* ``LocalRecoveryStore`` — in-memory; dev and tests only. Configuration
  resolution never selects it.
* ``FileRecoveryStore`` (``file_store.py``) — the configured ``local``
  backend: encrypted objects on the local filesystem, strict permissions.
* ``PostgresRecoveryStore`` (``postgres_store.py``) — durable production
  backend over the existing SQLAlchemy engine (no new dependency).
* ``RedisRecoveryStore`` (``redis_store.py``) — backend over the existing
  ``redis`` dependency; the Redis server must have persistence enabled.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, ClassVar, Protocol, runtime_checkable

from .audit import (
    ACCESS_DENIED,
    CORRUPT,
    DELETED,
    EXPIRED,
    PURGED,
    RETRIEVED,
    STORAGE_FAILED,
    STORED,
    RecoveryAuditLog,
    RecoveryAuditSink,
)
from .crypto import RecoveryCipher
from .errors import (
    RecoveryCorrupt,
    RecoveryExpired,
    RecoveryNotFound,
    RecoveryObjectTooLarge,
    RecoveryStorageError,
    RecoveryTenantMismatch,
    RecoveryTenantQuotaExceeded,
)

#: Default object limit matches ``budgets.max_recovery_object_bytes`` (32 MiB).
MAX_OBJECT_BYTES = 33_554_432
#: Default global byte bound (8 GiB) unless configured.
DEFAULT_MAX_BYTES = 8 * 1024 * 1024 * 1024
#: Default global entry bound unless configured.
DEFAULT_MAX_ENTRIES = 1000
#: A tenant gets this share of the global bound when no explicit per-tenant
#: quota is configured.
TENANT_SHARE = 4


@dataclass(frozen=True, slots=True)
class RecoveryRef:
    """What a lossy transform embeds in place of the content."""

    reference: str
    sha256: str
    expires_at: float
    optimizer: str
    optimizer_version: str
    compatibility_version: str
    content_bytes: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "reference": self.reference,
            "sha256": self.sha256,
            "expires_at": self.expires_at,
            "optimizer": self.optimizer,
            "optimizer_version": self.optimizer_version,
            "compatibility_version": self.compatibility_version,
            "content_bytes": self.content_bytes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RecoveryRef:
        return cls(
            reference=str(data["reference"]),
            sha256=str(data["sha256"]),
            expires_at=float(data["expires_at"]),
            optimizer=str(data["optimizer"]),
            optimizer_version=str(data["optimizer_version"]),
            compatibility_version=str(data["compatibility_version"]),
            content_bytes=int(data["content_bytes"]),
        )


@dataclass(frozen=True, slots=True)
class StoredObject:
    """A retrieved, hash-verified original.

    ``content`` is the original text. ``as_telemetry`` exists so callers can
    log about it without touching the content field.
    """

    ref: RecoveryRef
    tenant_id: str
    content: str

    def as_telemetry(self) -> dict[str, Any]:
        """Metadata only — never includes ``content``."""

        return {
            "reference": self.ref.reference,
            "tenant_id": self.tenant_id,
            "sha256": self.ref.sha256,
            "content_bytes": self.ref.content_bytes,
            "optimizer": self.ref.optimizer,
            "optimizer_version": self.ref.optimizer_version,
            "compatibility_version": self.ref.compatibility_version,
            "expires_at": self.ref.expires_at,
        }


@runtime_checkable
class RecoveryStore(Protocol):
    """The backend-agnostic recovery store interface."""

    def put(
        self,
        tenant_id: str,
        content: str,
        *,
        optimizer: str,
        optimizer_version: str,
        compatibility_version: str,
        ttl_seconds: int | None = None,
        now: float | None = None,
    ) -> RecoveryRef: ...

    def get(self, tenant_id: str, reference: str) -> StoredObject: ...

    def delete(
        self, tenant_id: str, reference: str, *, now: float | None = None
    ) -> bool: ...

    def purge_expired(self, now: float | None = None) -> int: ...

    def stats(self, now: float | None = None) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class StoredRow:
    """One persisted recovery object, as stored by a backend."""

    tenant_id: str
    ref: RecoveryRef
    ciphertext: bytes


def _new_reference() -> str:
    return "rec_" + secrets.token_urlsafe(24)


def _reject_tenant(tenant_id: Any) -> str:
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise ValueError("tenant_id must be a non-empty string")
    return tenant_id.strip()


def _positive_int(name: str, value: Any, *, allow_none: bool = False) -> int | None:
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _aad(reference: str, tenant_id: str, sha256: str) -> bytes:
    """Associated data binding ciphertext to reference, tenant and hash."""

    return b"sabiroute-recovery\x00" + b"\x00".join(
        (reference.encode("utf-8"), tenant_id.encode("utf-8"), sha256.encode("ascii"))
    )


class PutRejected(Exception):
    """Internal: quota/capacity rejection carrying its audit reason."""

    def __init__(self, reason: str, error: Exception) -> None:
        super().__init__(reason)
        self.reason = reason
        self.error = error


_LIMIT_MESSAGES: dict[str, tuple[type[Exception], str]] = {
    "store_full": (RecoveryStorageError, "recovery store is full"),
    "tenant_quota_entries": (
        RecoveryTenantQuotaExceeded,
        "tenant recovery storage quota (entries) exceeded",
    ),
    "tenant_quota_bytes": (
        RecoveryTenantQuotaExceeded,
        "tenant recovery storage quota (bytes) exceeded",
    ),
    "store_bytes_full": (
        RecoveryStorageError,
        "recovery store byte capacity exceeded",
    ),
}


def limit_error(reason: str) -> Exception:
    """Build the public error for a limit rejection ``reason``."""

    error_type, message = _LIMIT_MESSAGES[reason]
    return error_type(message)


class RecoveryStoreBase:
    """Shared lifecycle for every recovery backend.

    Subclasses provide six small storage primitives and set
    ``backend_name``. All lifecycle rules (references, TTL, quotas,
    encryption, hash verification, audit, fail-closed error mapping) live
    here so every backend behaves identically.
    """

    backend_name: ClassVar[str] = "base"

    def __init__(
        self,
        cipher: RecoveryCipher,
        *,
        default_ttl_seconds: int = 86_400,
        max_ttl_seconds: int = 604_800,
        max_object_bytes: int = MAX_OBJECT_BYTES,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_tenant_entries: int | None = None,
        max_tenant_bytes: int | None = None,
        clock: Callable[[], float] | None = None,
        audit: RecoveryAuditSink | None = None,
        reference_factory: Callable[[], str] | None = None,
    ) -> None:
        self._cipher = cipher
        self._default_ttl = int(_positive_int("default_ttl_seconds", default_ttl_seconds) or 0)
        self._max_ttl = int(_positive_int("max_ttl_seconds", max_ttl_seconds) or 0)
        if self._default_ttl > self._max_ttl:
            raise ValueError(
                "recovery.default_ttl_seconds must not exceed max_ttl_seconds"
            )
        self._max_object_bytes = int(
            _positive_int("max_object_bytes", max_object_bytes) or 0
        )
        self._max_entries = int(_positive_int("max_entries", max_entries) or 0)
        self._max_bytes = int(_positive_int("max_bytes", max_bytes) or 0)
        tenant_entries = _positive_int(
            "max_tenant_entries", max_tenant_entries, allow_none=True
        )
        tenant_bytes = _positive_int(
            "max_tenant_bytes", max_tenant_bytes, allow_none=True
        )
        self._max_tenant_entries = (
            max(1, self._max_entries // TENANT_SHARE)
            if tenant_entries is None
            else int(tenant_entries)
        )
        self._max_tenant_bytes = (
            max(1, self._max_bytes // TENANT_SHARE)
            if tenant_bytes is None
            else int(tenant_bytes)
        )
        self._clock = clock or time.time
        self._audit = (
            audit if audit is not None else RecoveryAuditLog(clock=self._clock)
        )
        self._reference_factory = reference_factory or _new_reference
        self._lock = threading.RLock()

    # --- storage primitives (implemented by each backend) -----------------

    def _insert(self, row: StoredRow) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def _fetch(self, reference: str) -> StoredRow | None:  # pragma: no cover
        raise NotImplementedError

    def _remove(self, reference: str) -> bool:  # pragma: no cover - abstract
        raise NotImplementedError

    def _rows(self) -> list[StoredRow]:  # pragma: no cover - abstract
        raise NotImplementedError

    def _remove_many(self, references: Sequence[str]) -> int:
        removed = 0
        for reference in references:
            if self._remove(reference):
                removed += 1
        return removed

    # --- shared lifecycle ---------------------------------------------------

    @property
    def audit(self) -> RecoveryAuditSink:
        return self._audit

    def _now(self, now: float | None) -> float:
        return self._clock() if now is None else now

    def _effective_ttl(self, ttl_seconds: int | None) -> int:
        ttl = self._default_ttl if ttl_seconds is None else ttl_seconds
        if isinstance(ttl, bool) or not isinstance(ttl, int) or ttl <= 0:
            raise ValueError("ttl_seconds must be a positive integer")
        return min(ttl, self._max_ttl)

    def put(
        self,
        tenant_id: str,
        content: str,
        *,
        optimizer: str,
        optimizer_version: str,
        compatibility_version: str,
        ttl_seconds: int | None = None,
        now: float | None = None,
    ) -> RecoveryRef:
        tenant = _reject_tenant(tenant_id)
        if not isinstance(content, str):
            raise TypeError("recovery content must be text")
        moment = self._now(now)
        ttl = self._effective_ttl(ttl_seconds)
        encoded = content.encode("utf-8")
        if len(encoded) > self._max_object_bytes:
            self._audit.record(
                STORED,
                tenant_id=tenant,
                outcome="rejected",
                reason="object_too_large",
                content_bytes=len(encoded),
                now=moment,
            )
            raise RecoveryObjectTooLarge(
                f"recovery object is {len(encoded)} bytes; limit is "
                f"{self._max_object_bytes}"
            )
        digest = hashlib.sha256(encoded).hexdigest()
        reference = self._reference_factory()
        aad = _aad(reference, tenant, digest)
        try:
            ciphertext = self._cipher.encrypt(encoded, aad=aad)
        except Exception as exc:  # noqa: BLE001 - storage boundary fails closed
            self._audit.record(
                STORAGE_FAILED,
                tenant_id=tenant,
                outcome="error",
                reference=reference,
                object_sha256=digest,
                content_bytes=len(encoded),
                reason=type(exc).__name__,
                now=moment,
            )
            raise RecoveryStorageError(
                "recovery store could not encrypt the object"
            ) from exc
        ref = RecoveryRef(
            reference=reference,
            sha256=digest,
            expires_at=moment + ttl,
            optimizer=optimizer,
            optimizer_version=optimizer_version,
            compatibility_version=compatibility_version,
            content_bytes=len(encoded),
        )
        row = StoredRow(tenant_id=tenant, ref=ref, ciphertext=ciphertext)
        try:
            self._store_row(
                row,
                moment,
                tenant=tenant,
                reference=reference,
                digest=digest,
                size=len(encoded),
            )
        except PutRejected as rejected:
            self._reject_put(
                tenant, reference, digest, len(encoded), rejected.reason, moment
            )
            raise rejected.error from None
        except (RecoveryStorageError, RecoveryTenantQuotaExceeded):
            raise
        except Exception as exc:  # noqa: BLE001 - storage boundary fails closed
            self._audit.record(
                STORAGE_FAILED,
                tenant_id=tenant,
                outcome="error",
                reference=reference,
                object_sha256=digest,
                content_bytes=len(encoded),
                reason=type(exc).__name__,
                now=moment,
            )
            raise RecoveryStorageError(
                "recovery store could not persist the object"
            ) from exc
        try:
            self._audit.record(
                STORED,
                tenant_id=tenant,
                outcome="ok",
                reference=reference,
                object_sha256=digest,
                content_bytes=len(encoded),
                now=moment,
            )
        except Exception as exc:  # noqa: BLE001 - durable audit fails closed
            raise RecoveryStorageError(
                "recovery store could not record the audit event"
            ) from exc
        return ref

    # --- quota-checked insertion (overridable for cross-instance safety) ---

    def _check_limits(
        self, rows: Sequence[StoredRow], *, tenant: str, size: int
    ) -> str | None:
        """Return the rejection reason of the first breached limit, if any."""

        if len(rows) >= self._max_entries:
            return "store_full"
        tenant_rows = [item for item in rows if item.tenant_id == tenant]
        if len(tenant_rows) >= self._max_tenant_entries:
            return "tenant_quota_entries"
        tenant_bytes = sum(item.ref.content_bytes for item in tenant_rows)
        if tenant_bytes + size > self._max_tenant_bytes:
            return "tenant_quota_bytes"
        total_bytes = sum(item.ref.content_bytes for item in rows)
        if total_bytes + size > self._max_bytes:
            return "store_bytes_full"
        return None

    def _store_row(
        self,
        row: StoredRow,
        moment: float,
        *,
        tenant: str,
        reference: str,
        digest: str,
        size: int,
    ) -> None:
        """Purge, enforce quotas and insert under the instance lock.

        Persistent backends override this to hold a backend-level lock across
        the check-and-insert so quotas also hold across instances/workers.
        """

        del reference, digest
        with self._lock:
            self._purge_locked(moment)
            reason = self._check_limits(self._rows(), tenant=tenant, size=size)
            if reason is not None:
                raise PutRejected(reason, limit_error(reason))
            self._insert(row)

    def _reject_put(
        self,
        tenant: str,
        reference: str,
        digest: str,
        size: int,
        reason: str,
        moment: float,
    ) -> None:
        self._audit.record(
            STORED,
            tenant_id=tenant,
            outcome="rejected",
            reference=reference,
            object_sha256=digest,
            content_bytes=size,
            reason=reason,
            now=moment,
        )

    def get(self, tenant_id: str, reference: str) -> StoredObject:
        tenant = _reject_tenant(tenant_id)
        moment = self._now(None)
        with self._lock:
            try:
                row = self._fetch(reference)
            except Exception as exc:  # noqa: BLE001 - storage boundary fails closed
                self._audit.record(
                    STORAGE_FAILED,
                    tenant_id=tenant,
                    outcome="error",
                    reference=reference,
                    reason=type(exc).__name__,
                    now=moment,
                )
                raise RecoveryStorageError(
                    "recovery store could not read the object"
                ) from exc
            if row is None:
                self._audit.record(
                    ACCESS_DENIED,
                    tenant_id=tenant,
                    outcome="denied",
                    reference=reference,
                    reason="not_found",
                    now=moment,
                )
                raise RecoveryNotFound("no recovery object for this reference")
            if row.tenant_id != tenant:
                self._audit.record(
                    ACCESS_DENIED,
                    tenant_id=tenant,
                    outcome="denied",
                    reference=reference,
                    reason="tenant_mismatch",
                    now=moment,
                )
                raise RecoveryTenantMismatch(
                    "recovery reference belongs to a different tenant"
                )
            ref = row.ref
            if moment >= ref.expires_at:
                self._remove(reference)
                self._audit.record(
                    EXPIRED,
                    tenant_id=tenant,
                    outcome="expired",
                    reference=reference,
                    object_sha256=ref.sha256,
                    now=moment,
                )
                raise RecoveryExpired("recovery reference has expired")
            aad = _aad(reference, tenant, ref.sha256)
            try:
                plaintext = self._cipher.decrypt(row.ciphertext, aad=aad)
            except Exception as exc:  # noqa: BLE001 - storage boundary fails closed
                self._audit.record(
                    CORRUPT,
                    tenant_id=tenant,
                    outcome="corrupt",
                    reference=reference,
                    object_sha256=ref.sha256,
                    reason=type(exc).__name__,
                    now=moment,
                )
                raise RecoveryCorrupt(
                    "recovery object could not be decrypted"
                ) from exc
            if hashlib.sha256(plaintext).hexdigest() != ref.sha256:
                self._audit.record(
                    CORRUPT,
                    tenant_id=tenant,
                    outcome="corrupt",
                    reference=reference,
                    object_sha256=ref.sha256,
                    now=moment,
                )
                raise RecoveryCorrupt("recovery object failed hash verification")
            self._audit.record(
                RETRIEVED,
                tenant_id=tenant,
                outcome="ok",
                reference=reference,
                object_sha256=ref.sha256,
                content_bytes=ref.content_bytes,
                now=moment,
            )
            return StoredObject(
                ref=ref, tenant_id=tenant, content=plaintext.decode("utf-8")
            )

    def delete(
        self, tenant_id: str, reference: str, *, now: float | None = None
    ) -> bool:
        tenant = _reject_tenant(tenant_id)
        moment = self._now(now)
        with self._lock:
            try:
                row = self._fetch(reference)
            except Exception as exc:  # noqa: BLE001 - storage boundary fails closed
                raise RecoveryStorageError(
                    "recovery store could not read the object"
                ) from exc
            if row is None:
                return False
            if row.tenant_id != tenant:
                self._audit.record(
                    ACCESS_DENIED,
                    tenant_id=tenant,
                    outcome="denied",
                    reference=reference,
                    reason="tenant_mismatch",
                    now=moment,
                )
                raise RecoveryTenantMismatch(
                    "recovery reference belongs to a different tenant"
                )
            try:
                self._remove(reference)
            except Exception as exc:  # noqa: BLE001 - storage boundary fails closed
                self._audit.record(
                    STORAGE_FAILED,
                    tenant_id=tenant,
                    outcome="error",
                    reference=reference,
                    reason=type(exc).__name__,
                    now=moment,
                )
                raise RecoveryStorageError(
                    "recovery store could not delete the object"
                ) from exc
            self._audit.record(
                DELETED,
                tenant_id=tenant,
                outcome="ok",
                reference=reference,
                object_sha256=row.ref.sha256,
                now=moment,
            )
            return True

    def _purge_locked(self, moment: float) -> int:
        expired = [row.ref.reference for row in self._rows() if moment >= row.ref.expires_at]
        if not expired:
            return 0
        return self._remove_many(expired)

    def purge_expired(self, now: float | None = None) -> int:
        """Deletion pass: remove every expired object. Returns how many."""

        moment = self._now(now)
        with self._lock:
            try:
                removed = self._purge_locked(moment)
            except Exception as exc:  # noqa: BLE001 - storage boundary fails closed
                raise RecoveryStorageError(
                    "recovery store could not run the deletion pass"
                ) from exc
            if removed:
                self._audit.record(
                    PURGED,
                    tenant_id="*",
                    outcome="ok",
                    reason=f"removed={removed}",
                    now=moment,
                )
            return removed

    def stats(self, now: float | None = None) -> dict[str, Any]:
        """Counts only — never content or references."""

        moment = self._now(now)
        with self._lock:
            try:
                rows = self._rows()
            except Exception as exc:  # noqa: BLE001 - storage boundary fails closed
                raise RecoveryStorageError(
                    "recovery store could not compute stats"
                ) from exc
            live = [row.ref for row in rows if moment < row.ref.expires_at]
            return {
                "backend": self.backend_name,
                "cipher": self._cipher.name,
                "entries": len(rows),
                "live": len(live),
                "expired_pending": len(rows) - len(live),
                "bytes_live": sum(ref.content_bytes for ref in live),
                "default_ttl_seconds": self._default_ttl,
                "max_ttl_seconds": self._max_ttl,
                "max_object_bytes": self._max_object_bytes,
                "max_entries": self._max_entries,
                "max_bytes": self._max_bytes,
                "max_tenant_entries": self._max_tenant_entries,
                "max_tenant_bytes": self._max_tenant_bytes,
            }


class LocalRecoveryStore(RecoveryStoreBase):
    """In-memory recovery store. Dev and tests only.

    Production configuration never resolves to this class: the configured
    ``local`` backend is ``FileRecoveryStore`` (encrypted files on disk) and
    the durable production backend is ``PostgresRecoveryStore``.
    """

    backend_name = "local"

    def __init__(self, cipher: RecoveryCipher, **kwargs: Any) -> None:
        super().__init__(cipher, **kwargs)
        self._objects: dict[str, StoredRow] = {}

    def _insert(self, row: StoredRow) -> None:
        self._objects[row.ref.reference] = row

    def _fetch(self, reference: str) -> StoredRow | None:
        return self._objects.get(reference)

    def _remove(self, reference: str) -> bool:
        return self._objects.pop(reference, None) is not None

    def _rows(self) -> list[StoredRow]:
        return list(self._objects.values())


def deletion_pass(store: RecoveryStore, now: float | None = None) -> int:
    """The deletion-worker interface: one TTL sweep, returns objects removed."""

    return store.purge_expired(now=now)
