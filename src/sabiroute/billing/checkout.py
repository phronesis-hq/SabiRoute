"""Phase 59 slice 2 — checkout intents; Paystack initiation is injected."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

PaystackInitiator = Callable[[int, str, str], str]
#: S4a (P-S4A-14): server-side verify-by-reference seam. Injected, never a
#: live HTTP client in this slice.
PaystackVerifier = Callable[[str], "VerifyResult"]


@dataclass(frozen=True)
class VerifyResult:
    """What a verifier reports for one checkout reference.

    G-WP-05B: ``amount_minor`` is the ISO 4217 presentment minor-unit amount
    the provider reports paid; ``amount_cents`` stays for S4a-era callers.
    """

    status: str  # "paid" | "pending" | "failed"
    amount_cents: int | None = None
    currency: str | None = None
    amount_minor: int | None = None
    provider_order_id: str | None = None


@dataclass(frozen=True)
class CheckoutIntent:
    reference: str
    account_id: str
    amount_cents: int
    currency: str
    checkout_url: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "reference": self.reference,
            "account_id": self.account_id,
            "amount_cents": self.amount_cents,
            "currency": self.currency,
            "checkout_url": self.checkout_url,
        }


def create_checkout_intent(
    *,
    account_id: str,
    amount_cents: int,
    reference: str,
    initiate: PaystackInitiator,
    currency: str = "USD",
) -> CheckoutIntent:
    if amount_cents < 1:
        raise ValueError("amount_cents must be >= 1 (one USD list price)")
    if currency != "USD":
        raise ValueError("only the single USD list price is supported")
    if not reference.strip():
        raise ValueError("reference must be non-empty")
    url = initiate(amount_cents, currency, reference)
    return CheckoutIntent(
        reference=reference,
        account_id=account_id,
        amount_cents=amount_cents,
        currency=currency,
        checkout_url=url,
    )
