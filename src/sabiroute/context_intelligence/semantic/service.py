"""SCIE-11 semantic compression service (phase 74, spec §9 SCIE-11).

Pipeline for one text (never raising on the request path):

1. disabled -> input byte-identical (``disabled``);
2. backend not configured / not available -> original (``backend_unavailable``);
3. workload allowlist and evaluated-content-types allowlist -> original
   (``workload_not_allowed`` / ``unevaluated_content_type``);
4. protected content classes (spec §6.10) -> original (``protected_content``);
5. input/output token and call budgets -> original (``budget_exceeded``);
6. backend call (bounded); any failure -> original (``backend_failed``);
7. deterministic quality gate -> original (``quality_gate_failed``);
8. accepted output applied only through SCIE-05 ``run_with_recovery`` with the
   complete original as the recovery object (mandatory ``recovery_ref``);
9. net savings include model inference cost and infrastructure overhead (gate 7),
   unknown stays unknown; the entry goes into the existing ``compression``
   bucket only (gate 9).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ...monitoring.savings_ledger import PriceTable
from ..compression.base import DeterministicOptimizer, TransformOutcome
from ..config import BudgetsConfig, SemanticBackendSettings
from ..contracts import LossClass, OptimizationContext
from ..recovery.lossy import run_with_recovery
from ..recovery.store import RecoveryStore
from ..retrieval.spans import span_tokens
from .adapter import LLMLingua2Adapter
from .backend import BackendUnavailable, SemanticBackend
from .cost import InfraCostHook, NetSaving, net_saving
from .protected import detect_protected_classes
from .quality import QualityReport, check_quality


@dataclass(frozen=True)
class SemanticOutcome:
    content: str
    applied: bool
    reason: str
    recovery_ref: str | None
    audit: dict[str, Any] = field(default_factory=dict)


class _SemanticOptimizer(DeterministicOptimizer):
    name = "semantic_backend"
    version = "1.0.0"
    loss_class = LossClass.REVERSIBLE_LOSSY
    content_types = frozenset({"text/plain"})
    recovery_compatibility_version = "1.0.0"

    def __init__(self, compressed: str, backend_id: str, model: str, revision: str | None) -> None:
        self._compressed = compressed
        self._backend_id = backend_id
        self._model = model
        self._revision = revision

    def supports(self, context: OptimizationContext, content: Any) -> bool:
        return isinstance(content, str)

    def _transform(self, context: Any, text: str, *, over_budget: Any) -> TransformOutcome:
        return TransformOutcome(
            text=self._compressed,
            metadata={
                "backend": self._backend_id,
                "model": self._model,
                "revision": self._revision,
            },
        )


class SemanticCompressionService:
    def __init__(
        self,
        settings: SemanticBackendSettings | None = None,
        *,
        budgets: BudgetsConfig | None = None,
        store: RecoveryStore | None = None,
        tenant_id: str | None = None,
        backend: SemanticBackend | None = None,
        price_table: PriceTable | None = None,
        infra_cost: InfraCostHook | None = None,
        savings_sink: Callable[[dict[str, Any]], Any] | None = None,
    ) -> None:
        self.settings = settings or SemanticBackendSettings()
        self.budgets = budgets or BudgetsConfig()
        self.store = store
        self.tenant_id = tenant_id
        self._backend = backend
        self.price_table = price_table
        self.infra_cost = infra_cost
        self.savings_sink = savings_sink
        self.ledger: list[dict[str, Any]] = []
        self.audit_log: list[dict[str, Any]] = []

    def backend(self) -> SemanticBackend | None:
        if self._backend is not None:
            return self._backend
        if self.settings.backend == "llmlingua2":
            return LLMLingua2Adapter(self.settings)
        return None

    def _audit(self, audit: dict[str, Any]) -> None:
        self.audit_log.append(dict(audit))
        if len(self.audit_log) > 256:
            del self.audit_log[: len(self.audit_log) - 256]

    def _return(
        self,
        text: str,
        reason: str,
        audit: dict[str, Any],
        *,
        applied: bool = False,
        recovery_ref: str | None = None,
    ) -> SemanticOutcome:
        audit["reason"] = reason
        audit["applied"] = applied
        audit["recovery_ref"] = recovery_ref
        self._audit(audit)
        return SemanticOutcome(
            content=text, applied=applied, reason=reason, recovery_ref=recovery_ref, audit=audit
        )

    def _record(self, entry: dict[str, Any]) -> None:
        self.ledger.append(entry)
        if self.savings_sink is not None:
            try:
                self.savings_sink(entry)
            except Exception:  # noqa: BLE001 - a ledger sink never breaks the request
                pass

    def compress(
        self,
        text: str,
        *,
        workload: str,
        content_type: str | None = "text/plain",
        provider: str | None = None,
        model: str | None = None,
        request_id: str = "semantic",
        tenant_id: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> SemanticOutcome:
        settings = self.settings
        source_tokens = span_tokens(text)
        audit: dict[str, Any] = {
            "enabled": settings.enabled,
            "request_id": request_id,
            "workload": workload,
            "content_type": content_type,
            "backend": settings.backend,
            "model": settings.model,
            "revision": settings.revision,
            "tokenizer": settings.tokenizer,
            "source_tokens": source_tokens,
            "protected_classes": [],
            "provider_calls": False,
        }
        if not settings.enabled:
            return self._return(text, "disabled", audit)

        backend = self.backend()
        if backend is None:
            return self._return(text, "backend_unavailable", audit)
        audit["backend"] = backend.backend_id
        try:
            available = backend.available()
        except Exception:  # noqa: BLE001
            available = False
        if not available:
            return self._return(text, "backend_unavailable", audit)

        if workload not in settings.allowed_workloads:
            return self._return(text, "workload_not_allowed", audit)
        if content_type is None or content_type not in settings.evaluated_content_types:
            audit["protected_classes"] = ["unevaluated_content_type"]
            return self._return(text, "unevaluated_content_type", audit)
        classes = detect_protected_classes(text, content_type)
        if classes:
            audit["protected_classes"] = classes
            return self._return(text, "protected_content", audit)

        if settings.max_calls_per_request < 1:
            return self._return(text, "budget_exceeded", audit)
        if source_tokens > settings.max_input_tokens:
            return self._return(text, "budget_exceeded", audit)

        started = time.monotonic()
        try:
            output = backend.compress(text, options or {})
        except BackendUnavailable as exc:
            audit["backend_error"] = exc.code
            return self._return(text, "backend_unavailable", audit)
        except Exception as exc:  # noqa: BLE001 - failures return the original
            audit["backend_error"] = type(exc).__name__
            return self._return(text, "backend_failed", audit)
        measured_ms = (time.monotonic() - started) * 1000.0
        reported_ms = output.usage.wall_ms
        wall_ms = max(measured_ms, reported_ms) if reported_ms is not None else measured_ms
        if wall_ms > settings.timeout_ms:
            audit["wall_ms"] = wall_ms
            return self._return(text, "budget_exceeded", audit)

        report: QualityReport = check_quality(
            text,
            output.text,
            min_quality_score=settings.min_quality_score,
            min_token_reduction=settings.min_token_reduction,
            max_output_tokens=settings.max_output_tokens,
        )
        audit.update(
            {
                "quality_score": report.quality_score,
                "token_reduction": report.token_reduction,
                "source_tokens": report.source_tokens,
                "output_tokens": report.output_tokens,
                "missing_terms": list(report.missing_terms),
                "wall_ms": wall_ms,
            }
        )
        if not report.passed:
            audit["quality_gate"] = report.reason
            return self._return(text, "quality_gate_failed", audit)

        tenant = tenant_id or self.tenant_id
        if self.store is None or not tenant:
            return self._return(text, "recovery_unavailable", audit)

        usage = output.usage
        wall = wall_ms
        saving: NetSaving = net_saving(
            tokens_saved=report.source_tokens - report.output_tokens,
            input_tokens=usage.input_tokens
            if usage.input_tokens is not None
            else report.source_tokens,
            output_tokens=usage.output_tokens
            if usage.output_tokens is not None
            else report.output_tokens,
            wall_ms=wall,
            price_table=self.price_table,
            provider=provider,
            model=settings.model,
            infra_hook=self.infra_cost,
            provider_reported_cost_micro=usage.provider_reported_cost_micro,
            target_provider=provider,
            target_model=model,
        )
        audit["net_saving"] = {
            "tokens_saved": saving.tokens_saved,
            "gross_saving_micro": _str(saving.gross_saving_micro),
            "model_cost_micro": _str(saving.model_cost_micro),
            "infra_overhead_micro": _str(saving.infra_overhead_micro),
            "net_saving_micro": _str(saving.net_saving_micro),
            "net_unknown": saving.net_unknown,
            "provenance": saving.provenance,
        }

        optimizer = _SemanticOptimizer(
            output.text, backend.backend_id, settings.model, settings.revision
        )
        optimizer.max_execution_time_ms = self.budgets.max_optimization_ms
        optimizer.max_input_bytes = self.budgets.max_request_bytes
        context = OptimizationContext(
            tenant_id=tenant,
            request_id=request_id,
            provider=provider,
            model=model or settings.model,
            workload=workload,
            query=None,
            token_budget=settings.max_output_tokens,
            cache_sensitive=False,
            content_type="text/plain",
            metadata={"backend": backend.backend_id, "model": settings.model},
        )
        run = run_with_recovery(
            optimizer,
            context,
            text,
            store=self.store,
            tenant_id=tenant,
            ttl_seconds=settings.ttl_seconds,
        )
        if run.recovery_ref is None:
            return self._return(text, "recovery_unavailable", audit)
        recovered = run.content if isinstance(run.content, str) else output.text
        self._record(
            {
                "bucket": "compression",
                "request_id": request_id,
                "workload": workload,
                "provider": provider,
                "model": settings.model,
                "backend": backend.backend_id,
                "tokens_before": report.source_tokens,
                "tokens_after": report.output_tokens,
                "tokens_saved": saving.tokens_saved,
                "model_cost_micro": _str(saving.model_cost_micro),
                "infra_overhead_micro": _str(saving.infra_overhead_micro),
                "net_saving_micro": _str(saving.net_saving_micro),
                "net_unknown": saving.net_unknown,
                "provenance": saving.provenance,
                "recovery_ref": run.recovery_ref,
            }
        )
        return self._return(
            recovered, "applied", audit, applied=True, recovery_ref=run.recovery_ref
        )

    def status(self) -> dict[str, Any]:
        backend = self.backend()
        try:
            available = bool(backend.available()) if backend is not None else False
        except Exception:  # noqa: BLE001
            available = False
        return {
            "enabled": self.settings.enabled,
            "backend": self.settings.backend,
            "model": self.settings.model,
            "revision": self.settings.revision,
            "tokenizer": self.settings.tokenizer,
            "inference": self.settings.inference,
            "available": available,
            "provider_calls": False,
            "allowed_workloads": sorted(self.settings.allowed_workloads),
            "evaluated_content_types": sorted(self.settings.evaluated_content_types),
            "budgets": {
                "timeout_ms": self.settings.timeout_ms,
                "max_input_tokens": self.settings.max_input_tokens,
                "max_output_tokens": self.settings.max_output_tokens,
                "max_calls_per_request": self.settings.max_calls_per_request,
            },
            "audit_entries": len(self.audit_log),
        }


def _str(value: Any) -> str | None:
    return None if value is None else str(value)
