"""SCIE-11 semantic compression service (phase 74, spec §9 SCIE-11).

Pipeline for one text (never raising on the request path):

1. disabled -> input byte-identical (``disabled``);
2. backend not configured / not available -> original (``backend_unavailable``);
3. workload allowlist and evaluated-content-types allowlist -> original
   (``workload_not_allowed`` / ``unevaluated_content_type``);
4. protected content classes, fail-closed (spec §6.10) -> original
   (``protected_content``);
5. per-request call cap, input token budget -> original (``budget_exceeded``);
6. backend call (bounded by ``timeout_ms``); any failure -> original
   (``backend_failed`` / ``backend_unavailable``);
7. deterministic quality gate -> original (``quality_gate_failed``);
8. net savings = gross token value - model inference cost - infrastructure
   overhead (gate 7); unknown or mixed currency stays unknown, never zero;
9. accepted output applied only through SCIE-05 ``run_with_recovery`` with the
   complete original as the recovery object (mandatory ``recovery_ref``);
10. audit metadata (incl. backend tokens, quality and cost fields) and one
    ``compression``-bucket ledger entry (gate 9: buckets never summed).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from ...monitoring.savings_ledger import PriceTable
from ..compression.base import DeterministicOptimizer, TransformOutcome
from ..config import BudgetsConfig, InfrastructureCostSettings, SemanticBackendSettings
from ..contracts import LossClass, OptimizationContext
from ..recovery.lossy import run_with_recovery
from ..recovery.store import RecoveryStore
from ..retrieval.spans import span_tokens
from .adapter import LLMLingua2Adapter
from .backend import BackendUnavailable, SemanticBackend
from .cost import InfraCostHook, NetSaving, net_saving, unknown_saving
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

    def __init__(self, compressed: str, metadata: dict[str, Any]) -> None:
        self._compressed = compressed
        self._metadata = dict(metadata)

    def supports(self, context: OptimizationContext, content: Any) -> bool:
        return isinstance(content, str)

    def _transform(self, context: Any, text: str, *, over_budget: Any) -> TransformOutcome:
        return TransformOutcome(text=self._compressed, metadata=dict(self._metadata))


class _SettingsInfraCost:
    """Infrastructure cost hook built from settings (per call + output token + second)."""

    def __init__(self, settings: InfrastructureCostSettings) -> None:
        self.currency = settings.currency
        self._per_call = _decimal(settings.per_call_micro)
        self._per_output_token = _decimal(settings.per_output_token_micro)
        self._per_second = _decimal(settings.per_second_micro)

    def __call__(
        self, input_tokens: int, output_tokens: int, wall_ms: float | None
    ) -> Decimal | None:
        del input_tokens
        parts: list[Decimal] = []
        if self._per_call is not None:
            parts.append(self._per_call)
        if self._per_output_token is not None:
            parts.append(self._per_output_token * Decimal(output_tokens))
        if self._per_second is not None:
            if wall_ms is None:
                return None
            parts.append(self._per_second * Decimal(str(wall_ms)) / Decimal(1000))
        if not parts:
            return None
        return sum(parts, Decimal(0))


def _decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not parsed.is_finite() or parsed < 0:
        return None
    return parsed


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
        if price_table is None and self.settings.price_table:
            price_table = PriceTable.from_mapping(self.settings.price_table)
        self.price_table = price_table
        if infra_cost is None and self.settings.infrastructure_cost is not None:
            infra_cost = _SettingsInfraCost(self.settings.infrastructure_cost)
        self.infra_cost = infra_cost
        self.savings_sink = savings_sink
        self.ledger: list[dict[str, Any]] = []
        self.audit_log: list[dict[str, Any]] = []
        self._calls_by_request: dict[str, int] = {}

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

    def _take_call(self, request_id: str) -> bool:
        """Reserve one backend call for ``request_id`` within the per-request cap."""

        used = self._calls_by_request.get(request_id, 0)
        if used >= self.settings.max_calls_per_request:
            return False
        if len(self._calls_by_request) > 1024:
            self._calls_by_request.clear()
        self._calls_by_request[request_id] = used + 1
        return True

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
            "calls_this_request": self._calls_by_request.get(request_id, 0),
            "backend_input_tokens": None,
            "backend_output_tokens": None,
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

        if source_tokens > settings.max_input_tokens:
            return self._return(text, "budget_exceeded", audit)
        if not self._take_call(request_id):
            audit["budget"] = "max_calls_per_request"
            audit["calls_this_request"] = self._calls_by_request.get(request_id, 0)
            return self._return(text, "budget_exceeded", audit)
        audit["calls_this_request"] = self._calls_by_request.get(request_id, 0)

        started = time.monotonic()
        audit["provider_calls"] = True
        try:
            output = backend.compress(text, options or {})
        except BackendUnavailable as exc:
            audit["backend_error"] = exc.code
            return self._return(text, "backend_unavailable", audit)
        except Exception as exc:  # noqa: BLE001 - failures return the original
            audit["backend_error"] = type(exc).__name__
            return self._return(text, "backend_failed", audit)
        measured_ms = (time.monotonic() - started) * 1000.0
        usage = output.usage
        reported_ms = usage.wall_ms
        wall_ms = max(measured_ms, reported_ms) if reported_ms is not None else measured_ms
        audit["backend_input_tokens"] = usage.input_tokens
        audit["backend_output_tokens"] = usage.output_tokens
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

        tokens_saved = report.source_tokens - report.output_tokens
        try:
            saving: NetSaving = net_saving(
                tokens_saved=tokens_saved,
                input_tokens=usage.input_tokens
                if usage.input_tokens is not None
                else report.source_tokens,
                output_tokens=usage.output_tokens
                if usage.output_tokens is not None
                else report.output_tokens,
                wall_ms=wall_ms,
                price_table=self.price_table,
                provider=provider,
                model=settings.model,
                infra_hook=self.infra_cost,
                provider_reported_cost_micro=usage.provider_reported_cost_micro,
                target_provider=provider,
                target_model=model,
            )
        except Exception:  # noqa: BLE001 - cost accounting never raises on the request path
            saving = unknown_saving(tokens_saved)
        audit["net_saving"] = {
            "tokens_saved": saving.tokens_saved,
            "gross_saving_micro": _str(saving.gross_saving_micro),
            "model_cost_micro": _str(saving.model_cost_micro),
            "infra_overhead_micro": _str(saving.infra_overhead_micro),
            "net_saving_micro": _str(saving.net_saving_micro),
            "net_unknown": saving.net_unknown,
            "provenance": saving.provenance,
            "currency": saving.currency,
        }

        optimizer_metadata = {
            "backend": backend.backend_id,
            "model": settings.model,
            "revision": settings.revision,
            "tokenizer": settings.tokenizer,
            "quality_score": report.quality_score,
            "token_reduction": report.token_reduction,
            "model_cost": _str(saving.model_cost_micro),
            "infra_overhead": _str(saving.infra_overhead_micro),
            "net_saving": _str(saving.net_saving_micro),
            "net_unknown": saving.net_unknown,
        }
        optimizer = _SemanticOptimizer(output.text, optimizer_metadata)
        optimizer.max_execution_time_ms = self.budgets.max_optimization_ms
        optimizer.max_input_bytes = self.budgets.max_request_bytes
        audit["optimizer_metadata"] = dict(optimizer_metadata)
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
        try:
            run = run_with_recovery(
                optimizer,
                context,
                text,
                store=self.store,
                tenant_id=tenant,
                ttl_seconds=settings.ttl_seconds,
            )
        except Exception as exc:  # noqa: BLE001 - recovery failure returns the original
            audit["recovery_error"] = type(exc).__name__
            return self._return(text, "recovery_unavailable", audit)
        if run.recovery_ref is None:
            return self._return(text, "recovery_unavailable", audit)
        audit["result_metadata"] = dict(run.metadata)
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
                "currency": saving.currency,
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
        last: dict[str, Any] | None = None
        if self.audit_log:
            entry = self.audit_log[-1]
            last = {
                key: entry.get(key)
                for key in (
                    "request_id",
                    "workload",
                    "content_type",
                    "backend",
                    "reason",
                    "applied",
                    "protected_classes",
                    "provider_calls",
                    "calls_this_request",
                    "backend_input_tokens",
                    "backend_output_tokens",
                    "quality_score",
                    "token_reduction",
                    "net_saving",
                    "recovery_ref",
                )
            }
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
            "price_table_configured": self.price_table is not None,
            "infrastructure_cost_configured": self.infra_cost is not None,
            "audit_entries": len(self.audit_log),
            "last_audit": last,
        }


def _str(value: Any) -> str | None:
    return None if value is None else str(value)
