"""Wiring a reversible-lossy optimizer to the recovery store (spec §6.5).

:func:`run_with_recovery` is the only supported way to run a lossy optimizer:

1. store the original content first (encrypted, tenant-scoped, TTL-bound);
2. if the store fails for any reason — missing, disabled, storage error,
   object too large, key missing — return the original input unchanged and
   record the failure in ``metadata``; the lossy transform does not run
   ("Storage failure prevents lossy transformation", §11.2);
3. only then run the optimizer with the reference.

Lossless optimizers run directly and need no recovery object, so they are
allowed with recovery disabled (§6.5 rule 1: "Recovery can be disabled only
for transformations proven lossless").
"""

from __future__ import annotations

from typing import Any

from ..compression.base import DeterministicOptimizer
from ..contracts import LossClass, OptimizationContext, OptimizationResult
from .errors import RecoveryDisabled, RecoveryStoreError
from .store import RecoveryStore

__all__ = ["lossy_is_blocked", "run_with_recovery"]

#: Metadata keys added to a result that carries a recovery object.
RECOVERY_METADATA_KEY = "recovery"


def lossy_is_blocked(
    optimizer: DeterministicOptimizer, *, store: RecoveryStore | None
) -> bool:
    """True when the optimizer is lossy and no usable store is available."""

    return optimizer.loss_class is not LossClass.LOSSLESS and store is None


def _unchanged(
    optimizer: DeterministicOptimizer,
    context: OptimizationContext,
    content: Any,
    *,
    failure: str,
    reason: str,
) -> OptimizationResult:
    """Return the original through the optimizer's own fail-open path."""

    result = optimizer.optimize_sync(context, content)
    if result.applied:  # pragma: no cover - lossy without ref never applies
        return result
    metadata = dict(result.metadata)
    metadata["recovery_failure"] = failure
    metadata["recovery_reason"] = reason
    return OptimizationResult(
        content=result.content,
        applied=False,
        optimizer=result.optimizer,
        strategy=result.strategy,
        original_token_estimate=result.original_token_estimate,
        optimized_token_estimate=result.optimized_token_estimate,
        recovery_ref=None,
        reversible=result.reversible,
        recovery_object_version=None,
        change_explanation=result.change_explanation,
        warnings=list(result.warnings),
        metadata=metadata,
    )


def run_with_recovery(
    optimizer: DeterministicOptimizer,
    context: OptimizationContext,
    content: Any,
    *,
    store: RecoveryStore | None,
    tenant_id: str | None,
    ttl_seconds: int | None = None,
) -> OptimizationResult:
    """Run ``optimizer`` on ``content`` with recovery for lossy transforms."""

    if optimizer.loss_class is LossClass.LOSSLESS:
        return optimizer.optimize_sync(context, content)

    if store is None:
        # "Recovery may be disabled only for transformations proven
        # lossless": a lossy optimizer without a store returns the original.
        return _unchanged(
            optimizer,
            context,
            content,
            failure="disabled",
            reason=RecoveryDisabled.code,
        )
    if not isinstance(content, str):
        return optimizer.optimize_sync(context, content)
    if tenant_id is None or not str(tenant_id).strip():
        return _unchanged(
            optimizer,
            context,
            content,
            failure="tenant_required",
            reason="tenant_id_required",
        )
    descriptor = optimizer.descriptor()
    try:
        ref = store.put(
            tenant_id,
            content,
            optimizer=descriptor.name,
            optimizer_version=descriptor.version,
            compatibility_version=descriptor.recovery_compatibility_version or "1.0.0",
            ttl_seconds=ttl_seconds,
        )
    except RecoveryStoreError as exc:
        # Storage failure prevents the lossy transform: fail to original.
        return _unchanged(
            optimizer, context, content, failure="storage", reason=exc.code
        )
    except Exception as exc:  # noqa: BLE001 - any store failure fails closed
        return _unchanged(
            optimizer, context, content, failure="storage", reason=type(exc).__name__
        )
    result = optimizer.optimize_sync(context, content, recovery_ref=ref.reference)
    if not result.applied:
        # The optimizer declined (or failed validation): the stored object is
        # not referenced by anything, so remove it rather than leak it.
        try:
            store.delete(tenant_id, ref.reference)
        except Exception:  # noqa: BLE001 - the TTL sweep is the backstop
            pass
        metadata = dict(result.metadata)
        metadata["recovery_failure"] = "not_applied"
        metadata["recovery_reason"] = result.metadata.get("reason")
        return OptimizationResult(
            content=result.content,
            applied=False,
            optimizer=result.optimizer,
            strategy=result.strategy,
            original_token_estimate=result.original_token_estimate,
            optimized_token_estimate=result.optimized_token_estimate,
            recovery_ref=None,
            reversible=result.reversible,
            recovery_object_version=None,
            change_explanation=result.change_explanation,
            warnings=list(result.warnings),
            metadata=metadata,
        )
    metadata = dict(result.metadata)
    metadata[RECOVERY_METADATA_KEY] = {
        "reference": ref.reference,
        "sha256": ref.sha256,
        "expires_at": ref.expires_at,
        "compatibility_version": ref.compatibility_version,
        "content_bytes": ref.content_bytes,
    }
    return OptimizationResult(
        content=result.content,
        applied=True,
        optimizer=result.optimizer,
        strategy=result.strategy,
        original_token_estimate=result.original_token_estimate,
        optimized_token_estimate=result.optimized_token_estimate,
        recovery_ref=ref.reference,
        reversible=result.reversible,
        recovery_object_version=result.recovery_object_version,
        change_explanation=result.change_explanation,
        warnings=list(result.warnings),
        metadata=metadata,
    )
