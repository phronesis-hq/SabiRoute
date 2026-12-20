"""SCIE-10 conversation context manager (spec §9 SCIE-10, §6.9).

Pipeline for one conversation request, never raising on the request path:

1. disabled -> the conversation is returned byte-identical (``disabled``);
2. exact duplicate turns after the cache prefix are elided losslessly and
   replaced by a labelled reference to the retained turn;
3. when the conversation exceeds the effective budget (request, policy or
   model/provider context window), old turns after the last ``cache_control``
   breakpoint are compacted into a labelled deterministic summary; protected
   system/developer turns, preserved facts and the recent tail stay verbatim;
4. the compacted conversation is applied only through SCIE-05
   ``run_with_recovery`` with the complete original conversation as the
   recovery object (``recovery_ref``); without a store the originals are
   returned unchanged (``recovery_unavailable``);
5. audit metadata records what was compacted, what was preserved, token
   counts before/after and the recovery reference; savings are recorded per
   bucket in the savings ledger.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from ..cache.prefix import protected_prefix_end
from ..compression.base import DeterministicOptimizer, TransformOutcome
from ..config import BudgetsConfig, ConversationContextSettings
from ..contracts import LossClass, OptimizationContext
from ..recovery.lossy import run_with_recovery
from ..recovery.store import RecoveryStore
from .budget import (
    conversation_tokens,
    effective_budget,
    model_context_window,
    plan_compaction,
)
from .dedup import apply_dedup, find_duplicate_turns, turn_id
from .preservation import extract_preserved_facts, is_protected_message
from .summary import SUMMARY_PROVENANCE, build_summary, is_summary_message

LEDGER_BUCKETS = ("compression", "dedup")
SavingsSink = Callable[[dict[str, Any]], Any]


@dataclass(frozen=True)
class ConversationOutcome:
    """Result of managing one conversation."""

    messages: list[dict[str, Any]]
    applied: bool
    reason: str
    recovery_ref: str | None
    audit: dict[str, Any]
    evidence_preview: list[dict[str, Any]] | None = None


class _ConversationCompactor(DeterministicOptimizer):
    """Lossy adapter used through ``run_with_recovery``: the transform is the
    compacted conversation JSON, the stored original is the full conversation."""

    name = "conversation_context"
    version = "1.0.0"
    loss_class = LossClass.REVERSIBLE_LOSSY
    content_types = frozenset({"text/plain"})
    recovery_compatibility_version = "1.0.0"

    def __init__(self, compacted: str, compacted_turns: int) -> None:
        self._compacted = compacted
        self._compacted_turns = compacted_turns

    def supports(self, context: OptimizationContext, content: Any) -> bool:
        return isinstance(content, str)

    def _transform(self, context: Any, text: str, *, over_budget: Any) -> TransformOutcome:
        return TransformOutcome(
            text=self._compacted,
            facts=(("compacted_turns", self._compacted_turns),),
        )


def conversation_settings() -> ConversationContextSettings:
    return ConversationContextSettings()


class ConversationContextManager:
    """Stateful holder for the recovery store, ledger and audit log."""

    def __init__(
        self,
        settings: ConversationContextSettings | None = None,
        *,
        budgets: BudgetsConfig | None = None,
        store: RecoveryStore | None = None,
        tenant_id: str | None = None,
        request_id: str = "conversation",
        savings_sink: SavingsSink | None = None,
        audit_capacity: int = 256,
    ) -> None:
        self.settings = settings or ConversationContextSettings()
        self.budgets = budgets or BudgetsConfig()
        self.store = store
        self.tenant_id = tenant_id
        self.request_id = request_id
        self.savings_sink = savings_sink
        self.ledger: list[dict[str, Any]] = []
        self.audit_log: list[dict[str, Any]] = []
        self._audit_capacity = max(1, audit_capacity)

    # -- savings ---------------------------------------------------------

    def _record_saving(
        self,
        bucket: str,
        *,
        tokens_before: int,
        tokens_after: int,
        request_id: str,
        provider: str | None,
        model: str | None,
        recovery_ref: str | None,
    ) -> None:
        entry = {
            "bucket": bucket,
            "request_id": request_id,
            "provider": provider,
            "model": model,
            "tokens_before": tokens_before,
            "tokens_after": tokens_after,
            "tokens_saved": max(0, tokens_before - tokens_after),
            "recovery_ref": recovery_ref,
        }
        self.ledger.append(entry)
        if self.savings_sink is not None:
            try:
                self.savings_sink(entry)
            except Exception:  # noqa: BLE001 - a ledger sink never breaks the request
                pass

    def savings_by_bucket(self) -> dict[str, int]:
        totals: dict[str, int] = {bucket: 0 for bucket in LEDGER_BUCKETS}
        for entry in self.ledger:
            bucket = str(entry.get("bucket"))
            totals[bucket] = totals.get(bucket, 0) + int(entry.get("tokens_saved", 0))
        return totals

    # -- original turn retrieval ----------------------------------------

    def original(self, recovery_ref: str, tenant_id: str | None = None) -> list[dict[str, Any]]:
        """The complete original turns behind a summary, per retention policy."""

        if self.store is None:
            raise ValueError("no recovery store configured")
        tenant = tenant_id or self.tenant_id
        if not tenant:
            raise ValueError("tenant_id is required")
        stored = self.store.get(tenant, recovery_ref)
        parsed = json.loads(stored.content)
        if not isinstance(parsed, list):
            raise ValueError("recovery object is not a conversation")
        return [dict(m) for m in parsed if isinstance(m, dict)]

    def _remember_audit(self, audit: dict[str, Any]) -> None:
        self.audit_log.append(copy.deepcopy(audit))
        if len(self.audit_log) > self._audit_capacity:
            del self.audit_log[: len(self.audit_log) - self._audit_capacity]

    # -- main entry ------------------------------------------------------

    def manage(
        self,
        messages: Sequence[Any],
        *,
        provider: str | None = None,
        model: str | None = None,
        budget_tokens: int | None = None,
        tenant_id: str | None = None,
        request_id: str | None = None,
    ) -> ConversationOutcome:
        rid = request_id or self.request_id
        original = [copy.deepcopy(dict(m)) for m in messages if isinstance(m, dict)]
        settings = self.settings
        audit: dict[str, Any] = {
            "enabled": settings.enabled,
            "provider": provider,
            "model": model,
            "request_id": rid,
            "summary_provenance": SUMMARY_PROVENANCE,
            "model_assisted_requested": settings.model_assisted_summary,
            "model_assisted_used": False,
            "provider_calls": False,
            "compaction_applied": False,
            "compacted_turn_ids": [],
            "preserved_facts": [],
            "duplicates": [],
            "recovery_ref": None,
            "tokens_before": conversation_tokens(original),
            "tokens_after": conversation_tokens(original),
            "tokens_saved": 0,
        }
        if not settings.enabled:
            self._remember_audit(audit)
            return ConversationOutcome(
                messages=original,
                applied=False,
                reason="disabled",
                recovery_ref=None,
                audit=audit,
            )

        last_bp = protected_prefix_end(original)
        audit["protected_prefix_end"] = last_bp
        window = model_context_window(provider, model, settings.context_window_overrides)
        effective = effective_budget(
            provider,
            model,
            budget_tokens=budget_tokens,
            reserve_tokens=settings.reserve_tokens,
            overrides=settings.context_window_overrides,
        )
        audit["context_window"] = window
        audit["budget_tokens"] = effective
        protected = frozenset(
            index
            for index, message in enumerate(original)
            if is_protected_message(message, index, last_bp)
        )
        audit["protected_turn_ids"] = [turn_id(i) for i in sorted(protected)]

        # 1. lossless duplicate elision, strictly after the cache prefix.
        manifest = find_duplicate_turns(original, start_index=last_bp + 1, immutable=protected)
        work = apply_dedup(original, manifest) if manifest else copy.deepcopy(original)
        tokens_after_dedup = conversation_tokens(work)
        audit["duplicates"] = manifest
        audit["tokens_after_dedup"] = tokens_after_dedup
        dedup_saved = audit["tokens_before"] - tokens_after_dedup
        if manifest and dedup_saved > 0:
            self._record_saving(
                "dedup",
                tokens_before=audit["tokens_before"],
                tokens_after=tokens_after_dedup,
                request_id=rid,
                provider=provider,
                model=model,
                recovery_ref=None,
            )

        # 2. budget-driven summary compaction (lossy, needs a recovery object).
        plan = plan_compaction(
            work,
            budget_tokens=effective,
            protected=protected,
            keep_recent_turns=settings.keep_recent_turns,
        )
        if not plan:
            reason = "applied_dedup_lossless" if manifest else "within_budget"
            audit["tokens_after"] = tokens_after_dedup
            audit["tokens_saved"] = dedup_saved
            self._remember_audit(audit)
            return ConversationOutcome(
                messages=work,
                applied=bool(manifest),
                reason=reason,
                recovery_ref=None,
                audit=audit,
            )

        compacted = [(turn_id(i), work[i]) for i in plan]
        preserved: list[dict[str, Any]] = []
        for index in plan:
            preserved.extend(extract_preserved_facts(work[index], index=index))
        audit["compacted_turn_ids"] = [tid for tid, _m in compacted]
        audit["preserved_facts"] = preserved

        preset = set(plan)
        summary = build_summary(
            compacted, preserved, recovery_ref=None, max_chars=settings.summary_max_chars
        )
        compacted_messages: list[dict[str, Any]] = []
        inserted = False
        for index, message in enumerate(work):
            if index in preset:
                if not inserted:
                    compacted_messages.append(summary)
                    inserted = True
                continue
            compacted_messages.append(message)
        tokens_after = conversation_tokens(compacted_messages)
        expected_savings = audit["tokens_before"] - tokens_after
        audit["tokens_after"] = tokens_after
        audit["tokens_saved"] = max(0, expected_savings)
        audit["summary_turn_id"] = turn_id(plan[0])

        if expected_savings < self.budgets.minimum_expected_token_savings:
            audit["not_applied_reason"] = "below_minimum_savings"
            reason = "applied_dedup_lossless" if manifest else "below_minimum_savings"
            self._remember_audit(audit)
            return ConversationOutcome(
                messages=work,
                applied=bool(manifest),
                reason=reason,
                recovery_ref=None,
                audit=audit,
                evidence_preview=compacted_messages,
            )

        tenant = tenant_id or self.tenant_id
        if self.store is None or not tenant:
            audit["not_applied_reason"] = "recovery_unavailable"
            reason = "applied_dedup_lossless" if manifest else "recovery_unavailable"
            self._remember_audit(audit)
            return ConversationOutcome(
                messages=work,
                applied=bool(manifest),
                reason=reason,
                recovery_ref=None,
                audit=audit,
                evidence_preview=compacted_messages,
            )

        original_json = json.dumps(original, ensure_ascii=False, sort_keys=True)
        compacted_json = json.dumps(compacted_messages, ensure_ascii=False, sort_keys=True)
        selector = _ConversationCompactor(compacted_json, len(plan))
        context = OptimizationContext(
            tenant_id=tenant,
            request_id=rid,
            provider=provider,
            model=model,
            workload="conversation_context",
            query=None,
            token_budget=effective,
            cache_sensitive=last_bp >= 0,
            content_type="text/plain",
            metadata={"turns": len(original)},
        )
        run = run_with_recovery(
            selector,
            context,
            original_json,
            store=self.store,
            tenant_id=tenant,
            ttl_seconds=settings.ttl_seconds,
        )
        if run.recovery_ref is None:
            recovery_reason = str(run.metadata.get("recovery_reason") or "")
            reason = (
                "not_smaller_than_sources"
                if recovery_reason == "expanded_output"
                else "recovery_unavailable"
            )
            if manifest:
                reason = "applied_dedup_lossless"
            audit["not_applied_reason"] = reason
            self._remember_audit(audit)
            return ConversationOutcome(
                messages=work,
                applied=bool(manifest),
                reason=reason,
                recovery_ref=None,
                audit=audit,
                evidence_preview=compacted_messages,
            )

        # Label the summary with its recovery reference now that one exists.
        final_json = run.content if isinstance(run.content, str) else compacted_json
        final_messages = [dict(m) for m in json.loads(final_json) if isinstance(m, dict)]
        labelled = build_summary(
            compacted,
            preserved,
            recovery_ref=run.recovery_ref,
            max_chars=settings.summary_max_chars,
        )
        for index, message in enumerate(final_messages):
            if is_summary_message(message):
                final_messages[index] = labelled
                break
        tokens_final = conversation_tokens(final_messages)
        audit["recovery_ref"] = run.recovery_ref
        audit["compaction_applied"] = True
        audit["tokens_after"] = tokens_final
        audit["tokens_saved"] = max(0, audit["tokens_before"] - tokens_final)
        self._record_saving(
            "compression",
            tokens_before=tokens_after_dedup,
            tokens_after=tokens_final,
            request_id=rid,
            provider=provider,
            model=model,
            recovery_ref=run.recovery_ref,
        )
        self._remember_audit(audit)
        return ConversationOutcome(
            messages=final_messages,
            applied=True,
            reason="applied_summary_compaction",
            recovery_ref=run.recovery_ref,
            audit=audit,
        )

    def status(self) -> dict[str, Any]:
        s = self.settings
        return {
            "enabled": s.enabled,
            "keep_recent_turns": s.keep_recent_turns,
            "summary_max_chars": s.summary_max_chars,
            "reserve_tokens": s.reserve_tokens,
            "context_window_overrides": dict(s.context_window_overrides),
            "model_assisted_summary": s.model_assisted_summary,
            "provider_calls": False,
            "audit_entries": len(self.audit_log),
            "savings_by_bucket": self.savings_by_bucket(),
        }
