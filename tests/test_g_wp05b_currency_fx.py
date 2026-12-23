"""G-WP-05B — ISO 4217 metadata, quote rounding, FX service and source adapters.

No live network: every fetcher is injected and every clock is fixed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from sabiroute.billing.currency import ISO_4217_CODES, is_iso_currency, minor_units
from sabiroute.billing.fx import (
    FxService,
    FxSource,
    FxUnavailable,
    QuoteError,
    canonical_rate,
    parse_exchange_api,
    parse_frankfurter,
    parse_oxr,
    presentment_amount_minor,
    presentment_minor_to_micro_usd,
    quote_for,
    rate_text,
)
from sabiroute.config.models import BillingSettings, FxSourceSettings

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def _snapshot(rate: str, *, as_of: datetime = NOW - timedelta(hours=6)) -> str:
    return f'{{"date": "{as_of.date().isoformat()}", "usd": {{"ngn": {rate}, "eur": 0.92}}}}'


def _settings(**overrides: Any) -> BillingSettings:
    sources = {
        "exchange_api": FxSourceSettings(
            base_url="https://mirror.example", snapshot_path="/usd.json"
        ),
        "frankfurter": FxSourceSettings(
            base_url="https://frankfurter.example", snapshot_path="/latest"
        ),
        "open_exchange_rates": FxSourceSettings(
            enabled=False,
            base_url="https://oxr.example",
            snapshot_path="/latest.json",
            credential_env="SABIROUTE_OXR_APP_ID",
        ),
    }
    for name, patch in overrides.pop("sources", {}).items():
        sources[name] = sources[name].model_copy(update=patch)
    return BillingSettings(fx_sources=sources, **overrides)


def _service(
    bodies: dict[str, Any],
    *,
    clock: datetime | None = None,
    settings: BillingSettings | None = None,
) -> FxService:
    settings = settings or _settings()
    calls: list[str] = []

    hosts = {
        "exchange_api": "mirror.example",
        "frankfurter": "frankfurter.example",
        "open_exchange_rates": "oxr.example",
    }

    def fetcher(url: str) -> str:
        calls.append(url)
        for name, body in bodies.items():
            if hosts[name] in url:
                if isinstance(body, Exception):
                    raise body
                return str(body)
        raise RuntimeError("missing fixture")

    svc = FxService.from_settings(settings, fetcher=fetcher, clock=lambda: clock or NOW)
    svc.calls = calls  # type: ignore[attr-defined]
    return svc


# -- ISO 4217 metadata ------------------------------------------------------


def test_iso_metadata_exponents() -> None:
    assert {
        "USD", "EUR", "NGN", "GHS", "KES", "ZAR", "RWF", "XOF", "CAD", "GBP", "CNY", "INR"
    } <= ISO_4217_CODES
    assert "GHC" not in ISO_4217_CODES  # historical, never accepted
    assert minor_units("USD") == 2 and minor_units("NGN") == 2 and minor_units("EUR") == 2
    assert minor_units("RWF") == 0 and minor_units("XOF") == 0 and minor_units("JPY") == 0
    assert minor_units("KWD") == 3 and minor_units("BHD") == 3
    assert minor_units("ZZZ") is None and minor_units("ghc") is None
    assert is_iso_currency("NGN") and not is_iso_currency("ngn")


# -- quote rounding -----------------------------------------------------------


def test_quote_rounds_half_up_in_integer_minor_units() -> None:
    # $5 at 1600.00 NGN/USD = 8000.00 NGN = 800000 kobo.
    assert presentment_amount_minor(5_000_000, Decimal("1600.00"), 2) == 800_000
    # 0-decimal RWF: $5 * 1300 = 6500 RWF (no subunit).
    assert presentment_amount_minor(5_000_000, Decimal("1300"), 0) == 6_500
    # Half-unit boundary: 1.005 -> 101 (ROUND_HALF_UP), never banker's rounding.
    assert presentment_amount_minor(1_000_000, Decimal("1.005"), 2) == 101
    assert presentment_amount_minor(1_000_000, Decimal("1.015"), 2) == 102
    # Non-positive presentment is refused.
    with pytest.raises(QuoteError):
        presentment_amount_minor(0, Decimal("1"), 2)
    with pytest.raises(QuoteError):
        quote_for(list_price_micro_usd=5_000_000, currency="ZZZ", rate=Decimal("1"))


def test_reverse_conversion_half_up_and_exact() -> None:
    # Full presentment converts back to (at most) the original micro-USD.
    assert presentment_minor_to_micro_usd(800_000, Decimal("1600.00"), 2) == 5_000_000
    # RWF zero-decimal: 6500 * 1e6 / 1300 = 5_000_000.
    assert presentment_minor_to_micro_usd(6_500, Decimal("1300"), 0) == 5_000_000
    # Partial: half of 800000 kobo at 1600 -> 2500000 micro-USD.
    assert presentment_minor_to_micro_usd(400_000, Decimal("1600.00"), 2) == 2_500_000
    # Half-up rounding of a fractional micro-USD.
    assert presentment_minor_to_micro_usd(1, Decimal("3"), 0) == 333_333


def test_canonical_rate_rejects_float_and_bounds_precision() -> None:
    assert rate_text(Decimal("1600.000")) == "1600"
    assert canonical_rate("0.92") == Decimal("0.92")
    with pytest.raises(ValueError):
        canonical_rate(1600.0)  # binary float never trusted
    with pytest.raises(ValueError):
        canonical_rate("0")
    with pytest.raises(ValueError):
        canonical_rate("-1.2")
    with pytest.raises(ValueError):
        canonical_rate("NaN")
    # At most 18 fractional digits are kept.
    long = canonical_rate("1.1234567890123456789012345")
    assert len(str(long).split(".")[1]) <= 18


# -- snapshot parsers ---------------------------------------------------------


def test_parsers_normalize_sources() -> None:
    rates, as_of = parse_exchange_api(
        '{"date": "2026-12-22", "usd": {"ngn": 1600.5, "bad": -1, "EUR": "0.92"}}'
    )
    assert rates["NGN"] == Decimal("1600.5") and rates["EUR"] == Decimal("0.92")
    assert "BAD" not in rates and as_of == datetime(2026, 12, 22, tzinfo=UTC)

    rates, as_of = parse_frankfurter(
        '{"base": "USD", "date": "2026-12-22", "rates": {"EUR": "0.92"}}'
    )
    assert rates == {"EUR": Decimal("0.92")}
    with pytest.raises(ValueError):
        parse_frankfurter('{"base": "EUR", "date": "2026-12-22", "rates": {}}')

    rates, as_of = parse_oxr(
        '{"timestamp": 1798000000, "base": "USD", "rates": {"EUR": "0.92"}}'
    )
    assert rates == {"EUR": Decimal("0.92")}
    assert as_of == datetime.fromtimestamp(1798000000, UTC)
    with pytest.raises(ValueError):
        parse_oxr('{"base": "USD", "rates": {"EUR": 1}}')  # no timestamp


# -- FX service: identity, order, freshness, disagreement, fail-closed -------


def test_usd_identity_needs_no_network() -> None:
    svc = _service({})
    rate = svc.get_rate("USD")
    assert rate.rate == Decimal(1) and rate.source == "identity"
    assert rate.base == "USD" and rate.quote == "USD"
    assert svc.calls == []  # type: ignore[attr-defined]


def test_primary_source_selected_first_and_deterministic() -> None:
    svc = _service(
        {
            "exchange_api": _snapshot("1600.00"),
            "frankfurter": '{"base": "USD", "date": "2026-12-22", "rates": {"EUR": 0.92}}',
        }
    )
    rate = svc.get_rate("NGN")
    assert rate.source == "exchange_api" and rate.rate == Decimal("1600.00")
    again = svc.get_rate("NGN")
    assert again == rate
    # Both fresh sources are fetched once for the cross-check; the second
    # lookup is served from cache (no extra network call).
    assert len(svc.calls) == 2  # type: ignore[attr-defined]
    assert set(svc.calls) == {  # type: ignore[attr-defined]
        "https://mirror.example/usd.json",
        "https://frankfurter.example/latest",
    }


def test_failover_to_alternate_when_primary_fails() -> None:
    svc = _service(
        {
            "exchange_api": RuntimeError("mirror down"),
            "frankfurter": '{"base": "USD", "date": "2026-12-22", "rates": {"EUR": 0.92}}',
        }
    )
    rate = svc.get_rate("EUR")
    assert rate.source == "frankfurter" and rate.rate == Decimal("0.92")


def test_stale_or_future_snapshot_is_rejected_no_fallback_constant() -> None:
    old = (NOW - timedelta(hours=80)).date().isoformat()
    stale = f'{{"date": "{old}", "usd": {{"ngn": 1600}}}}'
    with pytest.raises(FxUnavailable):
        _service({"exchange_api": stale}).get_rate("NGN")
    future = '{"date": "2026-12-24", "usd": {"ngn": 1600}}'
    with pytest.raises(FxUnavailable):
        _service({"exchange_api": future}).get_rate("NGN")
    # Malformed / non-positive / missing currency also fail closed.
    for body in (
        "not json",
        '{"date": "2026-12-22", "usd": {"ngn": 0}}',
        '{"date": "2026-12-22", "usd": {}}',
        '{"date": "2026-12-22", "usd": {"ngn": "abc"}}',
    ):
        with pytest.raises(FxUnavailable):
            _service({"exchange_api": body}).get_rate("NGN")


def test_cache_expires_after_cache_seconds() -> None:
    now = [NOW]

    def fetcher(url: str) -> str:
        del url
        day = (now[0] - timedelta(days=1)).date().isoformat()
        return f'{{"date": "{day}", "usd": {{"ngn": 1600}}}}'

    settings = _settings(sources={"exchange_api": {"cache_seconds": 60}})
    svc = FxService.from_settings(settings, fetcher=fetcher, clock=lambda: now[0])
    first = svc.get_rate("NGN")
    assert first.as_of.date() == (NOW - timedelta(days=1)).date()
    now[0] = NOW + timedelta(seconds=61)
    second = svc.get_rate("NGN")
    assert second.captured_at == now[0]


def test_two_fresh_sources_disagree_over_max_bps_fail_closed() -> None:
    # exchange_api says 1600, frankfurter says 1650 -> 312 bps > 200 bps.
    svc = _service(
        {
            "exchange_api": _snapshot("1600.00"),
            "frankfurter": (
                '{"base": "USD", "date": "2026-12-22", "rates": {"eur": 0.98, "ngn": 1650}}'
            ),
        }
    )
    with pytest.raises(FxUnavailable):
        svc.get_rate("NGN")
    # Within tolerance (62 bps) selects the first source, never an average.
    ok = _service(
        {
            "exchange_api": _snapshot("1600.00"),
            "frankfurter": (
                '{"base": "USD", "date": "2026-12-22", "rates": {"eur": 0.92, "ngn": 1610}}'
            ),
        }
    )
    rate = ok.get_rate("NGN")
    assert rate.source == "exchange_api" and rate.rate == Decimal("1600.00")


def test_oxr_disabled_without_credential_and_never_required(monkeypatch: Any) -> None:
    monkeypatch.delenv("SABIROUTE_OXR_APP_ID", raising=False)
    settings = _settings(sources={"open_exchange_rates": {"enabled": True}})
    assert "open_exchange_rates" in settings.fx_provider_order
    svc = _service({"open_exchange_rates": "{}"}, settings=settings)
    with pytest.raises(FxUnavailable):
        svc.get_rate("NGN")
    source = svc._sources["open_exchange_rates"]
    assert source.url() is None
    # Config refuses enabling OXR without a credential_env reference.
    no_cred = _settings().fx_sources["open_exchange_rates"].model_copy(
        update={"enabled": True, "credential_env": None}
    )
    with pytest.raises(ValueError):
        BillingSettings(
            enabled=True,
            fx_sources={**_settings().fx_sources, "open_exchange_rates": no_cred},
        )


def test_enabled_oxr_with_credential_is_used_only_as_tertiary(monkeypatch: Any) -> None:
    monkeypatch.setenv("SABIROUTE_OXR_APP_ID", "test-app-id")
    settings = _settings(
        sources={"open_exchange_rates": {"enabled": True}},
    )
    svc = _service(
        {
            "exchange_api": RuntimeError("down"),
            "frankfurter": '{"base": "USD", "date": "2026-12-22", "rates": {}}',
            "open_exchange_rates": (
                '{"timestamp": 1798027200, "base": "USD", "rates": {"NGN": "1600"}}'
            ),
        },
        settings=settings,
    )
    assert (
        svc._sources["open_exchange_rates"].url()
        == "https://oxr.example/latest.json?app_id=test-app-id"
    )
    rate = svc.get_rate("NGN")
    assert rate.source == "open_exchange_rates"


def test_snapshot_returns_none_on_fetch_error() -> None:
    settings = _settings()
    source = FxSource(
        "exchange_api",
        settings.fx_sources["exchange_api"],
        fetcher=lambda url: (_ for _ in ()).throw(RuntimeError("boom")),
        clock=lambda: NOW,
    )
    assert source.snapshot() is None
