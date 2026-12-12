"""SC-T8-03: opt-in per-seat distillation capture feeding team memory.

P-4 already ships gateway-level capture (``intelligence/distillation``):
opt-in per ``tenant:route``, phase-17 redaction before digesting, FS-011
metadata-only store, ``training_authorized`` pinned False. What Tier 8
adds is the *seat* scope: capture decisions keyed by seat identity
(derived from the validated seat key, never client input), on top of the
seat's own telemetry — successful finalized requests only.

Consent model (the register's proof bar):

- **Per-seat consent flag is required.** A seat whose manifest does not
  declare ``distillation_consent: true`` is never captured, even when the
  gateway tenant:route scope matches. Consent is stamped at launch and
  carried on the capture input; an unstamped input refuses ``no_consent``.
- **Gateway opt-in still applies.** ``distillation.enabled`` and the
  ``tenant:route`` scope gate exactly as P-4 decides them; this module
  reuses ``plan_capture`` for the decision and never re-implements it.
- **Redacted export only.** Captured pairs carry phase-17-redacted texts
  plus sha256 digests. The team-memory feed (ADR-001 shared project
  memory) receives digest+reference rows only — content fields are
  refused by ``memory_feed_row`` rather than laundered under new names.

Boundary discipline (T1): this module is plugin-owned and imports no
gateway module at module level. The P-4 decision arrives as an injected
``CapturePlanner`` callable; the gateway adapter in ``seat_cli`` wires
``intelligence.distillation.plan_capture`` at the seam.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

#: Seat-metadata key carrying the launch-time consent stamp.
CONSENT_KEY = "distillation_consent"

#: Team-memory feed source tag (ADR-001 shared project memory consumer).
MEMORY_FEED_SOURCE = "seat-distillation"

class SeatCaptureReason(StrEnum):
    """Closed set of per-seat capture decisions (P-4 reasons pass through)."""

    CAPTURED = "captured"
    NO_CONSENT = "no_consent"
    DISABLED = "disabled"
    OUT_OF_SCOPE = "out_of_scope"
    EMPTY_CONTENT = "empty_content"
    UPSTREAM_FAILED = "upstream_failed"

@dataclass(frozen=True, slots=True)
class SeatCaptureInput:
    """One finalized seat request considered for distillation."""

    seat_id: str
    tenant_id: str
    route: str
    model: str
    logical_request_id: str
    prompt_text: str
    response_text: str
    succeeded: bool = True
    consent: bool = False

@dataclass(frozen=True, slots=True)
class SeatCapturedPair:
    """Capture outcome: redacted texts for the storage owner, digests for
    memory. ``gateway_reason`` preserves the P-4 decision verbatim."""

    reason: SeatCaptureReason
    seat_id: str
    prompt_digest: str | None = None
    response_digest: str | None = None
    prompt_text: str | None = None
    response_text: str | None = None
    gateway_reason: str | None = None
    refusals: tuple[str, ...] = field(default_factory=tuple)

    @property
    def captured(self) -> bool:
        return self.reason is SeatCaptureReason.CAPTURED

def consent_from_metadata(metadata: Mapping[str, str] | None) -> bool:
    """Read the launch-time consent stamp from seat metadata."""
    return bool(metadata) and (metadata or {}).get(CONSENT_KEY) == "true"

def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

#: Gateway P-4 planner shape: (capture-like object) -> pair-like object
#: with ``reason``/digests/texts. Duck-typed at the adapter seam.
CapturePlanner = Callable[[Any], Any]

def plan_seat_capture(
    capture: SeatCaptureInput, *, gateway_plan: CapturePlanner
) -> SeatCapturedPair:
    """Decide one seat capture: consent first, then the P-4 gateway gate.

    Consent is checked before the gateway planner runs, so a
    non-consenting seat's content is never even handed to the planner.
    """
    if not capture.consent:
        return SeatCapturedPair(
            reason=SeatCaptureReason.NO_CONSENT,
            seat_id=capture.seat_id,
            refusals=("distillation consent not stamped for this seat",),
        )
    decided = gateway_plan(capture)
    gateway_reason = str(getattr(decided, "reason", ""))
    reason_text = getattr(decided.reason, "value", gateway_reason) if decided else ""
    mapping = {
        "captured": SeatCaptureReason.CAPTURED,
        "disabled": SeatCaptureReason.DISABLED,
        "out_of_scope": SeatCaptureReason.OUT_OF_SCOPE,
        "empty_content": SeatCaptureReason.EMPTY_CONTENT,
        "upstream_failed": SeatCaptureReason.UPSTREAM_FAILED,
    }
    reason = mapping.get(str(reason_text), SeatCaptureReason.OUT_OF_SCOPE)
    return SeatCapturedPair(
        reason=reason,
        seat_id=capture.seat_id,
        prompt_digest=getattr(decided, "prompt_digest", None),
        response_digest=getattr(decided, "response_digest", None),
        prompt_text=getattr(decided, "prompt_text", None),
        response_text=getattr(decided, "response_text", None),
        gateway_reason=str(reason_text) or None,
    )

def memory_feed_row(pair: SeatCapturedPair) -> dict[str, Any]:
    """The ADR-001 team-memory row for one captured pair.

    References and digests only — never content. A captured pair whose
    texts leaked into the row shape is impossible by construction here:
    the row is built field-by-field from digests.
    """
    if not pair.captured:
        raise ValueError("only captured pairs feed team memory")
    return {
        "source": MEMORY_FEED_SOURCE,
        "seat_id": pair.seat_id,
        "kind": "distillation_capture",
        "prompt_digest": pair.prompt_digest,
        "response_digest": pair.response_digest,
        "gateway_reason": pair.gateway_reason,
    }

def export_seat_captures(
    pairs: Iterable[SeatCapturedPair],
) -> dict[str, Any]:
    """Redacted export document: consenting captures only, digests not text.

    Refused pairs are counted by reason (never dropped silently); the
    export itself carries no prompt/response text — digests only.
    """
    rows: list[dict[str, Any]] = []
    refused: dict[str, int] = {}
    for pair in pairs:
        if not pair.captured:
            refused[pair.reason.value] = refused.get(pair.reason.value, 0) + 1
            continue
        rows.append(memory_feed_row(pair))
    return {
        "format": 1,
        "source": MEMORY_FEED_SOURCE,
        "rows": rows,
        "row_count": len(rows),
        "refused_counts": dict(sorted(refused.items())),
        "carries_content": False,
    }

__all__ = [
    "CONSENT_KEY",
    "MEMORY_FEED_SOURCE",
    "CapturePlanner",
    "SeatCaptureInput",
    "SeatCaptureReason",
    "SeatCapturedPair",
    "consent_from_metadata",
    "export_seat_captures",
    "memory_feed_row",
    "plan_seat_capture",
]
