"""Base optimizer implementation of the contract (spec §3.3, §9 SCIE-04).

Every deterministic optimizer in this package extends
:class:`DeterministicOptimizer`:

* the input is never mutated — a pure ``_transform`` returns new text;
* budgets (input bytes, execution time) are checked before and after the
  transform and on every budget tick;
* **any** failure — validation, budget, exception — returns the original
  input unchanged, with the failure recorded in ``metadata`` and the
  explanation (spec §11.2: "Optimizer timeout ⇒ return original",
  "Validation fails ⇒ return original", "Optimizer exception ⇒ return
  original");
* the descriptor declares the optimizer id and version, determinism, loss
  class, budgets, supported content types, failure policy and recovery
  compatibility version.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..contracts import (
    FailurePolicy,
    LossClass,
    OptimizationContext,
    OptimizationResult,
    OptimizerDescriptor,
)

_WS = " \t\r\n"


def token_estimate_text(text: str) -> int:
    """Conservative deterministic token estimate for a text segment.

    A plain UTF-8 byte upper bound — the same family as
    ``security.budgets.estimate_input_tokens`` — so "tokens saved" cannot
    disagree with the reservation layer. Overridable via
    ``OptimizationContext.metadata['token_estimator']``.
    """

    return len(text.encode("utf-8"))


TokenEstimate = Callable[[str], int]


def estimator_for(context: OptimizationContext) -> TokenEstimate:
    """The estimator the context carries, or the conservative default."""

    candidate = context.metadata.get("token_estimator")
    if callable(candidate):
        return candidate  # type: ignore[no-any-return]
    return token_estimate_text


@dataclass(frozen=True)
class TransformOutcome:
    """What a pure ``_transform`` returns. New text, never the same object."""

    text: str
    facts: tuple[tuple[str, int], ...] = ()
    notes: tuple[str, ...] = ()
    metadata: dict[str, Any] | None = None
    warnings: tuple[str, ...] = ()


class InvalidTransform(ValueError):
    """Validation failed after a transform: the original must be returned."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class DeterministicOptimizer:
    """Shared machinery; subclasses provide the declaration and ``_transform``.

    Stateless: no instance attribute is ever written by ``optimize``.
    """

    name: str = ""
    version: str = "1.0.0"
    loss_class: LossClass = LossClass.LOSSLESS
    content_types: frozenset[str] = frozenset()
    max_execution_time_ms: int = 150
    max_input_bytes: int = 8_388_608
    failure_policy: FailurePolicy = FailurePolicy.SKIP
    conflicts_with: frozenset[str] = frozenset()
    recovery_compatibility_version: str | None = None

    def descriptor(self) -> OptimizerDescriptor:
        return OptimizerDescriptor(
            name=self.name,
            version=self.version,
            loss_class=self.loss_class,
            deterministic=True,
            max_execution_time_ms=self.max_execution_time_ms,
            max_input_bytes=self.max_input_bytes,
            supported_content_types=self.content_types,
            failure_policy=self.failure_policy,
            conflicts_with=self.conflicts_with,
            recovery_compatibility_version=self.recovery_compatibility_version,
        )

    def supports(self, context: OptimizationContext, content: Any) -> bool:
        """Shape and content-type check only; the type comes from the caller."""

        return isinstance(content, str) and context.content_type in self.content_types

    # -- overridable pieces -------------------------------------------------

    def _validate(self, original: str, transformed: str) -> None:
        """Raise :class:`InvalidTransform` when ``transformed`` is not valid.

        Subclasses override; the default accepts any text.
        """

    def _transform(
        self,
        context: OptimizationContext,
        text: str,
        *,
        over_budget: Callable[[], bool],
    ) -> TransformOutcome:
        raise NotImplementedError

    # -- the template method ------------------------------------------------

    def _original_result(
        self,
        context: OptimizationContext,
        original: Any,
        *,
        estimate: TokenEstimate,
        failure: str,
        reason: str,
        warnings: list[str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> OptimizationResult:
        from .explanations import unchanged_explanation

        # Token estimation only operates on text; a non-string original is
        # returned unchanged and its estimate is taken over its repr purely
        # for sizing, never used as content.
        estimate_original = estimate(original if isinstance(original, str) else str(original))
        metadata: dict[str, Any] = {
            "deterministic": True,
            "loss_class": self.loss_class.value,
            "version": self.version,
            "failure": failure,
            "reason": reason,
        }
        if extra:
            metadata.update(extra)
        return OptimizationResult(
            content=original,
            applied=False,
            optimizer=self.name,
            strategy=self.loss_class.value,
            original_token_estimate=estimate_original,
            optimized_token_estimate=estimate_original,
            recovery_ref=None,
            reversible=self.loss_class is not LossClass.IRREVERSIBLE_LOSSY,
            recovery_object_version=None,
            change_explanation=unchanged_explanation(self.name, self.version, reason),
            warnings=list(warnings or ()),
            metadata=metadata,
        )

    def optimize_sync(
        self,
        context: OptimizationContext,
        content: Any,
        *,
        recovery_ref: str | None = None,
        _clock: Callable[[], float] = time.perf_counter,
    ) -> OptimizationResult:
        """Synchronous body of :meth:`optimize`. Never raises, never mutates."""

        from .explanations import facts_from_mapping, render_explanation

        estimate = estimator_for(context)
        if not isinstance(content, str):
            # Failed validation returns the original object unchanged,
            # whatever its type (never a stringification).
            return self._original_result(
                context,
                content,
                estimate=estimate,
                failure="unsupported",
                reason="content_not_text",
            )
        original = content
        if not self.supports(context, original):
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="unsupported",
                reason=f"content_type:{context.content_type}",
            )
        size_bytes = len(original.encode("utf-8"))
        if size_bytes > self.max_input_bytes:
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="budget_exceeded",
                reason="max_input_bytes",
                extra={"input_bytes": size_bytes, "max_input_bytes": self.max_input_bytes},
            )
        effective_ms = min(self.max_execution_time_ms, context_budget_ms(context))
        started = _clock()
        budget_seconds = effective_ms / 1000.0

        def over_budget() -> bool:
            return (_clock() - started) > budget_seconds

        try:
            outcome = self._transform(context, original, over_budget=over_budget)
        except InvalidTransform as exc:
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="validation",
                reason=exc.code,
            )
        except Exception as exc:  # noqa: BLE001 - degrade boundary (§11.2)
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="exception",
                reason=type(exc).__name__,
            )
        if over_budget():
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="budget_exceeded",
                reason="max_execution_time_ms",
                extra={"max_execution_time_ms": effective_ms},
            )
        transformed = outcome.text
        if transformed == original:
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="none",
                reason="no_reduction",
                warnings=list(outcome.warnings),
            )
        # A transform may only shrink. Expansion is refused, not shipped.
        if len(transformed.encode("utf-8")) > size_bytes:
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="validation",
                reason="expanded_output",
                warnings=list(outcome.warnings),
            )
        try:
            self._validate(original, transformed)
        except InvalidTransform as exc:
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="validation",
                reason=exc.code,
            )
        except Exception as exc:  # noqa: BLE001 - validator failure = validation
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="validation",
                reason=type(exc).__name__,
            )
        if over_budget():
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="budget_exceeded",
                reason="max_execution_time_ms",
            )

        if self.loss_class is LossClass.LOSSLESS:
            recovery_ref = None
        elif recovery_ref is None and self.loss_class is LossClass.REVERSIBLE_LOSSY:
            # §6.5 rule 1: no lossy transformation without a valid recovery
            # object. The caller (phase 68's recovery store) supplies the
            # reference; without one the optimizer returns the original.
            return self._original_result(
                context,
                original,
                estimate=estimate,
                failure="recovery_unavailable",
                reason="recovery_ref_required_for_lossy",
                warnings=list(outcome.warnings),
            )

        estimate_original = estimate(original)
        estimate_optimized = estimate(transformed)
        facts = facts_from_mapping(dict(outcome.facts))
        explanation = render_explanation(self.name, self.version, facts, notes=outcome.notes)
        metadata: dict[str, Any] = {
            "deterministic": True,
            "loss_class": self.loss_class.value,
            "version": self.version,
            "failure": "none",
            "reason": "applied",
            "input_bytes": size_bytes,
            "output_bytes": len(transformed.encode("utf-8")),
            "facts": dict(facts),
        }
        if outcome.metadata:
            metadata.update(outcome.metadata)
        return OptimizationResult(
            content=transformed,
            applied=True,
            optimizer=self.name,
            strategy=self.loss_class.value,
            original_token_estimate=estimate_original,
            optimized_token_estimate=estimate_optimized,
            recovery_ref=recovery_ref if self.loss_class is not LossClass.LOSSLESS else None,
            reversible=self.loss_class is not LossClass.IRREVERSIBLE_LOSSY,
            recovery_object_version=(
                self.recovery_compatibility_version
                if self.loss_class is not LossClass.LOSSLESS
                else None
            ),
            change_explanation=explanation,
            warnings=list(outcome.warnings),
            metadata=metadata,
        )

    async def optimize(self, context: OptimizationContext, content: Any) -> OptimizationResult:
        """The contract entry point. Async wrapper over the pure sync path."""

        return self.optimize_sync(context, content)


def context_budget_ms(context: OptimizationContext) -> int:
    """The caller's max optimization budget from ``context.metadata``.

    ``None`` or absent means "no caller override": the optimizer's own
    declared budget applies. A non-positive or non-int value is ignored here
    (config validation rejects those at the config layer).
    """

    raw = context.metadata.get("max_optimization_ms")
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        return 1_000_000_000
    return raw


def clip_whitespace(text: str) -> bool:
    """True when the text is non-empty after stripping ASCII whitespace."""

    return bool(text.strip(_WS))
