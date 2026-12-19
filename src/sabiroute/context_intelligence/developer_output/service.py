"""SCIE-06 Developer Output Optimizer service (phase 69, spec §6.3).

:func:`optimize_command_output` is the whole integration: it picks the
command-family adapter, runs the SCIE-04 compactor for stdout through the
SCIE-05 recovery seam, and returns the contract tuple with the exit status
and stderr untouched.

Rules:

* disabled settings return the input byte-identical (nothing runs);
* unknown commands return the input byte-identical;
* stderr is always returned verbatim — it is never compacted or mixed into
  stdout, so it stays distinguishable from it;
* exit status is passed through unchanged;
* the lossy test-output summary only runs when ``lossy_enabled`` is set, only
  through :func:`run_with_recovery` (store first, original on any store
  failure), and only for the test-runner family; when the store is
  unavailable the lossless result (or original) is returned;
* the transform record carries no output content and the recorded command
  line is secret-redacted.
"""

from __future__ import annotations

import hashlib
from typing import Any

from ..config import DeveloperOutputSettings, ScieMode
from ..contracts import OptimizationContext, OptimizationResult
from ..recovery.lossy import run_with_recovery
from ..recovery.store import RecoveryStore
from .adapters import adapter_for, detect_family
from .contract import CommandOutput, DeveloperOutputResult
from .fields import extract_fields
from .redaction import redact_command
from .summarizer import TestOutputSummarizer

__all__ = [
    "DeveloperOutputOptimizer",
    "optimize_command_output",
    "preview_command_output",
    "preview_recovery_failure",
]

def _context(
    output: CommandOutput,
    *,
    family: str,
    tenant_id: str | None,
    request_id: str | None,
) -> OptimizationContext:
    return OptimizationContext(
        tenant_id=tenant_id,
        request_id=request_id or "developer_output",
        provider=None,
        model=None,
        workload=f"developer_output:{family}",
        query=None,
        token_budget=None,
        cache_sensitive=False,
        content_type="terminal",
        metadata={"command_family": family},
    )

def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def _record(
    output: CommandOutput,
    *,
    family: str | None,
    applied: bool,
    reason: str,
    result: OptimizationResult | None = None,
    lossy_requested: bool = False,
    lossy_attempt: dict[str, Any] | None = None,
    preview: bool = False,
    stdout_after: str | None = None,
) -> dict[str, Any]:
    after = output.stdout if stdout_after is None else stdout_after
    extracted = extract_fields(output.stdout, output.stderr)
    redacted = redact_command(output.command, output.args)
    record: dict[str, Any] = {
        "adapter": family or "unknown",
        "applied": applied,
        "reason": reason,
        "command": redacted,
        "exit_status": output.exit_status,
        "stdout_sha256": _digest(output.stdout),
        "stdout_bytes": len(output.stdout.encode("utf-8")),
        "stdout_bytes_after": len(after.encode("utf-8")),
        "stderr_bytes": len(output.stderr.encode("utf-8")),
        "stderr_verbatim": True,
        "exit_status_verbatim": True,
        "lossy_requested": lossy_requested,
        "preview": preview,
        # Spec §6.3: the record carries these fields for every command.
        "fields": {
            "command": redacted,
            "exit_code": output.exit_status,
            "stdout_sha256": _digest(output.stdout),
            "stderr_sha256": _digest(output.stderr),
            "stderr_verbatim": True,
            **extracted,
            "recovery_reference": (
                None if preview or result is None else result.recovery_ref
            ),
        },
    }
    if result is not None:
        meta = result.metadata
        record.update(
            {
                "optimizer": result.optimizer,
                "optimizer_version": meta.get("version"),
                "loss_class": meta.get("loss_class"),
                "failure": meta.get("failure"),
                "reversible": result.reversible,
                "recovery_ref": None if preview else result.recovery_ref,
                "original_token_estimate": result.original_token_estimate,
                "optimized_token_estimate": result.optimized_token_estimate,
                "tokens_saved": (
                    max(0, result.original_token_estimate - result.optimized_token_estimate)
                    if result.applied
                    else 0
                ),
                "change_explanation": result.change_explanation,
                "warnings": list(result.warnings),
            }
        )
        if "recovery_failure" in meta:
            record["recovery_failure"] = meta["recovery_failure"]
        if "recovery_reason" in meta:
            record["recovery_reason"] = meta["recovery_reason"]
        if result.applied and result.recovery_ref is not None and preview:
            record["recovery_pending"] = True
        if result.applied and result.recovery_ref is not None and not preview:
            record["recovery"] = meta.get("recovery")
        # Content hash equality proves a lossless result is recoverable as-is.
        if applied and result.recovery_ref is None:
            record["lossless_original_sha256"] = record["stdout_sha256"]
            record["optimized_sha256"] = _digest(str(result.content))
    if lossy_attempt is not None:
        record["lossy_attempt"] = lossy_attempt
    return record

def preview_recovery_failure(
    store: RecoveryStore | None, tenant_id: str | None
) -> str | None:
    """Why a live lossy transform could not store, or ``None`` if it could.

    Mirrors ``run_with_recovery``'s guard order without writing anything: a
    preview only shows the summary when the live path would also produce one.
    """

    if store is None:
        return "disabled"
    if tenant_id is None or not str(tenant_id).strip():
        return "tenant_required"
    try:
        store.stats()
    except Exception:  # noqa: BLE001 - any store failure fails closed
        return "storage"
    return None

