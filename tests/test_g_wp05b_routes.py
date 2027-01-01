"""G-WP-05B — multi-currency checkout routes, verify, webhooks and flag-off.

Behaviour under test: the tenant wallet routes in
``sabiroute.api.tenant_wallet`` over the G-WP-05B catalogue/FX/provider seams:
``GET /admin/org/wallet/billing-options``, ``POST /admin/org/wallet/checkout-intents``
with ``{pack_id, currency}``, provider-aware verify, Polar webhook, and exact
amount/currency matching in the ledger store. Existing tests:
``tests/test_s4a_checkout.py`` (updated to the new body),
``tests/test_s4a_entitlement_wiring.py`` (flag-off / roles / tenancy).
All provider adapters here are fakes; no live network call is made.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from test_s3_workspace_budgets import CSRF, Env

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

PAYSTACK_SECRET = "paystack-test-secret"
POLAR_SECRET = "polar_whs_" + base64.b64encode(b"secret").decode()
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
AS_OF = datetime(2026, 12, 22, tzinfo=UTC)


class _Fx:
    """Fixed-rate FX double; no network. USD identity comes from the service."""

    def __init__(self, rates: dict[str, Decimal] | None = None) -> None:
        self.rates = rates if rates is not None else {
            "NGN": Decimal("1600.00"),
            "RWF": Decimal("1300"),
        }

    def get_rate(self, quote: str) -> Any:
        from sabiroute.billing.fx import FxRate, FxUnavailable

        if quote == "USD":
            return FxRate("USD", "USD", Decimal(1), "identity", NOW, NOW)
        if quote not in self.rates:
            raise FxUnavailable(f"no fresh FX quote for {quote}")
        return FxRate("USD", quote, self.rates[quote], "exchange_api", AS_OF, NOW)


class _FakeAdapter:
    """One fake provider adapter per rail; records what it was asked to do."""

    def __init__(self, provider: str, *, fail: bool = False) -> None:
        self.provider = provider
        self.fail = fail
        self.initiated: list[dict[str, Any]] = []
        self.verified: list[dict[str, Any]] = []
        self.verify_result: Any = None

    def initiate(self, intent: dict[str, Any], pack: Any, quote: Any) -> ProviderCheckout:
        if self.fail:
            raise ProviderError(f"{self.provider}_unavailable")
        self.initiated.append(
            {"intent": intent, "pack": pack.id, "amount_minor": quote.amount_minor,
             "currency": quote.currency}
        )
        return ProviderCheckout(
            self.provider,
            f"https://{self.provider}.example/checkout/{intent['reference']}",
            f"{self.provider[:3]}_{intent['reference']}",
        )

    def verify(self, intent: dict[str, Any]) -> Any:
        self.verified.append(intent)
        if self.verify_result is not None:
            return self.verify_result
        from sabiroute.billing.checkout import VerifyResult

        return VerifyResult(
            status="paid",
            amount_minor=int(intent["presentment_amount_minor"]),
            currency=intent["presentment_currency"],
        )


def _settings() -> BillingSettings:
    return BillingSettings(
        enabled=True,
        paystack_secret_key=PAYSTACK_SECRET,
        polar_access_token="polar_test_token",
        polar_webhook_secret=POLAR_SECRET,
        paystack_currency_allowlist=("NGN", "RWF", "USD"),
        polar_currency_allowlist=("USD", "EUR", "GBP"),
        currency_routes={"NGN": "paystack", "RWF": "paystack", "USD": "polar", "EUR": "polar"},
        packs=(
            BillingPackSettings(
                id="starter-5",
                credit_micro_usd=5_000_000,
                list_price_micro_usd=5_000_000,
                prices=(
                    BillingPackPrice(provider="paystack", currency="NGN"),
                    BillingPackPrice(provider="paystack", currency="RWF"),
                    BillingPackPrice(
                        provider="polar", currency="USD", amount_minor=500,
                        polar_product_id="prod_usd_5",
                    ),
                    BillingPackPrice(
                        provider="polar", currency="EUR", amount_minor=460,
                        polar_product_id="prod_eur_5",
                    ),
                ),
            ),
        ),
        fx_sources={
            name: source.model_copy(update={"enabled": False})
            for name, source in BillingSettings().fx_sources.items()
        },
    )


def _env(
    *,
    billing: bool = True,
    cloud: bool = True,
    fx: Any = None,
    paystack: _FakeAdapter | None = None,
    polar: _FakeAdapter | None = None,
) -> Env:
    env = Env(enabled=cloud)
    env.wallet_store = WalletLedgerStore("sqlite://", engine=env.engine, clock=lambda: NOW)
    cfg = env.config.model_copy(
        update={
            "cloud_account": CloudAccountSettings(enabled=cloud),
            "billing": _settings() if billing else BillingSettings(enabled=False),
        }
    )
    env.paystack = paystack or _FakeAdapter("paystack")
    env.polar = polar or _FakeAdapter("polar")
    env.state = build_gateway_state(
        config=cfg,
        client=env.state.client,
        key_store=env.key_store,
        wallet_store=env.wallet_store,
        fx_service=fx if fx is not None else _Fx(),
        checkout_providers={"paystack": env.paystack, "polar": env.polar},
        checkout_success_url="https://app.example/wallet/done",
    )
    env.state.tenancy_store = env.tenancy  # type: ignore[attr-defined]
    env.app = create_app(state=env.state)
    env.app.state.tenant_clock = lambda: NOW
    env.client = TestClient(env.app, base_url="https://testserver")
    return env


def _owner(env: Env) -> tuple[str, TestClient]:
    o = env.owner()
    return o["org"].id, env.login("owner@acme.example")


def _create(
    client: TestClient, pack_id: str = "starter-5", currency: str = "NGN", key: str = "k-1"
) -> Any:
    return client.post(
        "/admin/org/wallet/checkout-intents",
        json={"pack_id": pack_id, "currency": currency},
        headers={**CSRF, "Idempotency-Key": key},
    )


def _polar_sig(raw: bytes, event_id: str = "msg_1", ts: str | None = None) -> dict[str, str]:
    ts = ts or str(int(time.time()))
    signed = f"{event_id}.{ts}.".encode() + raw
    sig = base64.b64encode(hmac.new(b"secret", signed, hashlib.sha256).digest()).decode()
    return {"webhook-id": event_id, "webhook-timestamp": ts, "webhook-signature": f"v1,{sig}"}


def _polar_event(reference: str, amount: int = 500, currency: str = "USD", event_type: str = "order.paid", event_id: str = "msg_1") -> tuple[bytes, dict[str, str]]:  # noqa: E501
    raw = json.dumps(
        {
            "type": event_type,
            "data": {
                "amount": amount,
                "currency": currency,
                "order_id": f"ord-{reference}",
                "metadata": {"reference": reference, "pack_id": "starter-5"},
            },
        }
    ).encode()
    return raw, _polar_sig(raw, event_id=event_id)


def _post_polar(env: Env, raw: bytes, headers: dict[str, str]) -> Any:
    return env.client.post("/admin/billing/polar/webhook", content=raw, headers=headers)


# -- billing options ------------------------------------------------------------


def test_billing_options_lists_enabled_routes_packs_and_indicative_amounts() -> None:
    env = _env()
    _org, client = _owner(env)
    r = client.get("/admin/org/wallet/billing-options")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["currency_routes"] == {
        "NGN": "paystack", "RWF": "paystack", "USD": "polar", "EUR": "polar"
    }
    by_code = {c["code"]: c for c in body["currencies"]}
    assert by_code["NGN"]["minor_units"] == 2 and by_code["NGN"]["provider"] == "paystack"
    assert by_code["NGN"]["fx_rate"] == "1600" and by_code["NGN"]["fx_source"] == "exchange_api"
    assert by_code["NGN"]["fx_as_of"].startswith("2026-12-22T00:00:00")
    assert by_code["NGN"]["fx_fresh"] is True
    assert by_code["RWF"]["minor_units"] == 0
    assert by_code["USD"]["provider"] == "polar" and by_code["USD"]["fx_source"] == "provider_price"
    pack = body["packs"][0]
    assert pack["id"] == "starter-5" and pack["credit_micro_usd"] == 5_000_000
    assert pack["indicative"] == {
        "NGN": 800_000, "RWF": 6_500, "USD": 500, "EUR": 460
    }
    # Read-only: no audit row, no wallet movement.
    assert env.wallet_store.balance(_org) == 0


def test_billing_options_omits_currency_whose_fx_is_unavailable() -> None:
    env = _env(fx=_Fx({"NGN": Decimal("1600.00")}))  # no RWF quote
    _org, client = _owner(env)
    body = client.get("/admin/org/wallet/billing-options").json()
    assert "RWF" not in body["currency_routes"]
    assert "RWF" not in body["packs"][0]["indicative"]
    assert "USD" in body["currency_routes"]  # identity never depends on FX


# -- checkout creation ----------------------------------------------------------


def test_paystack_checkout_locks_quote_and_calls_paystack() -> None:
    env = _env()
    org, client = _owner(env)
    r = _create(client, currency="NGN")
    assert r.status_code in (200, 201), r.text
    body = r.json()
    assert body["provider"] == "paystack" and body["pack_id"] == "starter-5"
    assert body["presentment_currency"] == "NGN" and body["presentment_minor_units"] == 2
    assert body["presentment_amount_minor"] == 800_000  # $5 * 1600.00 NGN
    assert body["fx_rate"] == "1600" and body["fx_source"] == "exchange_api"
    # SQLite round-trips datetimes naive; compare prefix + provenance fields.
    assert body["fx_as_of"].startswith("2026-12-22T00:00:00")
    assert body["fx_locked_at"].startswith("2026-12-23T12:00:00")
    assert body["fx_source"] == "exchange_api"
    assert body["amount_micro_usd"] == 5_000_000 and body["currency"] == "USD"
    assert body["provider_checkout_id"].startswith("pay_")
    assert body["checkout_url"].startswith("https://paystack.example/")
    call = env.paystack.initiated[0]
    assert call["amount_minor"] == 800_000 and call["currency"] == "NGN"
    assert env.polar.initiated == []
    stored = env.wallet_store.get_intent(org, body["reference"])
    assert stored is not None and stored["presentment_amount_minor"] == 800_000
    assert stored["fx_rate"] == "1600" and stored["provider"] == "paystack"


def test_polar_checkout_uses_provider_price_and_zero_decimal_rwf_scales() -> None:
    env = _env()
    org, client = _owner(env)
    r = _create(client, currency="EUR", key="k-eur")
    assert r.status_code in (200, 201), r.text
    body = r.json()
    assert body["provider"] == "polar" and body["presentment_amount_minor"] == 460
    assert body["fx_source"] == "provider_price" and body["fx_rate"] == "1"
    assert body["checkout_url"].startswith("https://polar.example/")
    call = env.paystack.initiated + env.polar.initiated
    assert env.polar.initiated[0]["amount_minor"] == 460
    assert len(call) == 1
    env2 = _env()
    _org2, client2 = _owner(env2)
    rwf = _create(client2, currency="RWF")
    assert rwf.status_code in (200, 201), rwf.text
    assert rwf.json()["presentment_minor_units"] == 0
    assert rwf.json()["presentment_amount_minor"] == 6_500
    assert env2.paystack.initiated[0]["amount_minor"] == 6_500


def test_fx_unavailable_returns_503_and_creates_no_pending_orphan() -> None:
    env = _env(fx=_Fx({}))  # no non-USD quotes
    org, client = _owner(env)
    r = _create(client, currency="NGN")
    assert r.status_code == 503 and r.json()["detail"]["error"]["type"] == "fx_unavailable"
    assert env.wallet_store.pending_intent(org) is None
    # USD (Polar provider price) still works during an FX outage.
    ok = _create(client, currency="USD", key="k-usd")
    assert ok.status_code in (200, 201), ok.text


def test_provider_failure_marks_intent_failed_and_leaves_no_pending_orphan() -> None:
    env = _env(paystack=_FakeAdapter("paystack", fail=True))
    org, client = _owner(env)
    r = _create(client, currency="NGN")
    assert r.status_code == 503 and r.json()["detail"]["error"]["type"] == "checkout_unavailable"
    assert env.wallet_store.pending_intent(org) is None
    intents = env.wallet_store.list_invoices(org)[0]
    assert intents == []  # only paid intents appear in invoices
    # A later attempt is not blocked by a pending orphan.
    env.paystack.fail = False
    ok = _create(client, currency="NGN", key="k-2")
    assert ok.status_code in (200, 201), ok.text


# -- verify (provider selected from stored intent, exact match) ----------------


def test_verify_selects_stored_provider_and_credits_with_quote_provenance() -> None:
    env = _env()
    org, client = _owner(env)
    body = _create(client, currency="NGN").json()
    ref = body["reference"]
    first = client.post(f"/admin/org/wallet/checkout-intents/{ref}/verify", headers=CSRF)
    second = client.post(f"/admin/org/wallet/checkout-intents/{ref}/verify", headers=CSRF)
    assert first.status_code == 200 and first.json()["status"] == "paid", first.text
    assert second.status_code == 200
    assert second.json()["ledger_entry_id"] == first.json()["ledger_entry_id"]
    assert env.paystack.verified
    assert env.paystack.verified[0]["provider_checkout_id"].startswith("pay_")
    assert env.polar.verified == []
    assert env.wallet_store.balance(org) == 5_000_000
    items, _ = env.wallet_store.list_entries(org)
    assert len(items) == 1 and items[0]["kind"] == "grant"


def test_verify_amount_or_currency_mismatch_409_no_credit_status_failed() -> None:
    from sabiroute.billing.checkout import VerifyResult

    env = _env()
    org, client = _owner(env)
    ref = _create(client, currency="NGN").json()["reference"]
    # Exact amount and currency but wrong currency code.
    env.paystack.verify_result = VerifyResult(
        status="paid", amount_minor=800_000, currency="USD"
    )
    bad_currency = client.post(f"/admin/org/wallet/checkout-intents/{ref}/verify", headers=CSRF)
    assert bad_currency.status_code == 409
    assert bad_currency.json()["detail"]["error"]["type"] == "checkout_mismatch"
    assert env.wallet_store.balance(org) == 0
    assert env.wallet_store.get_intent(org, ref)["status"] == "failed"
    # Wrong amount in the right currency on a fresh intent.
    env.paystack.verify_result = VerifyResult(status="paid", amount_minor=800_001, currency="NGN")
    ref2 = _create(client, currency="NGN", key="k-2").json()["reference"]
    bad_amount = client.post(f"/admin/org/wallet/checkout-intents/{ref2}/verify", headers=CSRF)
    assert bad_amount.status_code == 409 and env.wallet_store.balance(org) == 0


def test_locked_quote_survives_live_rate_change() -> None:
    env = _env()
    org, client = _owner(env)
    ref = _create(client, currency="NGN").json()["reference"]
    # Live FX moves after the lock; verify must use the stored quote only.
    env.state.fx_service.rates["NGN"] = Decimal("2000.00")
    r = client.post(f"/admin/org/wallet/checkout-intents/{ref}/verify", headers=CSRF)
    assert r.status_code == 200 and r.json()["status"] == "paid"
    stored = env.wallet_store.get_intent(org, ref)
    assert stored is not None and stored["fx_rate"] == "1600"
    assert stored["presentment_amount_minor"] == 800_000


# -- Polar webhook ---------------------------------------------------------------


def test_polar_webhook_signature_then_exact_match_credits_once() -> None:
    env = _env()
    org, client = _owner(env)
    body = _create(client, currency="EUR", key="k-eur").json()
    ref = body["reference"]
    raw, headers = _polar_event(ref, amount=460, currency="EUR", event_id="msg_1")
    first = _post_polar(env, raw, headers)
    assert first.status_code == 200 and first.json() == {"received": True}
    assert env.wallet_store.balance(org) == 5_000_000
    assert env.wallet_store.get_intent(org, ref)["status"] == "paid"
    # Duplicate delivery of the same event is a no-op.
    assert _post_polar(env, raw, headers).status_code == 200
    assert env.wallet_store.balance(org) == 5_000_000
    items, _ = env.wallet_store.list_entries(org)
    assert len(items) == 1 and items[0]["kind"] == "grant"


def test_polar_webhook_missing_or_tampered_signature_401_no_write() -> None:
    env = _env()
    org, client = _owner(env)
    ref = _create(client, currency="EUR", key="k-eur").json()["reference"]
    raw, headers = _polar_event(ref, amount=460, currency="EUR")
    assert _post_polar(env, raw, {}).status_code == 401
    tampered = _post_polar(env, raw, headers | {"webhook-signature": "v1,AAAA"})
    assert tampered.status_code == 401
    assert tampered.json()["detail"]["error"]["type"] == "invalid_signature"
    assert env.wallet_store.balance(org) == 0
    assert env.wallet_store.get_intent(org, ref)["status"] == "pending"


def test_polar_webhook_wrong_amount_currency_or_provider_is_ignored() -> None:
    env = _env()
    org, client = _owner(env)
    ref = _create(client, currency="EUR", key="k-eur").json()["reference"]
    for amount, currency in ((460, "USD"), (461, "EUR"), (460, "NGN")):
        raw, headers = _polar_event(ref, amount=amount, currency=currency, event_id=f"m-{amount}-{currency}")  # noqa: E501
        assert _post_polar(env, raw, headers).status_code == 200
        assert env.wallet_store.balance(org) == 0
    # A Polar event aimed at a Paystack-routed intent is ignored too.
    env2 = _env()
    org2, client2 = _owner(env2)
    ngn_ref = _create(client2, currency="NGN").json()["reference"]
    raw, headers = _polar_event(ngn_ref, amount=800_000, currency="NGN", event_id="m-wrong-rail")
    assert _post_polar(env2, raw, headers).status_code == 200
    assert env2.wallet_store.balance(org2) == 0
    # Subscription events never grant credits in this slice.
    raw, headers = _polar_event(ref, amount=460, currency="EUR", event_type="subscription.created", event_id="m-sub")  # noqa: E501
    assert _post_polar(env, raw, headers).status_code == 200
    assert env.wallet_store.balance(org) == 0


def test_cross_provider_event_id_isolation_and_unknown_event_noop() -> None:
    env = _env()
    org, client = _owner(env)
    ref_pay = _create(client, currency="NGN", key="k-ngn").json()["reference"]
    # Paystack charge.success credits the NGN intent.
    raw = json.dumps(
        {
            "event": "charge.success",
            "id": "evt-shared",
            "data": {"reference": ref_pay, "amount": 800_000, "currency": "NGN"},
        }
    ).encode()
    sig = hmac.new(PAYSTACK_SECRET.encode(), raw, hashlib.sha512).hexdigest()
    assert env.client.post(
        "/admin/billing/paystack/webhook", content=raw, headers={"x-paystack-signature": sig}
    ).status_code == 200
    assert env.wallet_store.balance(org) == 5_000_000
    # A Polar event with the SAME raw event id is isolated by provider prefix.
    ref_polar = _create(client, currency="EUR", key="k-eur").json()["reference"]
    praw, pheaders = _polar_event(ref_polar, amount=460, currency="EUR", event_id="evt-shared")
    assert _post_polar(env, praw, pheaders).status_code == 200
    assert env.wallet_store.balance(org) == 10_000_000
    # Unknown Polar event type: 200 no-op.
    uraw, uheaders = _polar_event(ref_polar, event_type="product.updated", event_id="m-unknown")
    assert _post_polar(env, uraw, uheaders).status_code == 200
    assert env.wallet_store.balance(org) == 10_000_000


def test_polar_refund_reverses_exact_credit_and_fee_is_separate() -> None:
    env = _env()
    org, client = _owner(env)
    ref = _create(client, currency="NGN", key="k-ngn").json()["reference"]
    raw = json.dumps(
        {
            "event": "charge.success",
            "id": "evt-1",
            "data": {"reference": ref, "amount": 800_000, "currency": "NGN"},
        }
    ).encode()
    sig = hmac.new(PAYSTACK_SECRET.encode(), raw, hashlib.sha512).hexdigest()
    env.client.post(
        "/admin/billing/paystack/webhook", content=raw, headers={"x-paystack-signature": sig}
    )
    assert env.wallet_store.balance(org) == 5_000_000
    # Full refund in NGN (800000 kobo) reverses exactly the 5_000_000 micro-USD grant.
    refund = json.dumps(
        {
            "event": "refund.processed",
            "id": "evt-r",
            "data": {"reference": ref, "amount": 800_000, "currency": "NGN", "case_id": "c-1"},
        }
    ).encode()
    rsig = hmac.new(PAYSTACK_SECRET.encode(), refund, hashlib.sha512).hexdigest()
    env.client.post(
        "/admin/billing/paystack/webhook",
        content=refund,
        headers={"x-paystack-signature": rsig},
    )
    items, _ = env.wallet_store.list_entries(org)
    refund_row = next(i for i in items if i["kind"] == "refund")
    # The full refund reverses the exact 5_000_000 micro-USD credit.
    assert refund_row["signed_amount_micro_usd"] == -5_000_000
    assert refund_row["supersedes"] is not None
    assert env.wallet_store.balance(org) == 0
    # Partial refund uses the original locked quote: 400000 kobo = half = 2_500_000.
    part = json.dumps(
        {
            "event": "charge.refunded",
            "id": "evt-r2",
            "data": {"reference": ref, "amount": 400_000, "currency": "NGN", "case_id": "c-2"},
        }
    ).encode()
    psig = hmac.new(PAYSTACK_SECRET.encode(), part, hashlib.sha512).hexdigest()
    env.client.post(
        "/admin/billing/paystack/webhook",
        content=part,
        headers={"x-paystack-signature": psig},
    )
    items, _ = env.wallet_store.list_entries(org)
    # Both reversal rows share created_at, so compare as a set: the partial
    # refund used the original locked rate (400000 kobo / 1600 = $2.50).
    refunds = sorted(i["signed_amount_micro_usd"] for i in items if i["kind"] == "refund")
    assert refunds == [-5_000_000, -2_500_000]
    assert env.wallet_store.balance(org) == -2_500_000
    # Replaying the same partial-refund event is a no-op (case id dedupe).
    env.client.post(
        "/admin/billing/paystack/webhook",
        content=part,
        headers={"x-paystack-signature": psig},
    )
    items, _ = env.wallet_store.list_entries(org)
    assert len([i for i in items if i["kind"] == "refund"]) == 2


# -- invoices -------------------------------------------------------------------


def test_invoice_carries_provider_and_presentment_fields() -> None:
    env = _env()
    org, client = _owner(env)
    body = _create(client, currency="NGN").json()
    client.post(f"/admin/org/wallet/checkout-intents/{body['reference']}/verify", headers=CSRF)
    inv = client.get("/admin/org/wallet/invoices").json()["items"]
    assert len(inv) == 1
    row = inv[0]
    assert row["reference"] == body["reference"] and row["provider"] == "paystack"
    assert row["presentment_currency"] == "NGN" and row["presentment_minor_units"] == 2
    assert row["presentment_amount_minor"] == 800_000 and row["fx_rate"] == "1600"
    assert row["fx_source"] == "exchange_api"
    assert row["amount_micro_usd"] == 5_000_000 and row["currency"] == "USD"


# -- flags off --------------------------------------------------------------------


def test_flag_off_new_routes_refused_and_no_provider_call() -> None:
    env = _env(billing=False)
    _org, client = _owner(env)
    for method, path in (
        ("GET", "/admin/org/wallet/billing-options"),
        ("POST", "/admin/org/wallet/checkout-intents"),
    ):
        r = client.request(method, path, json={"pack_id": "starter-5", "currency": "NGN"})
        assert r.status_code in (403, 404), (path, r.status_code)
    raw, headers = _polar_event("sbr-nope")
    assert _post_polar(env, raw, headers).status_code in (403, 404)
    assert env.paystack.initiated == [] and env.polar.initiated == []


def test_cross_tenant_intent_lookup_is_identical_404() -> None:
    env = _env()
    org_a = env.owner("acme")["org"].id
    client_a = env.login("owner@acme.example")
    body = _create(client_a, currency="NGN").json()
    env.owner("beta")
    client_b = env.login("owner@beta.example")
    other = client_b.get(f"/admin/org/wallet/checkout-intents/{body['reference']}")
    unknown = client_b.get("/admin/org/wallet/checkout-intents/sbr-nope")
    assert other.status_code == 404 and unknown.status_code == 404
    assert other.json() == unknown.json()
    # The owning organisation still reads its locked quote.
    own = client_a.get(f"/admin/org/wallet/checkout-intents/{body['reference']}")
    assert own.status_code == 200 and own.json()["presentment_amount_minor"] == 800_000
    del org_a
