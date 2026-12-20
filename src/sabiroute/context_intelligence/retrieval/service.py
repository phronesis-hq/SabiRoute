"""SCIE-08 service: query-aware evidence selection with recovery (spec §6.7).

Off by default: ``QueryRetrievalSettings.enabled`` false returns the complete
sources verbatim (byte-identical passthrough). Enabled, the selected spans
are rendered with provenance and an explicit NOT EXHAUSTIVE marker whenever
anything is omitted; any omission stores the complete original through the
SCIE-05 recovery store and returns a ``recovery_ref``. Without a usable
store/tenant the original is returned instead (``recovery_unavailable``) with
the un-applied evidence block available as ``evidence_preview``. The evidence
block is applied only when recovery stores it and it is not larger than the
sources it replaces (recovery refuses expanded output; the service reports
that as ``not_smaller_than_sources`` and returns the full sources).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..compression.base import DeterministicOptimizer, TransformOutcome
from ..config import QueryRetrievalSettings
from ..contracts import LossClass, OptimizationContext
from ..recovery.lossy import run_with_recovery
from ..recovery.store import RecoveryStore
from .adapters import resolve_adapters
from .query import QueryPlan, extract_query
from .render import render_evidence, render_full_text
from .selector import RetrievalPolicy, RetrievalResult, select_spans
from .spans import SourceDocument, Span, segment_document, span_tokens


@dataclass(frozen=True)
class RetrievalOutcome:
    content: str
    metadata: dict[str, Any]
    applied: bool
    recovery_ref: str | None
    reason: str
    evidence_preview: str | None = None


class _EvidenceSelector(DeterministicOptimizer):
    """Lossy adapter used through ``run_with_recovery``: the transformed text
    is the rendered evidence block; the stored original is the full sources."""

    name = "query_aware_retrieval"
    version = "1.0.0"
    loss_class = LossClass.REVERSIBLE_LOSSY
    content_types = frozenset({"text/plain"})
    recovery_compatibility_version = "1.0.0"

    def __init__(self, rendered: str, selected: int) -> None:
        self._rendered = rendered
        self._selected = selected

    def supports(self, context: OptimizationContext, content: Any) -> bool:
        return isinstance(content, str)

    def _transform(self, context: Any, text: str, *, over_budget: Any) -> TransformOutcome:
        return TransformOutcome(text=self._rendered, facts=(("selected_spans", self._selected),))


def _documents(documents: Sequence[Any]) -> list[SourceDocument]:
    docs: list[SourceDocument] = []
    for index, item in enumerate(documents):
        if isinstance(item, SourceDocument):
            docs.append(item)
        elif isinstance(item, dict):
            doc = SourceDocument.from_dict(item)
            if not doc.source_id:
                doc = SourceDocument(
                    doc.source_id or f"doc-{index}", doc.path, doc.text, doc.timestamp
                )
            docs.append(doc)
        else:
            raise TypeError(f"unsupported document type: {type(item).__name__}")
    return docs


class QueryRetrievalService:
    """Query-aware retrieval over supplied sources (documents/logs/tool results)."""

    def __init__(
        self,
        settings: QueryRetrievalSettings | None = None,
        *,
        store: RecoveryStore | None = None,
        tenant_id: str | None = None,
        request_id: str = "retrieval",
        semantic: Any | None = None,
        savings_sink: Any | None = None,
        provider: str | None = None,
        model: str | None = None,
        hooks: Any | None = None,
    ) -> None:
        self.settings = settings or QueryRetrievalSettings()
        self.store = store
        self.tenant_id = tenant_id
        self.request_id = request_id
        # Optional SCIE-11 semantic hook; None keeps deterministic defaults.
        self.semantic = semantic
        self.savings_sink = savings_sink
        # Optional SCIE-12 self-host hook registry; None wires the no-op defaults.
        self.hooks: Any = hooks if hooks is not None else _default_hooks()
        self.provider = provider
        self.model = model
        self.ledger: list[dict[str, Any]] = []

    def _policy(self, policy: RetrievalPolicy | None) -> RetrievalPolicy:
        if policy is not None:
            return policy
        return RetrievalPolicy(max_tokens=self.settings.max_tokens, top_k=self.settings.top_k)

    def _apply_semantic_hook(self, content: str, metadata: dict[str, Any]) -> str:
        """Optional SCIE-11 semantic pass over applied retrieval content.

        Deterministic default: absent semantic service returns content as-is.
        An applied result carries its own recovery reference and records one
        ``compression``-bucket ledger entry (gate 9: never summed).
        """

        metadata["semantic_hook"] = "absent" if self.semantic is None else "configured"
        if self.semantic is None:
            return content
        outcome = self.semantic.compress(
            content,
            workload="span-retrieval",
            content_type="text/x-sabiroute-retrieval-evidence",
            provider=self.provider,
            model=self.model,
            request_id=self.request_id,
            tenant_id=self.tenant_id,
        )
        metadata["semantic_reason"] = outcome.reason
        metadata["semantic_applied"] = outcome.applied
        if not outcome.applied:
            return content
        metadata["semantic_recovery_ref"] = outcome.recovery_ref
        net = outcome.audit.get("net_saving") or {}
        before = int(outcome.audit.get("source_tokens") or 0)
        after = int(outcome.audit.get("output_tokens") or 0)
        entry = {
            "bucket": "compression",
            "request_id": self.request_id,
            "provider": self.provider,
            "model": self.model,
            "source": "semantic_backend",
            "backend": outcome.audit.get("backend"),
            "workload": "span-retrieval",
            "tokens_before": before,
            "tokens_after": after,
            "tokens_saved": max(0, before - after),
            "model_cost_micro": net.get("model_cost_micro"),
            "infra_overhead_micro": net.get("infra_overhead_micro"),
            "net_saving_micro": net.get("net_saving_micro"),
            "currency": net.get("currency"),
            "net_unknown": net.get("net_unknown"),
            "provenance": net.get("provenance"),
            "recovery_ref": outcome.recovery_ref,
        }
        self.ledger.append(entry)
        if self.savings_sink is not None:
            try:
                self.savings_sink(entry)
            except Exception:  # noqa: BLE001 - a ledger sink never breaks the request
                pass
        return str(outcome.content)

    def select(
        self,
        request_context: Any,
        documents: Sequence[Any],
        *,
        policy: RetrievalPolicy | None = None,
    ) -> tuple[QueryPlan, RetrievalResult, list[SourceDocument]]:
        """Pure selection without rendering/recovery (used by the benchmark)."""

        effective = self._policy(policy)
        docs = _documents(documents)
        plan = extract_query(request_context, budget_tokens=effective.max_tokens)
        spans: list[Span] = []
        for doc in docs:
            spans.extend(segment_document(doc, max_lines=self.settings.max_span_lines))
        return plan, select_spans(plan, spans, effective), docs

    def retrieve(
        self,
        request_context: Any,
        documents: Sequence[Any],
        *,
        policy: RetrievalPolicy | None = None,
    ) -> RetrievalOutcome:
        _notify_hooks(self.hooks, "retrieval", self.request_id, self.tenant_id, self.settings)
        docs = _documents(documents)
        full = render_full_text(docs)
        if not self.settings.enabled:
            return RetrievalOutcome(
                content=full, metadata={}, applied=False, recovery_ref=None, reason="disabled"
            )
        try:
            resolve_adapters(self.settings)
        except Exception as exc:  # adapter config needs owner approval: never call a provider
            return RetrievalOutcome(
                content=full,
                metadata={"adapter_error": str(exc)},
                applied=False,
                recovery_ref=None,
                reason="adapter_not_approved",
            )
        plan, result, docs = self.select(request_context, docs, policy=policy)
        sources = [d.path for d in docs]
        metadata = result.metadata()
        metadata["full_sources"] = sources
        rendered = render_evidence(result, full_sources=sources)
        metadata["rendered_tokens"] = span_tokens(rendered)
        metadata["full_tokens"] = span_tokens(full)
        if len(rendered) >= len(full):
            # The evidence block is never applied when it is not smaller than
            # the sources it would replace — whether or not anything was
            # omitted. The complete sources are returned instead and the
            # marked evidence block is only offered as a preview.
            metadata["not_applied_reason"] = "not_smaller_than_sources"
            metadata["recovery_required"] = bool(result.not_exhaustive)
            return RetrievalOutcome(
                content=full,
                metadata=metadata,
                applied=False,
                recovery_ref=None,
                reason="not_smaller_than_sources",
                evidence_preview=rendered,
            )
        if not result.not_exhaustive:
            metadata["recovery_required"] = False
            rendered = self._apply_semantic_hook(rendered, metadata)
            semantic_applied = bool(metadata.get("semantic_applied"))
            return RetrievalOutcome(
                content=rendered,
                metadata=metadata,
                applied=True,
                recovery_ref=(metadata.get("semantic_recovery_ref") if semantic_applied else None),
                reason="applied_extracted" if semantic_applied else "applied_lossless",
            )
        if self.store is None or not self.tenant_id:
            metadata["not_applied_reason"] = "recovery_unavailable"
            metadata["recovery_required"] = True
            return RetrievalOutcome(
                content=full,
                metadata=metadata,
                applied=False,
                recovery_ref=None,
                reason="recovery_unavailable",
                evidence_preview=rendered,
            )
        selector = _EvidenceSelector(rendered, len(result.spans))
        context = OptimizationContext(
            tenant_id=self.tenant_id,
            request_id=self.request_id,
            provider=None,
            model=None,
            workload="query_aware_retrieval",
            query=plan.query_text,
            token_budget=plan.budget_tokens,
            cache_sensitive=True,
            content_type="text/plain",
            metadata={"sources": sources},
        )
        run = run_with_recovery(
            selector,
            context,
            full,
            store=self.store,
            tenant_id=self.tenant_id,
            ttl_seconds=self.settings.ttl_seconds,
        )
        if run.recovery_ref is None:
            str(run.metadata.get("recovery_failure") or "not_applied")
            recovery_reason = str(run.metadata.get("recovery_reason") or "")
            reason = (
                "not_smaller_than_sources"
                if recovery_reason == "expanded_output"
                else "recovery_unavailable"
            )
            metadata["not_applied_reason"] = reason
            return RetrievalOutcome(
                content=full,
                metadata=metadata,
                applied=False,
                recovery_ref=None,
                reason=reason,
                evidence_preview=rendered,
            )
        metadata["recovery_ref"] = run.recovery_ref
        metadata["recovery_required"] = True
        content = run.content if isinstance(run.content, str) else rendered
        content = self._apply_semantic_hook(content, metadata)
        return RetrievalOutcome(
            content=content,
            metadata=metadata,
            applied=True,
            recovery_ref=run.recovery_ref,
            reason="applied_extracted",
        )


def _default_hooks() -> Any:
    from ..control_plane import ControlPlaneHooks

    return ControlPlaneHooks()


def _notify_hooks(
    hooks: Any, service: str, request_id: str, tenant_id: str | None, settings: Any
) -> None:
    try:
        from ..control_plane.integration import notify_hooks

        platform = settings.model_dump() if hasattr(settings, "model_dump") else {}
        notify_hooks(
            hooks,
            service=service,
            request_id=request_id,
            scope_id=tenant_id,
            platform_settings=platform,
        )
    except Exception:  # noqa: BLE001 - observation never breaks the request
        pass
