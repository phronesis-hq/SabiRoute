"""G-WP-05B — routing, pack catalogue, provider adapters and unit normalisation.

Behaviour under test: ``BillingCatalogue`` (provider routing, pack prices,
locked quotes, billing options) and the Paystack/Polar adapters in
``sabiroute.billing.providers``. Existing tests: none cover these modules
(``tests/test_p59_billing.py`` covers only Phase 59 wallets; ``tests/test_s4a_*``
cover the S4a ledger and routes). Every provider HTTP client is a fake; no
live network request is made.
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

import pytest

from sabiroute.billing.catalogue import BillingCatalogue
from sabiroute.billing.fx import FxRate, FxUnavailable, QuoteError
from sabiroute.billing.providers import (
    InvalidSignature,
    ProviderError,
    from_provider_units,
    to_provider_units,
)
from sabiroute.billing.providers.paystack import PaystackAdapter
from sabiroute.billing.providers.polar import PolarAdapter
from sabiroute.config.models import (
    BillingPackPrice,
    BillingPackSettings,
    BillingSettings,
    FxSourceSettings,
)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
AS_OF = datetime(2026, 12, 22, tzinfo=UTC)


def _packs() -> tuple[BillingPackSettings, ...]:
    return (
        BillingPackSettings(
            id="starter-5",
            credit_micro_usd=5_000_000,
            list_price_micro_usd=5_000_000,
            prices=(
                BillingPackPrice(provider="paystack", currency="NGN"),
                BillingPackPrice(provider="paystack", currency="USD"),
                BillingPackPrice(provider="paystack", currency="RWF"),
                BillingPackPrice(provider="polar", currency="USD", amount_minor=500,
                                 polar_product_id="prod_usd_5"),
                BillingPackPrice(provider="polar", currency="EUR", amount_minor=460,
                                 polar_product_id="prod_eur_5"),
            ),
        ),
        BillingPackSettings(
            id="growth-25",
            credit_micro_usd=25_000_000,
            list_price_micro_usd=25_000_000,
            prices=(
                BillingPackPrice(provider="polar", currency="USD", amount_minor=2500,
                                 polar_product_id="prod_usd_25"),
            ),
        ),
        BillingPackSettings(
            id="retired",
            credit_micro_usd=5_000_000,
            list_price_micro_usd=5_000_000,
            prices=(BillingPackPrice(provider="paystack", currency="NGN"),),
            active=False,
        ),
    )


def _settings() -> BillingSettings:
    return BillingSettings(
        enabled=True,
        paystack_currency_allowlist=("NGN", "USD", "RWF"),
        polar_currency_allowlist=("USD", "EUR", "GBP"),
        currency_routes={
            "NGN": "paystack",
            "USD": "polar",
            "RWF": "paystack",
            "EUR": "polar",
            "GBP": "polar",
        },
        packs=_packs(),
        fx_sources={
            name: source.model_copy(update={"enabled": False})
            for name, source in BillingSettings().fx_sources.items()
        },
    )


class _Fx:
    """Injected FX double: fixed rates, no network."""

    def __init__(self, rates: dict[str, Decimal]) -> None:
        self._rates = rates

    def get_rate(self, quote: str) -> FxRate:
        if quote == "USD":
            return FxRate("USD", "USD", Decimal(1), "identity", NOW, NOW)
        if quote not in self._rates:
            raise FxUnavailable(f"no fresh FX quote for {quote}")
        return FxRate("USD", quote, self._rates[quote], "exchange_api", AS_OF, NOW)


# -- configuration validation -------------------------------------------------


def test_config_rejects_unknown_or_unentitled_routes_and_bad_packs() -> None:
    base = _settings().model_dump()
    for patch in (
        {"currency_routes": {"GHC": "paystack"}},  # historical code
        {"currency_routes": {"NGN": "paystack"}, "paystack_currency_allowlist": ("USD",)},
        {"currency_routes": {"NGN": "fake"}},
        {"packs": ({"id": "Bad Id", "credit_micro_usd": 5_000_000, "list_price_micro_usd": 5_000_000},)},  # noqa: E501
        {"packs": ({"id": "x", "credit_micro_usd": 4_000_000, "list_price_micro_usd": 4_000_000},)},  # noqa: E501
        {"packs": ({"id": "x", "credit_micro_usd": 5_000_100, "list_price_micro_usd": 5_000_100},)},  # noqa: E501
        {"packs": ({"id": "x", "credit_micro_usd": 5_000_000, "list_price_micro_usd": 6_000_000},)},  # noqa: E501
        {
            "packs": (
                {
                    "id": "x",
                    "credit_micro_usd": 5_000_000,
                    "list_price_micro_usd": 5_000_000,
                    "prices": ({"provider": "paystack", "currency": "NGN", "amount_minor": 1},),
                },
            )
        },  # paystack entries derive from FX; amount forbidden
        {
            "packs": (
                {
                    "id": "x",
                    "credit_micro_usd": 5_000_000,
                    "list_price_micro_usd": 5_000_000,
                    "prices": ({"provider": "polar", "currency": "USD", "amount_minor": 500},),
                },
            )
        },  # polar entry needs product id
    ):
        with pytest.raises(ValueError):
            BillingSettings(**{**base, **patch})


def test_disabled_billing_settings_stay_inert() -> None:
    cfg = BillingSettings()
    assert cfg.enabled is False and cfg.currency is not None
    assert cfg.currency_routes == {} and cfg.packs == ()
    assert cfg.fx_max_disagreement_bps == 200
    assert cfg.fx_provider_order == ("exchange_api", "frankfurter", "open_exchange_rates")
    assert cfg.fx_sources["open_exchange_rates"].enabled is False
    assert FxSourceSettings().cache_seconds <= 21_600


# -- routing and catalogue ----------------------------------------------------


def test_route_and_offerable_currencies_respect_entitlement_and_prices() -> None:
    cat = BillingCatalogue(_settings())
    assert cat.route_for("NGN") == "paystack" and cat.route_for("EUR") == "polar"
    # A configured route exists (GBP -> polar) even when no pack prices it.
    assert cat.route_for("GBP") == "polar"
    assert cat.route_for("KES") is None  # not configured at all
    assert cat.pack("retired") is None  # inactive pack never offered
    assert cat.pack("starter-5") is not None
    # Paystack needs a fresh FX quote: NGN and RWF are offered, and so is USD
    # (identity), but a currency with no quote is omitted.
    options = cat.options(fx=_Fx({"NGN": Decimal("1600.00"), "RWF": Decimal("1300")}), now=NOW)
    assert options["currency_routes"] == {
        "NGN": "paystack",
        "USD": "polar",
        "RWF": "paystack",
        "EUR": "polar",
    }
    by_code = {c["code"]: c for c in options["currencies"]}
    assert by_code["RWF"]["minor_units"] == 0
    assert by_code["NGN"]["fx_rate"] == "1600" and by_code["NGN"]["fx_source"] == "exchange_api"
    assert by_code["USD"]["minor_units"] == 2 and by_code["USD"]["fx_source"] == "provider_price"
    starter = next(p for p in options["packs"] if p["id"] == "starter-5")
    assert starter["indicative"] == {"NGN": 800_000, "USD": 500, "RWF": 6_500, "EUR": 460}
    growth = next(p for p in options["packs"] if p["id"] == "growth-25")
    assert growth["indicative"] == {"USD": 2500}
    # FX outage omits the Paystack currency but USD (identity) stays listed.
    outage = cat.options(fx=_Fx({}), now=NOW)
    assert "NGN" not in outage["currency_routes"] and outage["currency_routes"]["USD"] == "polar"


def test_lock_quote_paystack_uses_fresh_fx_and_locks_all_provenance() -> None:
    cat = BillingCatalogue(_settings())
    fx = _Fx({"NGN": Decimal("1600.00"), "RWF": Decimal("1300")})
    quote = cat.lock_quote(pack_id="starter-5", currency="NGN", fx=fx, now=NOW)
    assert quote.provider == "paystack" and quote.amount_minor == 800_000
    assert quote.minor_units == 2 and quote.fx_rate == Decimal("1600.00")
    assert quote.fx_source == "exchange_api" and quote.fx_as_of == AS_OF
    assert quote.fx_locked_at == NOW
    fields = quote.as_fields()
    assert fields["fx_rate"] == "1600" and fields["presentment_currency"] == "NGN"
    rwf = cat.lock_quote(pack_id="starter-5", currency="RWF", fx=fx, now=NOW)
    assert rwf.amount_minor == 6_500 and rwf.minor_units == 0


def test_lock_quote_polar_uses_provider_price_and_rejects_unknown_inputs() -> None:
    cat = BillingCatalogue(_settings())
    fx = _Fx({})
    quote = cat.lock_quote(pack_id="starter-5", currency="EUR", fx=fx, now=NOW)
    assert quote.provider == "polar" and quote.amount_minor == 460
    assert quote.price.polar_product_id == "prod_eur_5" and quote.fx_source == "provider_price"
    with pytest.raises(LookupError):  # inactive pack
        cat.lock_quote(pack_id="retired", currency="NGN", fx=fx, now=NOW)
    with pytest.raises(LookupError):  # unentitled currency
        cat.lock_quote(pack_id="starter-5", currency="GBP", fx=fx, now=NOW)
    with pytest.raises(LookupError):  # no price for that pack/currency
        cat.lock_quote(pack_id="growth-25", currency="EUR", fx=fx, now=NOW)
    with pytest.raises(FxUnavailable):  # FX outage: no fallback constant
        cat.lock_quote(pack_id="starter-5", currency="NGN", fx=fx, now=NOW)
    with pytest.raises(FxUnavailable):
        cat.lock_quote(pack_id="starter-5", currency="NGN", fx=None, now=NOW)
    empty = BillingCatalogue(
        _settings().model_copy(
            update={
                "packs": (
                    BillingPackSettings(
                        id="tiny",
                        credit_micro_usd=5_000_000,
                        list_price_micro_usd=5_000_000,
                        prices=(BillingPackPrice(provider="paystack", currency="NGN"),),
                    ),
                    BillingPackSettings(
                        id="polarless",
                        credit_micro_usd=5_000_000,
                        list_price_micro_usd=5_000_000,
                        prices=(BillingPackPrice(provider="polar", currency="USD", amount_minor=500,
                                                 polar_product_id="p"),),
                    ),
                )
            }
        )
    )
    del empty
    cat2 = BillingCatalogue(_settings())
    with pytest.raises(QuoteError):
        # Rate so small the presentment amount rounds to zero.
        cat2.lock_quote(
            pack_id="starter-5",
            currency="NGN",
            fx=_Fx({"NGN": Decimal("0.0000001")}),
            now=NOW,
        )


# -- provider unit normalisation ---------------------------------------------


def test_provider_units_two_decimal_zero_decimal_and_refuse_above_two() -> None:
    assert to_provider_units(800_000, 2) == 800_000  # NGN minor -> Paystack subunit
    assert to_provider_units(6_500, 0) == 650_000  # RWF whole units -> expressed as 2-decimal
    assert from_provider_units(650_000, 0) == 6_500
    assert from_provider_units(800_000, 2) == 800_000
    with pytest.raises(ProviderError):
        to_provider_units(1_000, 3)  # KWD-style 3-decimal needs no generic *100
    with pytest.raises(ProviderError):
        from_provider_units(1_001, 0)  # not an exact whole-unit amount


# -- fake HTTP client for the adapters -----------------------------------------


class _Resp:
    def __init__(self, payload: Any) -> None:
        self._payload = payload

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class _Client:
    def __init__(self, responses: list[Any] | Any) -> None:
        self.responses = responses if isinstance(responses, list) else [responses]
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> _Resp:
        self.calls.append((method, url, kwargs))
        payload = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        return _Resp(payload)


def _pack() -> BillingPackSettings:
    return _packs()[0]


def _quote(provider: str, currency: str, amount_minor: int) -> Any:
    cat = BillingCatalogue(_settings())
    fx = _Fx({"NGN": Decimal("1600.00"), "RWF": Decimal("1300")})
    return cat.lock_quote(pack_id="starter-5", currency=currency, fx=fx, now=NOW)


# -- Paystack adapter ----------------------------------------------------------


def test_paystack_initiate_sends_provider_units_and_metadata() -> None:
    client = _Client(
        {"status": True, "data": {"authorization_url": "https://pay.example/go", "reference": "r1"}}
    )
    adapter = PaystackAdapter(secret_key="sk_test", client=client)
    intent = {"reference": "sbr-1", "customer_email": "owner@acme.example"}
    checkout = adapter.initiate(intent, _pack(), _quote("paystack", "NGN", 800_000))
    assert checkout.provider == "paystack" and checkout.checkout_url == "https://pay.example/go"
    assert checkout.provider_checkout_id == "r1"  # provider-returned reference
    method, url, kwargs = client.calls[0]
    assert method == "POST" and url == "https://api.paystack.co/transaction/initialize"
    assert kwargs["headers"]["Authorization"] == "Bearer sk_test"
    assert kwargs["json"]["amount"] == 800_000 and kwargs["json"]["currency"] == "NGN"
    assert kwargs["json"]["email"] == "owner@acme.example"
    assert kwargs["json"]["metadata"] == {"reference": "sbr-1", "pack_id": "starter-5"}
    assert kwargs["json"]["reference"] == "sbr-1"


def test_paystack_initiate_normalises_zero_decimal_rwf_and_requires_email() -> None:
    client = _Client(
        {
            "status": True,
            "data": {"authorization_url": "https://pay.example/go", "reference": "sbr-2"},
        }
    )
    adapter = PaystackAdapter(secret_key="sk_test", client=client)
    intent = {"reference": "sbr-2", "customer_email": "owner@acme.example"}
    adapter.initiate(intent, _pack(), _quote("paystack", "RWF", 6_500))
    assert client.calls[0][2]["json"]["amount"] == 650_000
    with pytest.raises(ProviderError, match="email"):
        adapter.initiate({"reference": "sbr-3"}, _pack(), _quote("paystack", "NGN", 800_000))
    # Missing credentials surface as a typed error, never a network call.
    no_creds = PaystackAdapter(secret_key="", client=_Client({}))
    with pytest.raises(ProviderError):
        no_creds.initiate(intent, _pack(), _quote("paystack", "NGN", 800_000))


def test_paystack_verify_maps_status_amount_and_currency() -> None:
    client = _Client(
        {
            "status": True,
            "data": {"status": "success", "amount": 800_000, "currency": "NGN", "id": 42},
        }
    )
    adapter = PaystackAdapter(secret_key="sk_test", client=client)
    result = adapter.verify({"reference": "sbr-1", "provider_checkout_id": "sbr-1"})
    assert result.status == "paid" and result.amount_minor == 800_000
    assert result.currency == "NGN" and result.provider_order_id == "42"
    assert client.calls[0][1].endswith("/transaction/verify/sbr-1")
    # Rejected response -> typed ProviderError (never leaks body).
    rejected = PaystackAdapter(secret_key="sk_test", client=_Client({"status": False}))
    with pytest.raises(ProviderError):
        rejected.verify({"reference": "sbr-1"})


def _paystack_sig(raw: bytes, secret: str = "sk_test") -> str:
    return hmac.new(secret.encode(), raw, hashlib.sha512).hexdigest()


def test_paystack_webhook_verifies_signature_and_normalises() -> None:
    adapter = PaystackAdapter(secret_key="sk_test", client=_Client({}))
    payload = {
        "event": "charge.success",
        "id": "evt-1",
        "data": {"reference": "sbr-1", "amount": 650_000, "currency": "RWF"},
    }
    raw = json.dumps(payload).encode()
    event = adapter.verify_webhook(raw, {"x-paystack-signature": _paystack_sig(raw)})
    assert event.event_id == "evt-1" and event.event_type == "charge.success"
    assert event.reference == "sbr-1" and event.currency == "RWF"
    assert event.amount_minor == 6_500  # normalised back to ISO minor units
    assert event.provider_order_id is None
    for headers in ({}, {"x-paystack-signature": "bad"}, {"x-paystack-signature": _paystack_sig(raw, "other")}):  # noqa: E501
        with pytest.raises(InvalidSignature):
            adapter.verify_webhook(raw, headers)


# -- Polar adapter -------------------------------------------------------------


def test_polar_initiate_verify_and_unit_normalisation() -> None:
    client = _Client(
        [
            {"id": "chk_1", "url": "https://polar.example/checkout/chk_1"},
            {
                "id": "chk_1",
                "status": "succeeded",
                "amount": 460,
                "currency": "EUR",
                "order_id": "ord_1",
            },
        ]
    )
    adapter = PolarAdapter(
        access_token="polar_test_token", webhook_secret="whsec", base_url="https://polar.example",
        client=client,
    )
    intent = {"reference": "sbr-9", "success_url": "https://app.example/done"}
    checkout = adapter.initiate(intent, _pack(), _quote("polar", "EUR", 460))
    assert checkout.provider == "polar" and checkout.provider_checkout_id == "chk_1"
    body = client.calls[0][2]["json"]
    assert body["products"] == ["prod_eur_5"]
    assert body["currency"] == "eur"  # PresentmentCurrency locks the rail's currency
    assert body["metadata"] == {"reference": "sbr-9", "pack_id": "starter-5"}
    assert body["success_url"] == "https://app.example/done"
    assert client.calls[0][0] == "POST" and client.calls[0][1] == "https://polar.example/v1/checkouts/"
    assert client.calls[0][2]["headers"]["Authorization"] == "Bearer polar_test_token"
    result = adapter.verify({"reference": "sbr-9", "provider_checkout_id": "chk_1"})
    assert result.status == "paid" and result.amount_minor == 460
    assert result.currency == "EUR" and result.provider_order_id == "ord_1"
    with pytest.raises(ProviderError):
        adapter.verify({"reference": "sbr-9"})  # no provider checkout id
    with pytest.raises(ProviderError):
        PolarAdapter(access_token="", webhook_secret="whsec", client=client).initiate(
            intent, _pack(), _quote("polar", "EUR", 460)
        )


def _polar_headers(raw: bytes, event_id: str = "msg_1", ts: str | None = None) -> dict[str, str]:
    ts = ts or str(int(time.time()))
    key = base64.b64decode("c2VjcmV0")
    signed = f"{event_id}.{ts}.".encode() + raw
    sig = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    return {"webhook-id": event_id, "webhook-timestamp": ts, "webhook-signature": f"v1,{sig}"}


def test_polar_webhook_verifies_svix_signature_and_normalises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "polar_whs_" + base64.b64encode(b"secret").decode()
    adapter = PolarAdapter(access_token=None, webhook_secret=secret, client=_Client({}))
    monkeypatch.setattr("sabiroute.billing.providers.polar.time.time", lambda: 1798027200)
    payload = {
        "type": "order.paid",
        "data": {
            "amount": 500,
            "currency": "USD",
            "order_id": "ord_7",
            "metadata": {"reference": "sbr-7", "pack_id": "starter-5"},
        },
    }
    raw = json.dumps(payload).encode()
    event = adapter.verify_webhook(raw, _polar_headers(raw))
    assert event.event_id == "msg_1" and event.event_type == "order.paid"
    assert event.reference == "sbr-7" and event.currency == "USD" and event.amount_minor == 500
    assert event.provider_order_id == "ord_7"
    for headers in (
        {},
        _polar_headers(raw, ts="1") | {"webhook-signature": "v1,AAAA"},
        {"webhook-id": "msg_1", "webhook-timestamp": "1798027200", "webhook-signature": "bad"},
    ):
        with pytest.raises(InvalidSignature):
            adapter.verify_webhook(raw, headers)
    for stale_ts in (
        str(int(time.time()) - 301),
        str(int(time.time()) + 301),
    ):
        with pytest.raises(InvalidSignature):
            adapter.verify_webhook(raw, _polar_headers(raw, ts=stale_ts))
    assert adapter.verify_webhook(
        raw,
        _polar_headers(raw, ts=str(1798027200 - 300)),
    ).event_id == "msg_1"
    assert adapter.verify_webhook(
        raw,
        _polar_headers(raw, ts=str(1798027200 + 300)),
    ).event_id == "msg_1"
    # No configured secret means every webhook is refused.
    with pytest.raises(InvalidSignature):
        PolarAdapter(access_token=None, webhook_secret=None, client=_Client({})).verify_webhook(
            raw, _polar_headers(raw)
        )


def test_polar_webhook_accepts_whsec_and_legacy_raw_secret_keys() -> None:
    raw = json.dumps(
        {
            "type": "order.paid",
            "data": {"amount": 700, "currency": "RWF", "metadata": {"reference": "sbr-8"}},
        }
    ).encode()
    # New endpoints (>= 2026-09-08): whsec_ prefix, base64 key after the prefix.
    new_secret = "whsec_" + base64.b64encode(b"secret").decode()
    event = PolarAdapter(
        access_token=None, webhook_secret=new_secret, client=_Client({})
    ).verify_webhook(raw, _polar_headers(raw))
    # Polar smallest-unit rule: 700 RWF is 700 minor units, not x100.
    assert event.amount_minor == 700 and event.currency == "RWF"
    # Poles original HMAC keyed by the raw full secret string still verifies.
    legacy_secret = "polar_whs_" + base64.b64encode(b"other").decode()
    ts = str(int(time.time()))
    legacy_key = legacy_secret.encode()
    legacy_sig = base64.b64encode(
        hmac.new(legacy_key, f"msg_1.{ts}.".encode() + raw, hashlib.sha256).digest()
    ).decode()
    headers = {
        "webhook-id": "msg_1",
        "webhook-timestamp": ts,
        "webhook-signature": f"v1,{legacy_sig}",
    }
    assert (
        PolarAdapter(
            access_token=None, webhook_secret=legacy_secret, client=_Client({})
        ).verify_webhook(raw, headers).reference
        == "sbr-8"
    )


def test_provider_price_sentinel_never_enters_fx_rate_or_disagreement() -> None:
    from types import SimpleNamespace

    from sabiroute.billing.fx import PROVIDER_PRICE_SOURCE, FxService

    class _Source:
        def snapshot(self) -> SimpleNamespace:
            return SimpleNamespace(rates={"EUR": Decimal("0.92")}, as_of=AS_OF, captured_at=NOW)

    class _Sentinel:
        def snapshot(self) -> SimpleNamespace:
            raise AssertionError("the provider_price sentinel must never be fetched as FX")

    svc = FxService(
        {"exchange_api": _Source(), PROVIDER_PRICE_SOURCE: _Sentinel()},
        provider_order=("exchange_api", PROVIDER_PRICE_SOURCE),
        max_disagreement_bps=200,
        clock=lambda: NOW,
    )
    rate = svc.get_rate("EUR")
    assert rate.source == "exchange_api" and rate.rate == Decimal("0.92")
    # Polar lock_quote needs no FX at all and records the sentinel, never a market rate.
    polar = BillingCatalogue(_settings()).lock_quote(
        pack_id="starter-5", currency="EUR", fx=None, now=NOW
    )
    assert polar.fx_source == PROVIDER_PRICE_SOURCE and polar.fx_rate == Decimal(1)
