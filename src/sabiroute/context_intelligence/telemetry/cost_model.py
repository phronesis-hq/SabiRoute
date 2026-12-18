"""Versioned pricing-profile interface (SCIE-02, spec §9).

The profile is a label over the prices the deployment already carries
(``price_version`` on the config/ledger rows). It never invents a price:
an unknown model, a missing price or an unlabelled profile all resolve to
``None`` — never zero (the ledger's NULL-means-unknown rule).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class PricingProfile:
    """A versioned view of the deployment's price table.

    ``prices`` maps a deployment name to its per-token cost in the profile's
    currency. ``version`` is the owner-supplied ``price_version`` label; a
    profile without one is unlabelled and its figures must not be attributed
    to a price generation.
    """

    version: str | None
    currency: str | None
    prices: dict[str, Decimal]

    def price_per_token(self, deployment: str) -> Decimal | None:
        """The known price for ``deployment``, or None. Never zero."""

        price = self.prices.get(deployment)
        if price is None or price < 0:
            return None
        return price


def profile_from_config(config: Any) -> PricingProfile | None:
    """Build a profile from an existing SabiRoute config, or None.

    Reads only what the deployment already carries: each ``model_list``
    entry's ``input_cost_per_token``/``price_version``/currency. A config
    without prices yields None rather than an empty-but-confident profile.
    """

    entries = getattr(config, "model_list", None) or ()
    prices: dict[str, Decimal] = {}
    version: str | None = None
    currency: str | None = getattr(config, "currency", None)
    for entry in entries:
        name = getattr(entry, "model_name", None)
        params = getattr(entry, "litellm_params", None)
        raw: Any = None
        if isinstance(params, dict):
            raw = params.get("input_cost_per_token")
        else:
            dump = getattr(params, "model_dump", None)
            if callable(dump):
                # LiteLLMParams is extra="allow"; the price rides in extra.
                raw = dump().get("input_cost_per_token")
        if name is None or raw is None:
            continue
        try:
            prices[str(name)] = Decimal(str(raw))
        except Exception:
            continue
        version = version or getattr(entry, "price_version", None)
    if not prices:
        return None
    return PricingProfile(version=version, currency=currency, prices=prices)
