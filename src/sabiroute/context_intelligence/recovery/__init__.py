"""SCIE-05 compress-cache-retrieve and recovery infrastructure (phase 68).

The recovery store holds the original content whenever a reversible-lossy
optimizer (phase 67's ``DiffCompactor``) replaces it with a summary:

* :class:`LocalRecoveryStore` — the local development backend implementing the
  :class:`RecoveryStore` interface (TTL, tenant isolation, hash verification,
  encryption at rest, audit events, purge/deletion pass).
* :mod:`crypto` — AES-256-GCM via ``cryptography`` when importable, else a
  stdlib HMAC-SHA256 CTR + MAC fallback; key from environment, fail closed.
* :func:`run_with_recovery` — the only supported way to run a lossy
  optimizer: store first, fail to original on any store failure.
* :mod:`api` — admin-authenticated recovery routes.
"""

from __future__ import annotations

from .api import router as recovery_router
from .audit import (
    ACCESS_DENIED,
    ALL_EVENTS,
    CORRUPT,
    DELETED,
    EXPIRED,
    PURGED,
    RETRIEVED,
    STORAGE_FAILED,
    STORED,
    FileRecoveryAuditSink,
    PostgresRecoveryAuditSink,
    RecoveryAuditEvent,
    RecoveryAuditLog,
    RecoveryAuditSink,
    RedisRecoveryAuditSink,
    reference_digest,
)
from .crypto import (
    KEY_ENV,
    AesGcmCipher,
    HmacCtrCipher,
    RecoveryCipher,
    RecoveryCipherRing,
    cipher_for_key,
    cipher_from_env,
    load_recovery_key,
    parse_key,
)
from .errors import (
    RecoveryBackendUnavailable,
    RecoveryCorrupt,
    RecoveryDisabled,
    RecoveryExpired,
    RecoveryKeyMissing,
    RecoveryNotFound,
    RecoveryObjectTooLarge,
    RecoveryStorageError,
    RecoveryStoreError,
    RecoveryTenantMismatch,
    RecoveryTenantQuotaExceeded,
)
from .factory import build_recovery_store, local_directory
from .file_store import FileRecoveryStore
from .lossy import RECOVERY_METADATA_KEY, lossy_is_blocked, run_with_recovery
from .postgres_store import PostgresRecoveryStore
from .redis_store import RedisRecoveryStore
from .store import (
    MAX_OBJECT_BYTES,
    LocalRecoveryStore,
    RecoveryRef,
    RecoveryStore,
    RecoveryStoreBase,
    StoredObject,
    deletion_pass,
)

__all__ = [
    "local_directory",
    "build_recovery_store",
    "RecoveryTenantQuotaExceeded",
    "RecoveryStoreBase",
    "RecoveryBackendUnavailable",
    "RedisRecoveryStore",
    "PostgresRecoveryStore",
    "FileRecoveryStore",
    "ACCESS_DENIED",
    "ALL_EVENTS",
    "CORRUPT",
    "DELETED",
    "EXPIRED",
    "KEY_ENV",
    "MAX_OBJECT_BYTES",
    "PURGED",
    "RECOVERY_METADATA_KEY",
    "RETRIEVED",
    "STORAGE_FAILED",
    "STORED",
    "AesGcmCipher",
    "HmacCtrCipher",
    "LocalRecoveryStore",
    "RecoveryAuditEvent",
    "RecoveryAuditLog",
    "RecoveryAuditSink",
    "FileRecoveryAuditSink",
    "PostgresRecoveryAuditSink",
    "RedisRecoveryAuditSink",
    "RecoveryCipherRing",
    "RecoveryCipher",
    "RecoveryCorrupt",
    "RecoveryDisabled",
    "RecoveryExpired",
    "RecoveryKeyMissing",
    "RecoveryNotFound",
    "RecoveryObjectTooLarge",
    "RecoveryRef",
    "RecoveryStorageError",
    "RecoveryStore",
    "RecoveryStoreError",
    "RecoveryTenantMismatch",
    "StoredObject",
    "cipher_for_key",
    "cipher_from_env",
    "deletion_pass",
    "load_recovery_key",
    "lossy_is_blocked",
    "parse_key",
    "recovery_router",
    "reference_digest",
    "run_with_recovery",
]
