"""SCIE-05 recovery-store error types (spec §9 SCIE-05).

All derive from :class:`~sabiroute.context_intelligence.errors.RecoveryUnavailable`
so a caller that only knows the SCIE error base still treats every recovery
failure as "the lossy transform must not run". ``RecoveryStoreError`` is the
common base for every failure raised by the store itself; messages never
embed content, references, or secrets.
"""

from __future__ import annotations

from ..errors import RecoveryUnavailable

CODE_RECOVERY_DISABLED = "scie_recovery_disabled"
CODE_RECOVERY_NOT_FOUND = "scie_recovery_not_found"
CODE_RECOVERY_EXPIRED = "scie_recovery_expired"
CODE_RECOVERY_TENANT_MISMATCH = "scie_recovery_tenant_mismatch"
CODE_RECOVERY_CORRUPT = "scie_recovery_corrupt"
CODE_RECOVERY_STORAGE_ERROR = "scie_recovery_storage_error"
CODE_RECOVERY_OBJECT_TOO_LARGE = "scie_recovery_object_too_large"
CODE_RECOVERY_KEY_MISSING = "scie_recovery_key_missing"
CODE_RECOVERY_BACKEND_UNAVAILABLE = "scie_recovery_backend_unavailable"
CODE_RECOVERY_TENANT_QUOTA = "scie_recovery_tenant_quota"


class RecoveryDisabled(RecoveryUnavailable):
    """Recovery is disabled and the transform is not proven lossless."""

    code = CODE_RECOVERY_DISABLED


class RecoveryKeyMissing(RecoveryUnavailable):
    """Encryption at rest is required but no recovery key is configured."""

    code = CODE_RECOVERY_KEY_MISSING


class RecoveryStoreError(RecoveryUnavailable):
    """Base class for failures raised by the recovery store."""

    code = CODE_RECOVERY_STORAGE_ERROR


class RecoveryNotFound(RecoveryStoreError):
    """No recovery object exists for the reference (or the tenant)."""

    code = CODE_RECOVERY_NOT_FOUND


class RecoveryExpired(RecoveryStoreError):
    """The recovery object's TTL has passed; the reference cannot be used."""

    code = CODE_RECOVERY_EXPIRED


class RecoveryTenantMismatch(RecoveryStoreError):
    """The reference belongs to a different tenant. Rejected at the boundary."""

    code = CODE_RECOVERY_TENANT_MISMATCH


class RecoveryCorrupt(RecoveryStoreError):
    """Retrieved bytes failed decryption or the stored hash verification."""

    code = CODE_RECOVERY_CORRUPT


class RecoveryStorageError(RecoveryStoreError):
    """The storage backend failed; the lossy transform must not proceed."""

    code = CODE_RECOVERY_STORAGE_ERROR


class RecoveryObjectTooLarge(RecoveryStoreError):
    """The original content exceeds the configured recovery-object limit."""

    code = CODE_RECOVERY_OBJECT_TOO_LARGE


class RecoveryBackendUnavailable(RecoveryUnavailable):
    """The configured recovery backend cannot be served in this process."""

    code = CODE_RECOVERY_BACKEND_UNAVAILABLE


class RecoveryTenantQuotaExceeded(RecoveryStoreError):
    """The tenant's own entry or byte quota would be exceeded by this store."""

    code = CODE_RECOVERY_TENANT_QUOTA
