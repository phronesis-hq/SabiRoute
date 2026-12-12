"""SC-T8-01: per-seat model routing + gateway-side budget enforcement.

The gateway already routes a virtual model to a provider route and the
seat plane already binds each seat key to exactly one virtual model with
optional USD/token budgets (``harness/seats.py``). What was missing is the
*per-seat policy* layer between them:

1. **Routing table** — a seat may pin its virtual model to a preferred
   route (and fallbacks) declared in its manifest (``routing:`` block);
   absent pins, the gateway's default resolution applies unchanged.
2. **Budget ceilings** — per-seat USD and token ceilings are checked
   gateway-side against the seat's telemetry ledger *before* a request
   is routed, so an exhausted seat is refused even if its key budget
   (provider-side) would still pass. Unknown-cost usage counts at the
   *worst* known rate for the seat's model family — never assumed free.
3. **Attribution** — every admitted request's cost is appended to the
   P-8 credit ledger under ``tenant = seat:<seat_id>`` (SC-T8-02 reads
   the same rows), so seat-key spend is attributed per seat without a
   second accounting store.

Pure functions over plain data: no I/O, no clock reads of its own.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from .host import LEDGER_KIND_SPEND, LedgerWriter

#: Worst-case micro-USD per 1k tokens charged against a seat budget when a
#: usage sample carries no cost figure. Deliberately high: unknown cost is
#: never treated as free, it is priced at the most expensive tier we route.
UNKNOWN_COST_MICRO_PER_1K_TOKENS = 50_000  # $0.05 / 1k tokens

USD = Decimal("1")


@dataclass(frozen=True)
class SeatRouting:
    """Declared per-seat routing (manifest ``routing:`` block)."""

    virtual_model: str
    preferred_route: str | None = None
    fallback_routes: tuple[str, ...] = ()
    budget_usd: Decimal | None = None
    budget_tokens: int | None = None

    def candidates(self) -> tuple[str, ...]:
        """Route candidates in preference order (preferred, fallbacks)."""
        out: list[str] = []
        for route in (self.preferred_route, *self.fallback_routes):
            if route and route not in out:
                out.append(route)
        return tuple(out)

    def as_dict(self) -> dict[str, object]:
        return {
            "virtual_model": self.virtual_model,
            "preferred_route": self.preferred_route,
            "fallback_routes": list(self.fallback_routes),
            "candidates": list(self.candidates()),
            "budget_usd": str(self.budget_usd) if self.budget_usd is not None else None,
            "budget_tokens": self.budget_tokens,
        }


def parse_routing(block: Mapping[str, object] | None, *, virtual_model: str) -> SeatRouting:
    """Build :class:`SeatRouting` from a manifest ``routing:`` mapping."""
    block = block or {}
    budget_raw = block.get("budget_usd")
    budget = Decimal(str(budget_raw)) if budget_raw is not None else None
    if budget is not None and budget <= 0:
        raise ValueError("routing.budget_usd must be positive")
    tokens_raw = block.get("budget_tokens")
    tokens = int(str(tokens_raw)) if tokens_raw is not None else None
    if tokens is not None and tokens <= 0:
        raise ValueError("routing.budget_tokens must be positive")
    fallbacks_raw = block.get("fallback_routes") or ()
    return SeatRouting(
        virtual_model=str(block.get("virtual_model") or virtual_model),
        preferred_route=(
            str(block["preferred_route"]) if block.get("preferred_route") else None
        ),
        fallback_routes=(
            tuple(str(r) for r in fallbacks_raw)
            if isinstance(fallbacks_raw, (list, tuple))
            else ()
        ),
        budget_usd=budget,
        budget_tokens=tokens,
    )


@dataclass(frozen=True)
class SeatSpend:
    """Aggregated spend for one seat from telemetry samples."""

    seat_id: str
    request_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    unknown_cost_count: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def charged_micro_usd(self) -> int:
        """Ledger-shaped charge: known cost + worst-case price for unknowns."""
        known = int((self.cost_usd * 1_000_000).to_integral_value())
        unknown_tokens = self.total_tokens if self.unknown_cost_count else 0
        worst = (unknown_tokens * UNKNOWN_COST_MICRO_PER_1K_TOKENS + 999) // 1000
        return known + (worst if self.unknown_cost_count else 0)


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    reason: str | None = None
    spend: SeatSpend | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "spend": (
                {
                    "seat_id": self.spend.seat_id,
                    "request_count": self.spend.request_count,
                    "total_tokens": self.spend.total_tokens,
                    "cost_usd": str(self.spend.cost_usd),
                    "charged_micro_usd": self.spend.charged_micro_usd(),
                    "unknown_cost_count": self.spend.unknown_cost_count,
                }
                if self.spend
                else None
            ),
        }


def aggregate_spend(seat_id: str, samples: Sequence[Mapping[str, object]]) -> SeatSpend:
    """Fold telemetry sample mappings into one :class:`SeatSpend`."""
    prompt = completion = unknown = 0
    cost = Decimal(0)
    for s in samples:
        p = s.get("prompt_tokens")
        c = s.get("completion_tokens")
        prompt += int(p) if isinstance(p, int) else 0
        completion += int(c) if isinstance(c, int) else 0
        raw_cost = s.get("cost_usd")
        if raw_cost is None or s.get("cost_source") == "unknown":
            unknown += 1
        else:
            cost += Decimal(str(raw_cost))
    return SeatSpend(
        seat_id=seat_id,
        request_count=len(samples),
        prompt_tokens=prompt,
        completion_tokens=completion,
        cost_usd=cost,
        unknown_cost_count=unknown,
    )


def check_budget(routing: SeatRouting, spend: SeatSpend) -> BudgetDecision:
    """Gateway-side ceiling check, evaluated before routing a request."""
    if routing.budget_usd is not None:
        charged = Decimal(spend.charged_micro_usd()) / USD / Decimal(1_000_000)
        if charged >= routing.budget_usd:
            return BudgetDecision(
                allowed=False,
                reason=(
                    f"seat budget exhausted: charged ${charged} >= "
                    f"cap ${routing.budget_usd} (unknown-cost usage priced "
                    "at worst tier, never free)"
                ),
                spend=spend,
            )
    if routing.budget_tokens is not None and spend.total_tokens >= routing.budget_tokens:
        return BudgetDecision(
            allowed=False,
            reason=(
                f"seat token budget exhausted: {spend.total_tokens} >= "
                f"cap {routing.budget_tokens}"
            ),
            spend=spend,
        )
    return BudgetDecision(allowed=True, spend=spend)


def resolve_route(
    routing: SeatRouting, *, available_routes: Sequence[str]
) -> str | None:
    """Pick the first declared candidate the gateway can actually serve.

    Falls back to the virtual model itself (the gateway's own resolution)
    when no pin matches — the pre-T8-01 behaviour, unchanged.
    """
    for candidate in routing.candidates():
        if candidate in available_routes:
            return candidate
    return routing.virtual_model if routing.virtual_model in available_routes else None


def attribute_spend(
    ledger: LedgerWriter,
    spend: SeatSpend,
    *,
    reference: str | None = None,
) -> dict[str, object]:
    """Append one SPEND row per seat to the P-8 credit ledger.

    Idempotence is the caller's concern via ``reference`` uniqueness in
    their store; a zero charge appends nothing (no empty ledger noise).
    """
    charged = spend.charged_micro_usd()
    tenant = f"seat:{spend.seat_id}"
    if charged <= 0:
        return {"tenant_id": tenant, "appended": False, "charged_micro_usd": 0}
    try:
        entry = ledger.append(
            tenant_id=tenant,
            kind=LEDGER_KIND_SPEND,
            amount_micro_usd=charged,
            reference=reference or f"seat-spend:{spend.seat_id}:{spend.request_count}",
            note=f"{spend.request_count} requests, {spend.total_tokens} tokens",
        )
    except Exception as exc:  # gateway LedgerError or store failure
        raise RuntimeError(f"seat spend attribution refused: {exc}") from exc
    return {
        "tenant_id": tenant,
        "appended": True,
        "entry_id": entry.entry_id,
        "charged_micro_usd": charged,
    }
