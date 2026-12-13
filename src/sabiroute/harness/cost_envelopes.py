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
    status: str = "open"  # open | held | released | settled
    # Reservation accounting (SC-T8-06 second half): the hold against
    # the reserve, and actuals drawn against it. ``held_micro_usd``
    # is the in-flight reservation; ``drawn_micro_usd`` is settled
    # spend attributed to this envelope. Available = reserve - held
    # - drawn, never negative by construction (draws refuse).
    held_micro_usd: int = 0
    drawn_micro_usd: int = 0

    def available_micro_usd(self) -> int:
        """Reserve still free to hold: reserve - held - drawn."""
        return (self.reserve_micro_usd - self.held_micro_usd
                - self.drawn_micro_usd)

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
            "held_micro_usd": self.held_micro_usd,
            "drawn_micro_usd": self.drawn_micro_usd,
            "available_micro_usd": self.available_micro_usd(),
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
            held_micro_usd=int(data.get("held_micro_usd") or 0),
            drawn_micro_usd=int(data.get("drawn_micro_usd") or 0),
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

# --- reservation accounting (SC-T8-06 second half) ---------------------------
#
# Lifecycle: open --hold--> held --release--> open
#            held/open --draw--> (drawn grows, hold converts)
#            any live --settle--> settled (terminal; holds zeroed)
#
# Invariants: a hold never exceeds available reserve; a draw never
# exceeds held (you cannot settle spend you never reserved); a
# release never exceeds held; settle zeroes the hold and leaves
# drawn as the envelope's actuals. Every illegal move refuses
# with a typed code naming the envelope.

def _live(env: CostEnvelope, action: str) -> None:
    if env.status == "settled":
        raise EnvelopeRefused(
            "envelope_settled",
            f"envelope {env.envelope_id} is settled; {action} refused "
            "(settled envelopes are terminal history)",
            envelope_id=env.envelope_id)

def _amount(value: Any, action: str) -> int:
    micro = _to_micro_usd(value)
    if micro <= 0:
        raise EnvelopeRefused(
            "usage",
            f"{action} requires a positive amount; got {value!r}")
    return micro

def plan_hold(env: CostEnvelope, *, amount_usd: Any) -> CostEnvelope:
    """Reserve ``amount`` of the envelope's still-available reserve."""
    _live(env, "hold")
    amount = _amount(amount_usd, "hold")
    available = env.available_micro_usd()
    if amount > available:
        raise EnvelopeRefused(
            "insufficient_reserve",
            f"hold of {amount} micro-USD exceeds available reserve "
            f"{available} on envelope {env.envelope_id} "
            f"(reserve {env.reserve_micro_usd}, held {env.held_micro_usd}, "
            f"drawn {env.drawn_micro_usd})",
            envelope_id=env.envelope_id)
    from dataclasses import replace

    return replace(env, held_micro_usd=env.held_micro_usd + amount,
                   status="held")

def plan_draw(env: CostEnvelope, *, amount_usd: Any) -> CostEnvelope:
    """Settle ``amount`` of actual spend against the current hold."""
    _live(env, "draw")
    amount = _amount(amount_usd, "draw")
    if amount > env.held_micro_usd:
        raise EnvelopeRefused(
            "draw_exceeds_hold",
            f"draw of {amount} micro-USD exceeds held "
            f"{env.held_micro_usd} on envelope {env.envelope_id}; "
            "hold before you draw",
            envelope_id=env.envelope_id)
    from dataclasses import replace

    return replace(env, held_micro_usd=env.held_micro_usd - amount,
                   drawn_micro_usd=env.drawn_micro_usd + amount,
                   status="held" if env.held_micro_usd - amount > 0
                   else "open")

def plan_release(env: CostEnvelope, *, amount_usd: Any) -> CostEnvelope:
    """Return ``amount`` of the hold back to the available reserve."""
    _live(env, "release")
    amount = _amount(amount_usd, "release")
    if amount > env.held_micro_usd:
        raise EnvelopeRefused(
            "release_exceeds_hold",
            f"release of {amount} micro-USD exceeds held "
            f"{env.held_micro_usd} on envelope {env.envelope_id}",
            envelope_id=env.envelope_id)
    from dataclasses import replace

    remaining = env.held_micro_usd - amount
    return replace(env, held_micro_usd=remaining,
                   status="held" if remaining > 0 else "open")

def plan_settle(env: CostEnvelope) -> CostEnvelope:
    """Close the envelope: zero the hold, keep drawn as actuals."""
    _live(env, "settle")
    from dataclasses import replace

    return replace(env, held_micro_usd=0, status="settled")

def reservation_account(
    envelopes: list[CostEnvelope],
) -> dict[str, Any]:
    """Mission-wide reservation roll-up over live envelopes.

    ``committed`` = held + drawn across non-settled envelopes;
    ``available`` = reserve − committed. Settled envelopes report
    their drawn actuals separately and never count as available.
    """
    live = [e for e in envelopes or [] if e.status != "settled"]
    settled = [e for e in envelopes or [] if e.status == "settled"]
    return {
        "live_envelopes": len(live),
        "reserve_micro_usd": sum(e.reserve_micro_usd for e in live),
        "held_micro_usd": sum(e.held_micro_usd for e in live),
        "drawn_micro_usd": sum(e.drawn_micro_usd for e in live),
        "available_micro_usd": sum(e.available_micro_usd() for e in live),
        "settled_envelopes": len(settled),
        "settled_drawn_micro_usd": sum(e.drawn_micro_usd for e in settled),
    }

__all__ = [
    "WARN_FRACTION",
    "CostEnvelope",
    "EnvelopeRefused",
    "EnvelopeVerdict",
    "judge_envelope",
    "plan_breaker",
    "plan_draw",
    "plan_envelope",
    "plan_hold",
    "plan_release",
    "plan_settle",
    "reservation_account",
]
