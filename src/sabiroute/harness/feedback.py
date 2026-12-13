"""SC-T8-07: evidence-driven routing feedback.

Bridges the harness plane to SabiRoute's outcome plane: a verified
proof receipt (SC-T6-08) for a run whose observed model is not
divergent (SC-T8-11) becomes one outcome record through the existing
``outcomes.record()`` path — closed enums, metadata-only, idempotent
per (logical_request_id, source). Divergent runs are excluded from
routing feedback (producer side of the T8-11 contract); unverified
receipts are refused and never recorded.

Callers join evidence -> outcome via the result's receipt_id; the
closed wire schema is never widened.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol


class _OutcomeEngine(Protocol):
    def begin(self) -> Any: ...

@dataclass(frozen=True)
class FeedbackRefusal:
    """A receipt that cannot feed routing feedback, with named reason."""

    code: str
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}

@dataclass(frozen=True)
class FeedbackResult:
    """Outcome of one feedback attempt (recorded or refused, never raised)."""

    recorded: bool
    outcome_id: str | None = None
    receipt_id: str | None = None
    refusal: FeedbackRefusal | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "recorded": self.recorded,
            "outcome_id": self.outcome_id,
            "receipt_id": self.receipt_id,
            "refusal": self.refusal.as_dict() if self.refusal else None,
        }

def _refuse(code: str, reason: str) -> FeedbackResult:
    return FeedbackResult(recorded=False, refusal=FeedbackRefusal(code, reason))

def feedback_from_receipt(
    engine: Any,
    *,
    logical_request_id: str,
    receipt: Any,
    verification: Any,
    divergence: dict[str, Any] | None,
    outcome: str = "success",
    error_class: str | None = None,
    user_signal: str | None = None,
    source: str = "sabicrew",
    recorded_at: datetime | None = None,
) -> FeedbackResult:
    """Record one verified, non-divergent receipt as routing feedback.

    Refusals precede any write, in gate order: unverified receipt,
    divergent run, then the outcome plane's own validation via
    ``outcomes.record`` (whose OutcomeError kinds are mapped to codes).
    """
    # Gate 1 — evidence: only verified receipts feed routing (T6-08).
    ok = getattr(verification, "ok", None)
    if ok is not True:
        mismatches = getattr(verification, "mismatches", ()) or ()
        detail = ", ".join(mismatches) if mismatches else "no verification"
        return _refuse("not_verified", f"receipt verification failed: {detail}")
    receipt_id = getattr(receipt, "receipt_id", "") or getattr(receipt, "digest", "")
    if not receipt_id:
        return _refuse("not_verified", "receipt carries no digest identity")
    # Gate 2 — honesty: divergent model runs excluded (T8-11 producer).
    state = (divergence or {}).get("state")
    if state == "divergent":
        return _refuse(
            "divergent_model",
            "seat ran a model other than claimed ("
            f"claimed={ (divergence or {}).get('claimed_model')!r}, "
            f"observed={ (divergence or {}).get('observed_models')!r}); "
            "divergent runs never feed routing feedback",
        )
    if state not in ("matching", "unknown", None):
        return _refuse("divergence_unknown_state", f"unknown divergence state {state!r}")
    if state == "unknown":
        return _refuse(
            "divergence_unknown",
            "no observed-model evidence for this run; refusing to coach "
            "routing on unverified model identity",
        )
    if outcome == "success" and error_class is not None:
        return _refuse("invalid_feedback", "success outcome cannot carry error_class")
    # Write through the one outcome path.
    from .. import outcomes as _outcomes

    # The outcome wire schema is closed (normalize reads an allowlist);
    # receipt identity travels in source suffixing is NOT possible, so
    # the receipt id is bound via the caller-visible result instead and
    # remains retrievable per logical request through records_for().
    payload: dict[str, Any] = {
        "logical_request_id": logical_request_id,
        "source": source,
        "outcome": outcome,
        "error_class": error_class,
        "user_signal": user_signal,
    }
    if recorded_at is not None:
        payload["recorded_at"] = recorded_at.isoformat()
    try:
        _status, row = _outcomes.record(engine, payload=payload)
    except _outcomes.OutcomeError as exc:
        return _refuse(getattr(exc, "kind", "outcome_refused"),
                       f"outcome plane refused: {exc}")
    return FeedbackResult(
        recorded=True,
        outcome_id=str(row.get("outcome_id")),
        receipt_id=receipt_id,
    )

__all__ = [
    "FeedbackRefusal",
    "FeedbackResult",
    "feedback_from_receipt",
]
