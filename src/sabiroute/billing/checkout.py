"""Phase 59 slice 2 — checkout intents; Paystack initiation is injected."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

PaystackInitiator = Callable[[int, str, str], str]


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
