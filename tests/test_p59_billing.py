"""Phase 59 acceptance: billing off by default; at-cost wallet; USD-only checkout."""

from __future__ import annotations

from decimal import Decimal

import pytest

from sabiroute.billing import WalletStore, create_checkout_intent
from sabiroute.config.models import SabiRouteConfig


def test_billing_off_by_default() -> None:
    cfg = SabiRouteConfig()
    assert getattr(cfg, "billing", None) is None or cfg.billing.enabled is False


def test_wallet_debits_at_cost_exactly() -> None:
    wallet = WalletStore().get_or_create("acct-1")
    wallet.credit(1_000_000)
    assert wallet.debit_at_cost(Decimal("0.25")) is True
    assert wallet.balance_micro_usd == 750_000


def test_wallet_refuses_overdraft_without_charging() -> None:
    wallet = WalletStore().get_or_create("a")
    wallet.credit(100)
    assert wallet.debit_at_cost(Decimal("0.01")) is False
    assert wallet.balance_micro_usd == 100


def test_checkout_usd_only_injected() -> None:
    intent = create_checkout_intent(
        account_id="acct-1",
        amount_cents=500,
        reference="ref-1",
        initiate=lambda c, cur, ref: f"https://paystack.test/{ref}",
    )
    assert intent.checkout_url == "https://paystack.test/ref-1"
    with pytest.raises(ValueError):
        create_checkout_intent(
            account_id="a", amount_cents=0, reference="r", initiate=lambda *a: "u"
        )
    with pytest.raises(ValueError):
        create_checkout_intent(
            account_id="a", amount_cents=500, reference="r", initiate=lambda *a: "u", currency="NGN"
        )
