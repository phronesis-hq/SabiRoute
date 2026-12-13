"""SC-T8-06 (enforcement slice): task-level cost envelopes + budget breaker.

Per-seat ceilings already exist (``check_budget`` in
``seat_routing`` — the gateway refuses routing at/above the cap).
What was missing is the *task-level* envelope: an estimate +
reservation per mission/task, monitored against spend evidence,
with a breaker that trips (parks the seat) when the envelope is
breached rather than letting spend run on.

This core is the pure decision layer, mirroring ``watchdog``:

- :func:`plan_envelope` stamps an envelope row (estimate +
  reserve in micro-USD, fail-closed: no estimate, no envelope);
- :func:`judge_envelope` returns one verdict per envelope for the
  supplied spend evidence — ``ok``, ``warn`` (at/above the warn
  fraction), ``trip`` (at/above the hard cap), ``unknown``
  (no spend evidence for the envelope's seat — never ``ok``,
  never trip on absent evidence);
- :func:`apply_verdict_to_row` mirrors the watchdog helper: the
  caller parks a tripped seat and ledgers the trip.

Spend evidence is the gateway ledger's per-seat charge
(``SeatSpend.charged_micro_usd()``, worst-tier priced — unknown
cost is never free). Envelope rows live in the supervisor state
payload beside missions/leaves (``cost_envelopes`` — no new
tables). This module never routes, never parks, never invents
spend: tripping is the caller's parking action.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

#: Warn fraction of the hard cap, as the breaker/gauge boundary.
WARN_FRACTION = Decimal("0.8")

class EnvelopeRefused(Exception):
    """Typed refusal for cost-envelope operations."""

    def __init__(self, code: str, reason: str, **extra: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.extra = extra

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, **self.extra}

def _stamp(moment: datetime | str | None) -> str:
    if isinstance(moment, str):
        return moment
    return (moment or datetime.now(UTC)).isoformat()

def _to_micro_usd(value: Any) -> int:
    """USD amount (str/Decimal/int/float) -> integer micro-USD.

    Unparseable input maps to 0 so the caller's fail-closed check
    (estimate must be positive) refuses it as ``usage`` rather
    than leaking a ``Decimal`` exception.
    """
    if value is None or value == "":
        return 0
    try:
        dec = Decimal(str(value))
    except Exception:  # noqa: BLE001 - malformed amounts fail closed
        return 0
    return int((dec * Decimal(1_000_000)).to_integral_value())

@dataclass(frozen=True)
class CostEnvelope:
    """One task-level envelope row."""

    envelope_id: str
    mission_id: str
    task_id: str
    seat: str
    estimate_micro_usd: int
    reserve_micro_usd: int
    cap_micro_usd: int
    created_at: str
    status: str = "open"

    def as_dict(self) -> dict[str, Any]:
        return {
            "envelope_id": self.envelope_id,
            "mission_id": self.mission_id,
            "task_id": self.task_id,
            "seat": self.seat,
            "estimate_micro_usd": self.estimate_micro_usd,
            "reserve_micro_usd": self.reserve_micro_usd,
            "cap_micro_usd": self.cap_micro_usd,
            "created_at": self.created_at,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CostEnvelope:
        return cls(
            envelope_id=str(data.get("envelope_id") or ""),
            mission_id=str(data.get("mission_id") or ""),
            task_id=str(data.get("task_id") or ""),
            seat=str(data.get("seat") or ""),
            estimate_micro_usd=int(data.get("estimate_micro_usd") or 0),
            reserve_micro_usd=int(data.get("reserve_micro_usd") or 0),
            cap_micro_usd=int(data.get("cap_micro_usd") or 0),
            created_at=str(data.get("created_at") or ""),
            status=str(data.get("status") or "open"),
        )

def plan_envelope(
    *,
    mission_id: str,
    task_id: str,
    seat: str,
    estimate_usd: Any,
    cap_usd: Any = None,
    reserve_usd: Any = None,
    now: datetime | str | None = None,
) -> CostEnvelope:
    """Validate and stamp an envelope (fail-closed: no estimate, no envelope).

    The hard cap defaults to the estimate; the reservation
    defaults to the full estimate. Refusals (typed): ``usage``
    (missing mission/task/seat/estimate), ``cap_below_estimate``
    is *not* a refusal — an explicit cap below the estimate is a
    legitimate tight envelope, recorded verbatim.
    """
    if not mission_id or not task_id:
        raise EnvelopeRefused(
            "usage", "cost envelope requires --mission and --task")
    if not seat:
        raise EnvelopeRefused("usage", "cost envelope requires --seat")
    estimate = _to_micro_usd(estimate_usd)
    if estimate <= 0:
        raise EnvelopeRefused(
            "usage",
            "cost envelope requires a positive estimate; an envelope "
            "without an estimate would be a fabricated budget")
    cap = _to_micro_usd(cap_usd) if cap_usd is not None else estimate
    reserve = _to_micro_usd(reserve_usd) if reserve_usd is not None else estimate
    stamp = _stamp(now)
    return CostEnvelope(
        envelope_id=f"env:{mission_id}/{task_id}",
        mission_id=mission_id, task_id=task_id, seat=seat,
        estimate_micro_usd=estimate, reserve_micro_usd=reserve,
        cap_micro_usd=cap, created_at=stamp,
    )

@dataclass(frozen=True)
class EnvelopeVerdict:
    """Breaker verdict for one envelope against spend evidence."""

    envelope_id: str
    seat: str
    verdict: str  # ok | warn | trip | unknown
    spend_micro_usd: int | None
    cap_micro_usd: int
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "envelope_id": self.envelope_id,
            "seat": self.seat,
            "verdict": self.verdict,
            "spend_micro_usd": self.spend_micro_usd,
            "cap_micro_usd": self.cap_micro_usd,
            "reason": self.reason,
        }

def judge_envelope(
    envelope: CostEnvelope, *, spend_micro_usd: int | None
) -> EnvelopeVerdict:
    """One breaker verdict. No evidence -> ``unknown``, never ok/trip."""
    if spend_micro_usd is None:
        return EnvelopeVerdict(
            envelope_id=envelope.envelope_id, seat=envelope.seat,
            verdict="unknown", spend_micro_usd=None,
            cap_micro_usd=envelope.cap_micro_usd,
            reason=f"no spend evidence for seat {envelope.seat!r}; "
                   "envelope cannot be judged",
        )
    cap = envelope.cap_micro_usd
    if cap > 0 and spend_micro_usd >= cap:
        verdict = "trip"
        reason = (f"spend {spend_micro_usd} micro-USD >= cap {cap} "
                  f"for envelope {envelope.envelope_id}")
    elif cap > 0 and Decimal(spend_micro_usd) >= Decimal(cap) * WARN_FRACTION:
        verdict = "warn"
        reason = (f"spend {spend_micro_usd} micro-USD at/above "
                  f"{WARN_FRACTION} of cap {cap} "
                  f"for envelope {envelope.envelope_id}")
    else:
        verdict = "ok"
        reason = (f"spend {spend_micro_usd} micro-USD within cap {cap} "
                  f"for envelope {envelope.envelope_id}")
    return EnvelopeVerdict(
        envelope_id=envelope.envelope_id, seat=envelope.seat,
        verdict=verdict, spend_micro_usd=spend_micro_usd,
        cap_micro_usd=cap, reason=reason,
    )

def plan_breaker(
    envelopes: list[CostEnvelope], *, spend_by_seat: dict[str, int | None]
) -> list[EnvelopeVerdict]:
    """Judge every open envelope against per-seat spend evidence."""
    verdicts: list[EnvelopeVerdict] = []
    for env in envelopes or []:
        if env.status != "open":
            continue
        verdicts.append(judge_envelope(
            env, spend_micro_usd=spend_by_seat.get(env.seat)))
    return verdicts

__all__ = [
    "WARN_FRACTION",
    "CostEnvelope",
    "EnvelopeRefused",
    "EnvelopeVerdict",
    "judge_envelope",
    "plan_breaker",
    "plan_envelope",
]
