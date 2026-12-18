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


_MILLION = Decimal(1_000_000)


def profile_from_config(config: Any) -> PricingProfile | None:
    """Build a profile from an existing SabiRoute config, or None.

    Reads the repo price table: ``DeploymentConfig.input_cost_per_million_tokens``
    with each deployment's own ``currency`` and ``price_version``
    (review-r1 MEDIUM on PR #285 — the earlier litellm_params read never
    matched a real config.yaml and merged mixed price versions). A profile
    is ONE price generation: deployments are grouped by ``price_version``,
    the most common label wins and only its deployments are included. A
    config without prices yields None rather than an empty-but-confident
    profile.
    """

    entries = getattr(config, "model_list", None) or ()
    config_currency: str | None = getattr(config, "currency", None)
    by_version: dict[str | None, dict[str, Decimal]] = {}
    for entry in entries:
        name = getattr(entry, "model_name", None)
        raw = getattr(entry, "input_cost_per_million_tokens", None)
        if name is None or raw is None:
            continue
        currency = getattr(entry, "currency", None) or config_currency
        if currency is None:
            # No unit known: the price cannot be attributed to a currency.
            continue
        try:
            price = Decimal(str(raw)) / _MILLION
        except Exception:
            continue
        if price < 0:
            continue
        version = getattr(entry, "price_version", None)
        by_version.setdefault(version, {})[str(name)] = price
    if not by_version:
        return None
    # Deterministic: the largest group, ties broken by the label itself
    # (None last). One profile never merges two price versions.
    version, prices = sorted(
        by_version.items(),
        key=lambda item: (-len(item[1]), item[0] is None, item[0] or ""),
    )[0]
    currencies = {
        getattr(entry, "currency", None) or config_currency
        for entry in entries
        if getattr(entry, "price_version", None) == version
        and getattr(entry, "input_cost_per_million_tokens", None) is not None
    }
    currency = currencies.pop() if len(currencies) == 1 else None
    return PricingProfile(version=version, currency=currency, prices=prices)
