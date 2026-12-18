"""Recovery store interface + local backend (spec §6.5, §9 SCIE-05).

The recovery store is where original content lives when a reversible-lossy
optimizer replaces it with a summary. Rules enforced at this boundary:

* **Tenant isolation.** Every read/write is scoped by ``tenant_id``; a
  reference from another tenant is rejected with
  :class:`RecoveryTenantMismatch` and audited as ``recovery_access_denied``.
* **TTL.** A reference expires at ``stored_at + ttl``; an expired reference
  cannot be used (:class:`RecoveryExpired`) and is discarded on sight.
* **Integrity.** Retrieval decrypts and re-hashes; a hash or authentication
  mismatch is :class:`RecoveryCorrupt`, never a silent wrong answer.
* **Encryption at rest.** Ciphertext is bound to reference and tenant through
  associated data. No plaintext is held beyond the call.
* **Audit.** Every operation records an event without content.

The local backend is in-memory and process-local: the §6.5 "initial
backend" for development. Redis/Postgres/object-storage backends implement
the same :class:`RecoveryStore` interface; none is instantiated by this
phase (no new dependency, no production wiring until phase 77).
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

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
)
from .crypto import RecoveryCipher
from .errors import (
    RecoveryCorrupt,
    RecoveryExpired,
    RecoveryNotFound,
    RecoveryObjectTooLarge,
    RecoveryStorageError,
    RecoveryTenantMismatch,
)

#: Default object limit matches ``budgets.max_recovery_object_bytes`` (32 MiB).
MAX_OBJECT_BYTES = 33_554_432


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

    def get(
        self, tenant_id: str, reference: str, *, now: float | None = None
    ) -> StoredObject: ...

    def delete(self, tenant_id: str, reference: str, *, now: float | None = None) -> bool: ...

    def purge_expired(self, now: float | None = None) -> int: ...

    def stats(self, now: float | None = None) -> dict[str, Any]: ...


def _reject_tenant(tenant_id: Any) -> str:
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise ValueError("tenant_id must be a non-empty string")
    return tenant_id.strip()


def _aad(reference: str, tenant_id: str, sha256: str) -> bytes:
    return b"sabiroute-recovery\x00" + b"\x00".join(
        part.encode("utf-8") for part in (reference, tenant_id, sha256)
    )


class LocalRecoveryStore:
    """Process-local recovery store. Thread-safe, bounded, TTL-enforcing."""

    def __init__(
        self,
        cipher: RecoveryCipher,
        *,
        audit: RecoveryAuditLog | None = None,
        default_ttl_seconds: int = 86_400,
        max_ttl_seconds: int = 604_800,
        max_object_bytes: int = MAX_OBJECT_BYTES,
        max_entries: int = 10_000,
        clock: Callable[[], float] | None = None,
        reference_factory: Callable[[], str] | None = None,
    ) -> None:
        if default_ttl_seconds <= 0 or max_ttl_seconds <= 0:
            raise ValueError("recovery TTLs must be positive")
        if default_ttl_seconds > max_ttl_seconds:
            raise ValueError("default_ttl_seconds must not exceed max_ttl_seconds")
        if max_object_bytes <= 0 or max_entries <= 0:
            raise ValueError("recovery limits must be positive")
        self._cipher = cipher
        self._audit = audit or RecoveryAuditLog()
        self._default_ttl = default_ttl_seconds
        self._max_ttl = max_ttl_seconds
        self._max_object_bytes = max_object_bytes
        self._max_entries = max_entries
        self._clock = clock or time.time
        self._reference_factory = reference_factory or self._new_reference
        # reference -> (tenant_id, ref, ciphertext)
        self._objects: dict[str, tuple[str, RecoveryRef, bytes]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _new_reference() -> str:
        # Opaque, unguessable; carries no tenant or content information.
        return "rec_" + secrets.token_urlsafe(24)

    @property
    def audit(self) -> RecoveryAuditLog:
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
            raise RecoveryStorageError("recovery store could not encrypt the object") from exc
        ref = RecoveryRef(
            reference=reference,
            sha256=digest,
            expires_at=moment + ttl,
            optimizer=optimizer,
            optimizer_version=optimizer_version,
            compatibility_version=compatibility_version,
            content_bytes=len(encoded),
        )
        with self._lock:
            self._purge_locked(moment)
            if len(self._objects) >= self._max_entries:
                self._audit.record(
                    STORED,
                    tenant_id=tenant,
                    outcome="rejected",
                    reference=reference,
                    object_sha256=digest,
                    content_bytes=len(encoded),
                    reason="store_full",
                    now=moment,
                )
                raise RecoveryStorageError("recovery store is full")
            self._objects[reference] = (tenant, ref, ciphertext)
        self._audit.record(
            STORED,
            tenant_id=tenant,
            outcome="ok",
            reference=reference,
            object_sha256=digest,
            content_bytes=len(encoded),
            now=moment,
        )
        return ref

    def get(
        self, tenant_id: str, reference: str, *, now: float | None = None
    ) -> StoredObject:
        tenant = _reject_tenant(tenant_id)
        moment = self._now(now)
        with self._lock:
            entry = self._objects.get(reference)
            if entry is None:
                self._audit.record(
                    ACCESS_DENIED,
                    tenant_id=tenant,
                    outcome="not_found",
                    reference=reference,
                    reason="unknown_reference",
                    now=moment,
                )
                raise RecoveryNotFound("no recovery object for this reference")
            owner, ref, ciphertext = entry
            if owner != tenant:
                # Tenant boundary: reject and audit; the object is untouched.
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
            if moment >= ref.expires_at:
                del self._objects[reference]
                expired = True
            else:
                expired = False
        if expired:
            self._audit.record(
                EXPIRED,
                tenant_id=tenant,
                outcome="expired",
                reference=reference,
                object_sha256=ref.sha256,
                content_bytes=ref.content_bytes,
                now=moment,
            )
            raise RecoveryExpired("recovery reference has expired")
        aad = _aad(reference, owner, ref.sha256)
        try:
            plaintext = self._cipher.decrypt(ciphertext, aad=aad)
        except RecoveryCorrupt:
            self._audit.record(
                CORRUPT,
                tenant_id=tenant,
                outcome="corrupt",
                reference=reference,
                object_sha256=ref.sha256,
                now=moment,
            )
            raise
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
            raise RecoveryCorrupt("recovery object could not be decrypted") from exc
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
            entry = self._objects.get(reference)
            if entry is None:
                return False
            owner = entry[0]
            if owner != tenant:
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
            del self._objects[reference]
        self._audit.record(
            DELETED,
            tenant_id=tenant,
            outcome="ok",
            reference=reference,
            object_sha256=entry[1].sha256,
            now=moment,
        )
        return True

    def _purge_locked(self, moment: float) -> int:
        expired = [
            reference
            for reference, (_owner, ref, _ciphertext) in self._objects.items()
            if moment >= ref.expires_at
        ]
        for reference in expired:
            del self._objects[reference]
        return len(expired)

    def purge_expired(self, now: float | None = None) -> int:
        """Deletion pass: remove every expired object. Returns how many."""

        moment = self._now(now)
        with self._lock:
            removed = self._purge_locked(moment)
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
            entries = list(self._objects.values())
        live = [ref for _owner, ref, _ciphertext in entries if moment < ref.expires_at]
        return {
            "backend": "local",
            "cipher": self._cipher.name,
            "entries": len(entries),
            "live": len(live),
            "expired_pending": len(entries) - len(live),
            "bytes_live": sum(ref.content_bytes for ref in live),
            "default_ttl_seconds": self._default_ttl,
            "max_ttl_seconds": self._max_ttl,
            "max_object_bytes": self._max_object_bytes,
            "max_entries": self._max_entries,
        }


def deletion_pass(store: RecoveryStore, now: float | None = None) -> int:
    """The deletion-worker interface: one TTL sweep, returns objects removed."""

    return store.purge_expired(now=now)
