"""S3 (WP-04, Phase 82): workspace budgets and the single admission order.

Pure policy helpers only: interval ordering validation, UTC period maths,
micro-USD conversion, the workspace refusal body, and the one function that
writes the request-path gate order (``evaluate_admission``). Storage lives in
``security/store.py``; the tenant API lives in ``api/tenant_budgets.py``.

Every helper here is inert while ``cloud_account.enabled`` is false: nothing
on the default-off request path imports or calls this module.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

#: Accepted reset intervals, shortest first (CR-OD-C1).
INTERVALS: tuple[str, ...] = ("daily", "weekly", "monthly", "lifetime")
#: Same intervals, longest first: the order refusals are decided in so the
#: broadest exceeded interval is named (CR-OD-C4).
INTERVALS_LONGEST_FIRST: tuple[str, ...] = ("lifetime", "monthly", "weekly", "daily")

#: Existing request-path order (pre-S3). Flag-off and legacy NULL-workspace
#: keys keep exactly this relative order (I-03, P-S3-10).
LEGACY_ADMISSION_ORDER: tuple[str, ...] = ("rate_limit", "routing", "key_budget")
#: Consolidated order approved for cloud_account.enabled + workspace-scoped
#: keys (blueprint 4.5, P-S3-10).
CONSOLIDATED_ADMISSION_ORDER: tuple[str, ...] = (
    "workspace_budget",
    "key_budget",
    "rate_limit",
    "routing",
)

_LIFETIME_START = datetime(1970, 1, 1, tzinfo=UTC)
_MICRO = Decimal(1_000_000)


class BudgetValidationError(ValueError):
    """A workspace budget set failed validation (maps to 422 validation_error)."""


def admission_order(
    *, cloud_account_enabled: bool, workspace_id: str | None, wallet_enabled: bool = False
) -> tuple[str, ...]:
    """The single place the request-path gate order is written.

    The consolidated order applies only when the flag is on AND the key is
    workspace-scoped. Everything else keeps the legacy order. S4a (P-S4A-17):
    when ``wallet_enabled`` the wallet hold sits after key budget and before
    rate limit; budgets stay first (I-01).
    """
    if cloud_account_enabled and workspace_id:
        if wallet_enabled:
            return (
                "workspace_budget",
                "key_budget",
                "wallet",
                "rate_limit",
                "routing",
            )
        return CONSOLIDATED_ADMISSION_ORDER
    return LEGACY_ADMISSION_ORDER


async def evaluate_admission(
    order: tuple[str, ...], gates: Mapping[str, Callable[[], Any] | None]
) -> Any:
    """Run gate callables in ``order`` and return the first non-None refusal.

    A gate absent from ``gates`` (or mapped to None) means that layer is not
    configured for this request and is skipped. Each gate callable (sync or
    async) returns a refusal object or None when it admits (and may reserve as
    a side effect).
    """
    for name in order:
        gate = gates.get(name)
        if gate is None:
            continue
        refusal = gate()
        if inspect.isawaitable(refusal):
            refusal = await refusal
        if refusal is not None:
            return refusal
    return None


def validate_budget_set(items: Any) -> list[tuple[str, int]]:
    """Validate a full budget set; return ``[(interval, limit_micro_usd), ...]``.

    Rules (P-S3-04, CR-OD-C1): intervals from the closed set; limit is an
    integer micro-USD >= 1 (bools rejected); no duplicate interval; among
    configured intervals the longer interval's limit must be >= every shorter
    configured interval's limit.
    """
    if not isinstance(items, list):
        raise BudgetValidationError("budgets must be a list.")
    seen: dict[str, int] = {}
    for item in items:
        if not isinstance(item, Mapping):
            raise BudgetValidationError("each budget must be an object.")
        if set(item.keys()) != {"interval", "limit_micro_usd"}:
            raise BudgetValidationError(
                "each budget must have exactly 'interval' and 'limit_micro_usd'."
            )
        interval = item["interval"]
        limit = item["limit_micro_usd"]
        if not isinstance(interval, str) or interval not in INTERVALS:
            raise BudgetValidationError("invalid budget interval.")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise BudgetValidationError("limit_micro_usd must be an integer >= 1.")
        if interval in seen:
            raise BudgetValidationError("duplicate budget interval.")
        seen[interval] = limit
    configured = [interval for interval in INTERVALS if interval in seen]
    for shorter, longer in zip(configured, configured[1:], strict=False):
        if seen[longer] < seen[shorter]:
            raise BudgetValidationError(
                "budget ordering violated: a longer interval's limit must be "
                "greater than or equal to every shorter interval's limit."
            )
    return [(interval, seen[interval]) for interval in configured]


def period_bounds(interval: str, now: datetime) -> tuple[datetime, datetime | None]:
    """UTC period ``[start, end)`` for ``interval`` containing ``now``.

    ``lifetime`` is one unbounded period: start is the epoch, end is None.
    """
    utc = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)
    day = datetime(utc.year, utc.month, utc.day, tzinfo=UTC)
    if interval == "daily":
        return day, day + timedelta(days=1)
    if interval == "weekly":
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=7)
    if interval == "monthly":
        start = datetime(utc.year, utc.month, 1, tzinfo=UTC)
        next_year = utc.year + (1 if utc.month == 12 else 0)
        next_month = (utc.month % 12) + 1
        end = datetime(next_year, next_month, 1, tzinfo=UTC)
        return start, end
    if interval == "lifetime":
        return _LIFETIME_START, None
    raise BudgetValidationError("invalid budget interval.")


def usd_to_micro_usd(value: Decimal | float | None) -> int | None:
    """Convert a USD amount to integer micro-USD (half-up); None passes through."""
    if value is None:
        return None
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    return int((amount * _MICRO).to_integral_value(rounding=ROUND_HALF_UP))


@dataclass(frozen=True, slots=True)
class WorkspaceBudgetRefusal:
    """The broadest workspace interval a request would exceed."""

    interval: str
    limit_micro_usd: int
    spent_micro_usd: int


def workspace_refusal_body(refusal: WorkspaceBudgetRefusal) -> dict[str, Any]:
    """doc 09 section 2 golden 403 body (P-S3-06, CR-OD-C4)."""
    return {
        "detail": {
            "type": "budget_exceeded",
            "message": f"Workspace {refusal.interval} budget exceeded",
            "scope": "workspace",
            "interval": refusal.interval,
            "limit_micro_usd": refusal.limit_micro_usd,
            "spent_micro_usd": refusal.spent_micro_usd,
        }
    }
