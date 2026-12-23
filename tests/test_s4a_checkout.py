"""S4a (WP-05, Phase 84) — checkout intents, verify and Paystack webhook.

G-WP-05B (§11.2): the public create body changed from ``{amount_micro_usd}``
to ``{pack_id, currency}``. These tests now drive the pack catalogue and
assert the locked quote/provider fields on every created intent.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

from fastapi.testclient import TestClient
from test_s3_workspace_budgets import CSRF, Env

from sabiroute.billing.checkout import VerifyResult
from sabiroute.billing.ledger_store import WalletLedgerStore
from sabiroute.billing.providers import ProviderCheckout, ProviderError
from sabiroute.config.models import (
    BillingPackPrice,
    BillingPackSettings,
    BillingSettings,
    CloudAccountSettings,
)
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

SECRET = "paystack-test-secret"
#: 500 cents = $5 = 5_000_000 micro-USD; the minimum valid top-up pack.
TOPUP_MICRO = 5_000_000
TOPUP_CENTS = 500
PACK_ID = "starter-5"


def _billing_settings(*, packs: Any = None) -> BillingSettings:
    """S4a-compatible billing config: one USD Paystack pack, USD-only route.

    USD presents through Paystack at the identity rate (1), so the locked
    presentment amount equals the USD-cent amount the S4a tests expect.
    """
    default_packs = (
        BillingPackSettings(
            id=PACK_ID,
            credit_micro_usd=TOPUP_MICRO,
            list_price_micro_usd=TOPUP_MICRO,
            prices=(BillingPackPrice(provider="paystack", currency="USD"),),
        ),
        BillingPackSettings(
            id="growth-25",
            credit_micro_usd=25_000_000,
            list_price_micro_usd=25_000_000,
            prices=(BillingPackPrice(provider="paystack", currency="USD"),),
        ),
    )
    return BillingSettings(
        enabled=True,
        paystack_secret_key=SECRET,
        paystack_public_key="pk_test",
        paystack_currency_allowlist=("USD",),
        currency_routes={"USD": "paystack"},
        packs=default_packs if packs is None else packs,
        fx_provider_order=("exchange_api",),
        fx_sources={
            name: source.model_copy(update={"enabled": False})
            for name, source in BillingSettings().fx_sources.items()
        },
    )


class _FakePaystack:
    """G-WP-05B adapter seam stand-in: no live Paystack request in tests."""

    provider = "paystack"

    def __init__(self, initiate: Any, verify: Any = None) -> None:
        self._initiate = initiate
        self._verify = verify

    def initiate(self, intent: dict[str, Any], pack: Any, quote: Any) -> ProviderCheckout:
        url = self._initiate(quote.amount_minor, quote.currency, intent["reference"])
        return ProviderCheckout("paystack", url, intent["reference"])

    def verify(self, intent: dict[str, Any]) -> Any:
        if self._verify is None:
            raise ProviderError("paystack_verify_missing")
        return self._verify(intent["reference"])


def _s4a_env(verifier: Any = None, initiator: Any = None) -> Env:
    env = Env(enabled=True)
    env.wallet_store = WalletLedgerStore(
        "sqlite://", engine=env.engine, clock=lambda: env.clock_now
    )
    cfg = env.config.model_copy(
        update={
            "cloud_account": CloudAccountSettings(enabled=True),
            "billing": _billing_settings(),
        }
    )
    _initiator = initiator or (
        lambda cents, currency, ref: f"https://pay.example/checkout/{ref}?c={cents}&cur={currency}"
    )
    env.state = build_gateway_state(
        config=cfg,
        client=env.state.client,
        key_store=env.key_store,
        wallet_store=env.wallet_store,
        checkout_providers={"paystack": _FakePaystack(_initiator, verifier)},
    )
    env.state.tenancy_store = env.tenancy  # type: ignore[attr-defined]
    env.app = create_app(state=env.state)
    env.app.state.tenant_clock = lambda: env.clock_now
    env.client = TestClient(env.app, base_url="https://testserver")
    return env


def _owner(env: Env) -> tuple[str, TestClient]:
    o = env.owner()
    return o["org"].id, env.login("owner@acme.example")


def _sign(raw: bytes, secret: str = SECRET) -> str:
    return hmac.new(secret.encode(), raw, hashlib.sha512).hexdigest()


def _post_webhook(env: Env, payload: dict[str, Any], *, signature: str | None = None) -> Any:
    raw = json.dumps(payload).encode()
    sig = signature if signature is not None else _sign(raw)
    return env.client.post(
        "/admin/billing/paystack/webhook", content=raw, headers={"x-paystack-signature": sig}
    )


def _charge_success(
    reference: str, cents: int = TOPUP_CENTS, currency: str = "USD"
) -> dict[str, Any]:
    return {
        "event": "charge.success",
        "id": f"evt-{reference}",
        "data": {"reference": reference, "amount": cents, "currency": currency},
    }


def _create(
    client: TestClient, *, pack_id: str = PACK_ID, currency: str = "USD", key: str = "k-1"
) -> Any:
    return client.post(
        "/admin/org/wallet/checkout-intents",
        json={"pack_id": pack_id, "currency": currency},
        headers={**CSRF, "Idempotency-Key": key},
    )


def _new_intent(client: TestClient, key: str = "k-1") -> str:
    r = _create(client, key=key)
    assert r.status_code in (200, 201), r.text
    return str(r.json()["reference"])


def test_intent_persisted_with_server_reference_and_idempotency_key() -> None:
    env = _s4a_env()
    org, client = _owner(env)
    r = _create(client, key="k-1")
    assert r.status_code in (200, 201), r.text
    body = r.json()
    assert body["reference"].startswith("sbr-")
    assert body["amount_micro_usd"] == TOPUP_MICRO and body["currency"] == "USD"
    assert body["status"] == "pending" and body["checkout_url"].startswith("https://pay.example/")
    # G-WP-05B locked quote/provider fields on the 201 response.
    assert body["provider"] == "paystack" and body["pack_id"] == PACK_ID
    assert body["presentment_currency"] == "USD"
    assert body["presentment_minor_units"] == 2
    assert body["presentment_amount_minor"] == TOPUP_CENTS
    assert body["fx_rate"] == "1" and body["fx_source"] == "identity"
    assert body["fx_as_of"] is not None and body["fx_locked_at"] is not None
    assert body["provider_checkout_id"] == body["reference"]
    stored = env.wallet_store.get_intent(org, body["reference"])
    assert stored is not None and stored["amount_cents"] == TOPUP_CENTS
    assert stored["provider"] == "paystack" and stored["pack_id"] == PACK_ID
    assert stored["presentment_amount_minor"] == TOPUP_CENTS
    # Arbitrary client amounts and provider overrides are no longer accepted.
    for bad_body in (
        {"amount_micro_usd": 5_000_000},
        {"pack_id": PACK_ID, "currency": "USD", "provider": "polar"},
        {"pack_id": PACK_ID, "currency": "USD", "amount_micro_usd": 1},
        {"pack_id": "no-such-pack", "currency": "USD"},
        {"pack_id": PACK_ID, "currency": "ZZZ"},
        {"pack_id": PACK_ID, "currency": "EUR"},
    ):
        bad = client.post(
            "/admin/org/wallet/checkout-intents",
            json=bad_body,
            headers={**CSRF, "Idempotency-Key": f"k-bad-{len(bad_body)}-{sorted(bad_body)}"},
        )
        assert bad.status_code == 422, (bad_body, bad.status_code, bad.text)


def test_intent_replay_returns_same_intent_and_mismatch_409() -> None:
    env = _s4a_env()
    _org, client = _owner(env)
    r1 = _create(client, key="k-1")
    r2 = _create(client, key="k-1")
    assert r1.status_code in (200, 201) and r2.status_code == 200
    assert r2.json()["reference"] == r1.json()["reference"]
    assert r2.json()["presentment_amount_minor"] == r1.json()["presentment_amount_minor"]
    # Same key with a different (enabled) pack is a mismatch.
    r3 = _create(client, pack_id="growth-25", key="k-1")
    assert r3.status_code == 409 and r3.json()["detail"]["error"]["type"] == "checkout_mismatch"
    # An unknown pack or disabled currency is a validation error.
    r4 = _create(client, currency="EUR", key="k-1")
    assert r4.status_code == 422


def test_one_pending_intent_per_org_409_checkout_exists() -> None:
    env = _s4a_env()
    _org, client = _owner(env)
    _new_intent(client, "k-1")
    r = _create(client, key="k-2")
    assert r.status_code == 409 and r.json()["detail"]["error"]["type"] == "checkout_exists"


def test_verify_by_reference_amount_mismatch_rejected() -> None:
    mismatch = VerifyResult(status="paid", amount_cents=1, currency="USD", amount_minor=1)
    env = _s4a_env(verifier=lambda ref: mismatch)
    org, client = _owner(env)
    ref = _new_intent(client)
    r = client.post(f"/admin/org/wallet/checkout-intents/{ref}/verify", headers=CSRF)
    assert r.status_code == 409 and r.json()["detail"]["error"]["type"] == "checkout_mismatch"
    assert env.wallet_store.balance(org) == 0
    stored = env.wallet_store.get_intent(org, ref)
    assert stored is not None and stored["status"] == "failed"


def test_verify_by_reference_success_credits_once() -> None:
    good = VerifyResult(
        status="paid", amount_cents=TOPUP_CENTS, currency="USD", amount_minor=TOPUP_CENTS
    )
    env = _s4a_env(verifier=lambda ref: good)
    org, client = _owner(env)
    ref = _new_intent(client)
    first = client.post(f"/admin/org/wallet/checkout-intents/{ref}/verify", headers=CSRF)
    second = client.post(f"/admin/org/wallet/checkout-intents/{ref}/verify", headers=CSRF)
    assert first.status_code == 200 and first.json()["status"] == "paid"
    assert (
        second.status_code == 200
        and second.json()["ledger_entry_id"] == first.json()["ledger_entry_id"]
    )
    assert env.wallet_store.balance(org) == TOPUP_MICRO


def test_duplicate_webhook_credits_once() -> None:
    env = _s4a_env()
    org, client = _owner(env)
    ref = _new_intent(client)
    first = _post_webhook(env, _charge_success(ref))
    second = _post_webhook(env, _charge_success(ref))
    assert first.status_code == 200 and first.json() == {"received": True}
    assert second.status_code == 200
    assert env.wallet_store.balance(org) == TOPUP_MICRO
    items, _ = env.wallet_store.list_entries(org)
    assert len(items) == 1 and items[0]["kind"] == "grant" and items[0]["reference"] == ref
    stored = env.wallet_store.get_intent(org, ref)
    assert stored is not None and stored["status"] == "paid"


def test_unsigned_or_tampered_webhook_rejected_401_no_write() -> None:
    env = _s4a_env()
    org, client = _owner(env)
    ref = _new_intent(client)
    raw = json.dumps(_charge_success(ref)).encode()
    missing = env.client.post("/admin/billing/paystack/webhook", content=raw)
    tampered = env.client.post(
        "/admin/billing/paystack/webhook",
        content=raw,
        headers={"x-paystack-signature": _sign(raw, "wrong-secret")},
    )
    assert missing.status_code == 401
    assert missing.json()["detail"]["error"]["type"] == "invalid_signature"
    assert tampered.status_code == 401
    assert env.wallet_store.balance(org) == 0
    stored = env.wallet_store.get_intent(org, ref)
    assert stored is not None and stored["status"] == "pending"


def test_out_of_order_events_never_double_credit() -> None:
    env = _s4a_env()
    org, client = _owner(env)
    ref = _new_intent(client)
    refund_first = {
        "event": "charge.refunded",
        "id": "evt-refund-1",
        "data": {"reference": ref, "amount": TOPUP_CENTS, "case_id": "case-1"},
    }
    assert _post_webhook(env, refund_first).status_code == 200
    assert env.wallet_store.balance(org) == 0
    assert _post_webhook(env, _charge_success(ref)).status_code == 200
    assert env.wallet_store.balance(org) == TOPUP_MICRO  # deferred refund not auto-applied
    assert _post_webhook(env, _charge_success(ref)).status_code == 200  # replay
    assert env.wallet_store.balance(org) == TOPUP_MICRO


def test_client_return_url_alone_never_credits() -> None:
    env = _s4a_env()
    org, client = _owner(env)
    ref = _new_intent(client)
    r = client.get(f"/admin/org/wallet/checkout-intents/{ref}?paid=true&status=paid")
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert env.wallet_store.balance(org) == 0


def test_refund_and_chargeback_written_as_superseding_adjustments() -> None:
    env = _s4a_env()
    org, client = _owner(env)
    ref = _new_intent(client)
    _post_webhook(env, _charge_success(ref))
    refund = {
        "event": "refund.processed",
        "id": "evt-r",
        "data": {"reference": ref, "amount": TOPUP_CENTS, "case_id": "case-9"},
    }
    _post_webhook(env, refund)
    cb = {
        "event": "chargeback",
        "id": "evt-cb",
        "data": {"reference": ref, "amount": TOPUP_CENTS, "case_id": "case-cb"},
    }
    _post_webhook(env, cb)
    items, _ = env.wallet_store.list_entries(org)
    kinds = sorted(i["kind"] for i in items)
    assert kinds == ["adjustment", "grant", "refund"]
    adj = next(i for i in items if i["kind"] == "adjustment")
    grant = next(i for i in items if i["kind"] == "grant")
    assert adj["signed_amount_micro_usd"] == -TOPUP_MICRO
    assert adj["supersedes"] == grant["entry_id"]


def test_processor_fee_booked_as_separate_disclosed_adjustment() -> None:
    env = _s4a_env()
    org, client = _owner(env)
    ref = _new_intent(client)
    _post_webhook(env, _charge_success(ref))
    fee = {
        "event": "processor.fee",
        "id": "evt-fee",
        "data": {"reference": ref, "amount_micro_usd": 50_000},
    }
    _post_webhook(env, fee)
    items, _ = env.wallet_store.list_entries(org)
    fees = [i for i in items if i["note"] == "processor_fee"]
    assert len(fees) == 1 and fees[0]["signed_amount_micro_usd"] == -50_000
    assert env.wallet_store.balance(org) == TOPUP_MICRO - 50_000


def test_webhook_unknown_event_and_duplicate_are_200_noop() -> None:
    env = _s4a_env()
    org, _client = _owner(env)
    unknown = {"event": "transfer.success", "id": "evt-u", "data": {}}
    assert _post_webhook(env, unknown).status_code == 200
    assert _post_webhook(env, unknown).status_code == 200
    assert env.wallet_store.balance(org) == 0
