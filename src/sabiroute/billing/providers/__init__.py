"""G-WP-05B: provider-neutral payment adapter domain contract."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PROVIDERS = ("paystack", "polar")


class ProviderError(RuntimeError):
    """A provider call failed; never carries credentials or raw bodies."""


class InvalidSignature(ProviderError):
    """Webhook signature was missing or invalid (maps to 401)."""


@dataclass(frozen=True)
class ProviderCheckout:
    provider: str
    checkout_url: str
    provider_checkout_id: str


@dataclass(frozen=True)
class NormalizedEvent:
    event_id: str
    event_type: str
    reference: str | None
    provider_order_id: str | None
    amount_minor: int | None
    currency: str | None
    #: Provider-specific evidenced extras (e.g. an explicit fee in micro-USD).
    data: dict[str, Any] | None = None


def to_provider_units(amount_minor: int, exponent: int) -> int:
    """ISO minor units -> provider 2-decimal subunit convention.

    Both adapters bill in a fixed 2-decimal unit; a zero-decimal currency
    (RWF, XOF) is multiplied by 100 and a >2-decimal currency is refused.
    """
    if exponent > 2:
        raise ProviderError("unsupported_currency_units")
    return int(amount_minor * (10 ** (2 - exponent)))


def from_provider_units(amount: int, exponent: int) -> int:
    """Provider 2-decimal subunits -> ISO minor units (exact only)."""
    if exponent > 2:
        raise ProviderError("unsupported_currency_units")
    factor = int(10 ** (2 - exponent))
    if amount % factor:
        raise ProviderError("inexact_currency_units")
    return int(amount // factor)
