"""SC-T8-05: intelligent harness/model matching (seat layer).

SabiRoute owns *provider* routing — virtual model -> route
resolution and budgets stay in ``seat_routing.py`` (SC-T8-01) and
the gateway. SC-T8-05 is the layer above routing: given what a
piece of work *needs* (required capabilities, harness kind,
permission posture) and what each seat *offers* (declared
capabilities, harness kind, permission level, budget headroom,
load), decide which seat should take the work — and refuse by
name when no seat qualifies.

The matcher is a pure function over plain rows:

- :func:`plan_match` filters seats by hard requirements
  (``required_harness``, ``required_capabilities``,
  ``min_permission``) — a seat missing any hard requirement is
  out, never ranked in;
- survivors are scored deterministically: capability overlap,
  permission headroom (exact fit beats over-privilege),
  budget headroom, and load (least loaded wins ties);
- if no seat survives, :func:`plan_match` refuses
  ``no_eligible_seat`` naming the requirements that eliminated
  every candidate — it never invents a seat, never duplicates
  gateway routing, and never returns a seat whose evidence
  (capabilities/headroom) is unknown as if it were eligible.

:func:`explain_match` renders one seat's match row (eligible or
the named elimination reasons) for dashboards and CLI output.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: Permission ordering (lowest to highest privilege).
PERMISSION_ORDER = ("read", "write", "exec", "admin")

class MatchingRefused(Exception):
    """Typed refusal for matching decisions."""

    def __init__(self, code: str, reason: str, **extra: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.extra = extra

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, **self.extra}

@dataclass(frozen=True)
class WorkRequirements:
    """What a piece of work needs from a seat."""

    required_capabilities: tuple[str, ...] = ()
    required_harness: str = ""
    min_permission: str = "read"
    budget_usd: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "required_capabilities": list(self.required_capabilities),
            "required_harness": self.required_harness,
            "min_permission": self.min_permission,
            "budget_usd": self.budget_usd,
        }

@dataclass(frozen=True)
class SeatOffer:
    """What one seat declares it can take (evidence-bearing row)."""

    seat: str
    harness: str = ""
    capabilities: tuple[str, ...] = ()
    permission: str = "read"
    budget_remaining_usd: float | None = None
    load: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "seat": self.seat,
            "harness": self.harness,
            "capabilities": list(self.capabilities),
            "permission": self.permission,
            "budget_remaining_usd": self.budget_remaining_usd,
            "load": self.load,
            **self.extra,
        }

@dataclass(frozen=True)
class MatchRow:
    """One seat's verdict: eligible with a score, or why not."""

    seat: str
    eligible: bool
    score: int = 0
    reasons: tuple[str, ...] = ()
    capability_hits: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "seat": self.seat,
            "eligible": self.eligible,
            "score": self.score,
            "reasons": list(self.reasons),
            "capability_hits": list(self.capability_hits),
        }

def _perm_index(level: str) -> int:
    try:
        return PERMISSION_ORDER.index(level)
    except ValueError:
        return -1

def explain_match(offer: SeatOffer, req: WorkRequirements) -> MatchRow:
    """Judge one seat against the requirements, naming eliminations."""
    reasons: list[str] = []
    if req.required_harness and offer.harness != req.required_harness:
        reasons.append(
            f"harness {offer.harness!r} != required {req.required_harness!r}")
    have = set(offer.capabilities)
    missing = [c for c in req.required_capabilities if c not in have]
    if missing:
        reasons.append(f"missing capabilities: {', '.join(missing)}")
    if _perm_index(offer.permission) < _perm_index(req.min_permission):
        reasons.append(
            f"permission {offer.permission!r} below required "
            f"{req.min_permission!r}")
    if req.budget_usd is not None:
        if offer.budget_remaining_usd is None:
            reasons.append("budget headroom unknown")
        elif offer.budget_remaining_usd < req.budget_usd:
            reasons.append(
                f"budget headroom ${offer.budget_remaining_usd:.2f} below "
                f"required ${req.budget_usd:.2f}")
    if reasons:
        return MatchRow(seat=offer.seat, eligible=False,
                        reasons=tuple(reasons))
    hits = tuple(c for c in req.required_capabilities if c in have)
    score = 100 * len(hits)
    # Exact permission fit beats over-privilege; slack is a mild cost.
    slack = _perm_index(offer.permission) - _perm_index(req.min_permission)
    score -= 5 * max(slack, 0)
    if req.budget_usd is not None and offer.budget_remaining_usd is not None:
        score += int(offer.budget_remaining_usd - req.budget_usd)
    score -= offer.load
    return MatchRow(seat=offer.seat, eligible=True, score=score,
                    capability_hits=hits)

@dataclass(frozen=True)
class MatchDecision:
    """The winning seat plus the full ranked/eliminated board."""

    seat: str
    score: int
    rows: tuple[MatchRow, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "seat": self.seat,
            "score": self.score,
            "ranked": [r.as_dict() for r in self.rows if r.eligible],
            "eliminated": [
                {"seat": r.seat, "reasons": list(r.reasons)}
                for r in self.rows if not r.eligible],
        }

def plan_match(
    offers: list[SeatOffer], req: WorkRequirements
) -> MatchDecision:
    """Pick the best eligible seat, or refuse naming the elimination.

    Deterministic: highest score wins; ties break on seat name so
    the same inputs always produce the same match. An empty offer
    list, or a board with no eligible seat, refuses
    ``no_eligible_seat`` — matching never falls back to an
    ineligible seat and never duplicates gateway routing.
    """
    if _perm_index(req.min_permission) < 0:
        raise MatchingRefused(
            "usage",
            f"min_permission {req.min_permission!r} is outside "
            f"{PERMISSION_ORDER}")
    rows = [explain_match(o, req) for o in offers or []]
    eligible = [r for r in rows if r.eligible]
    if not eligible:
        eliminated = "; ".join(
            f"{r.seat}: {'; '.join(r.reasons) or 'no reason recorded'}"
            for r in rows) or "no seats offered"
        raise MatchingRefused(
            "no_eligible_seat",
            f"no seat satisfies the requirements ({eliminated})",
            requirements=req.as_dict())
    ranked = sorted(eligible, key=lambda r: (-r.score, r.seat))
    winner = ranked[0]
    return MatchDecision(seat=winner.seat, score=winner.score,
                         rows=tuple(rows))

def offer_from_row(row: dict[str, Any]) -> SeatOffer:
    """Build an offer from a supervisor row mapping (best-effort fields)."""
    caps_raw = row.get("capabilities") or ()
    return SeatOffer(
        seat=str(row.get("name") or row.get("seat") or ""),
        harness=str(row.get("harness") or ""),
        capabilities=tuple(str(c) for c in caps_raw)
        if isinstance(caps_raw, (list, tuple)) else (),
        permission=str(row.get("permission") or "read"),
        budget_remaining_usd=(
            float(row["budget_remaining_usd"])
            if row.get("budget_remaining_usd") is not None else None),
        load=int(row.get("load") or 0),
    )

__all__ = [
    "PERMISSION_ORDER",
    "MatchDecision",
    "MatchRow",
    "MatchingRefused",
    "SeatOffer",
    "WorkRequirements",
    "explain_match",
    "offer_from_row",
    "plan_match",
]