def _run(
    output: CommandOutput,
    *,
    settings: DeveloperOutputSettings | None,
    store: RecoveryStore | None,
    tenant_id: str | None,
    request_id: str | None,
    preview: bool,
) -> DeveloperOutputResult:
    family = detect_family(output.command, output.args, output.runner)
    if settings is None or not settings.enabled:
        return DeveloperOutputResult(
            exit_status=output.exit_status,
            stdout=output.stdout,
            stderr=output.stderr,
            transform_record=_record(
                output, family=family, applied=False, reason="disabled", preview=preview
            ),
        )
    if family is None:
        return DeveloperOutputResult(
            exit_status=output.exit_status,
            stdout=output.stdout,
            stderr=output.stderr,
            transform_record=_record(
                output,
                family=None,
                applied=False,
                reason="unknown_command",
                preview=preview,
            ),
        )
    adapter = adapter_for(family)
    context = _context(output, family=family, tenant_id=tenant_id, request_id=request_id)
    lossless = run_with_recovery(
        adapter.optimizer,
        context,
        output.stdout,
        store=store,
        tenant_id=tenant_id,
    )
    lossy_requested = bool(settings.lossy_enabled and adapter.lossy_supported)
    lossy_attempt: dict[str, Any] | None = None
    chosen: OptimizationResult | None
    if lossy_requested:
        # The lossy summary is the planned transform for this command. The
        # live path stores first via run_with_recovery; preview computes the
        # same text without storing, but only when the live path could have
        # stored (store present, tenant present, store usable). Either way,
        # when recovery is unavailable the pass-through original is returned —
        # never the lossless compaction, never a summary without a recovery
        # object.
        recovery_failure: str | None = None
        lossy: OptimizationResult | None
        if preview:
            recovery_failure = preview_recovery_failure(store, tenant_id)
            lossy = (
                TestOutputSummarizer().optimize_sync(
                    context, output.stdout, recovery_ref="rec_preview"
                )
                if recovery_failure is None
                else None
            )
        else:
            lossy = run_with_recovery(
                TestOutputSummarizer(),
                context,
                output.stdout,
                store=store,
                tenant_id=tenant_id,
                ttl_seconds=settings.ttl_seconds,
            )
        meta: dict[str, Any] = lossy.metadata if lossy is not None else {}
        lossy_attempt = {
            "applied": bool(lossy is not None and lossy.applied),
            "reason": meta.get("reason") if lossy is not None else "recovery_unavailable",
            "failure": meta.get("failure"),
            "recovery_failure": recovery_failure or meta.get("recovery_failure"),
            "recovery_reason": meta.get("recovery_reason"),
            "preview": preview,
        }
        if lossy is not None and lossy.applied:
            chosen = lossy
            applied = True
            reason = "applied"
        else:
            chosen = None
            applied = False
            reason = "lossy_fallback_original"
    else:
        chosen = lossless
        applied = bool(chosen.applied)
        reason = "applied" if applied else str(chosen.metadata.get("reason", "unchanged"))
    stdout_after = str(chosen.content) if (chosen is not None and chosen.applied) else output.stdout
    record = _record(
        output,
        family=family,
        applied=applied,
        reason=reason,
        result=chosen,
        lossy_requested=lossy_requested,
        lossy_attempt=lossy_attempt,
        preview=preview,
        stdout_after=stdout_after,
    )
    return DeveloperOutputResult(
        exit_status=output.exit_status,
        stdout=stdout_after,
        stderr=output.stderr,
        transform_record=record,
    )

class DeveloperOutputOptimizer:
    """Namespace-style entry point carrying the settings and recovery seam."""

    def __init__(
        self,
        settings: DeveloperOutputSettings | None = None,
        *,
        store: RecoveryStore | None = None,
        tenant_id: str | None = None,
        request_id: str | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.tenant_id = tenant_id
        self.request_id = request_id

    @property
    def enabled(self) -> bool:
        return self.settings is not None and self.settings.enabled

    def optimize(self, output: CommandOutput) -> DeveloperOutputResult:
        return _run(
            output,
            settings=self.settings,
            store=self.store,
            tenant_id=self.tenant_id,
            request_id=self.request_id,
            preview=False,
        )

    def preview(self, output: CommandOutput) -> DeveloperOutputResult:
        """Preview of the live transform: same stdout/stderr/exit, no writes."""

        return _run(
            output,
            settings=self.settings,
            store=self.store,
            tenant_id=self.tenant_id,
            request_id=self.request_id,
            preview=True,
        )

def optimize_command_output(
    output: CommandOutput,
    *,
    settings: DeveloperOutputSettings | None = None,
    store: RecoveryStore | None = None,
    tenant_id: str | None = None,
    request_id: str | None = None,
) -> DeveloperOutputResult:
    """The integration contract: ``(exit_status, stdout, stderr, record)``."""

    return DeveloperOutputOptimizer(
        settings, store=store, tenant_id=tenant_id, request_id=request_id
    ).optimize(output)

def preview_command_output(
    output: CommandOutput,
    *,
    settings: DeveloperOutputSettings | None = None,
    store: RecoveryStore | None = None,
    tenant_id: str | None = None,
    request_id: str | None = None,
) -> DeveloperOutputResult:
    """Preview of the live transform; never writes to the recovery store.

    With ``lossy_enabled`` the preview shows the summary only when a store and
    tenant that could hold the recovery object are supplied; without them it
    returns the same pass-through original as the live path.
    """

    return _run(
        output,
        settings=settings,
        store=store,
        tenant_id=tenant_id,
        request_id=request_id,
        preview=True,
    )

#: Reference for callers that want to know which mode the disabled default is.
DEFAULT_MODE = ScieMode.OBSERVE
