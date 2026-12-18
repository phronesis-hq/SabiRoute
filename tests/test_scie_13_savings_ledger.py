"""SCIE-13 (phase 76): derived savings ledger (TE-3).

The ledger is read-only: routing, cache and compression savings are derived
from existing usage rows plus the configured price table; buckets are shown
separately per key and never summed into a single figure; unknown prices are
null, never zero.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from pydantic import ValidationError

from sabiroute.api.freshness import SNAPSHOT_MAX_AGE_HEADER
from sabiroute.config.models import SabiRouteConfig, SavingsLedgerSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.savings_ledger import (
    PriceTable,
    aggregate_savings,
    cache_contribution,
    compression_contribution,
    routing_contribution,
)
from sabiroute.security.keys import RequestUsageEvent

ADMIN_KEY = "test-admin-secret-for-savings-ledger"
HEADERS = {"Authorization": f"Bearer {ADMIN_KEY}"}

# Per-million-token prices: primary is expensive, secondary is cheap.
PRICES = {
    "primary": {
        "input_per_million": Decimal("10"),
        "output_per_million": Decimal("20"),
        "currency": "USD",
    },
    "secondary": {
        "input_per_million": Decimal("1"),
        "output_per_million": Decimal("2"),
        "currency": "USD",
    },
    "cloudy": {},  # no price configured -> unknown
    "euro": {
        "input_per_million": Decimal("10"),
        "output_per_million": Decimal("20"),
        "currency": "EUR",
    },
}
TABLE = PriceTable.from_mapping(PRICES)
UTC_NOON = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _event(
    request_id: str,
    *,
    key_id: str = "key-1",
    requested: str = "primary",
    served: str | None = "secondary",
    prompt: int | None = 1000,
    completion: int | None = 500,
    cached: int | None = None,
    routing: tuple[dict[str, Any], ...] = (),
    created_at: datetime = UTC_NOON,
    status: int | None = 200,
) -> RequestUsageEvent:
    total = (
        prompt + completion
        if prompt is not None and completion is not None
        else None
    )
    return RequestUsageEvent(
        request_id=request_id,
        key_id=key_id,
        project_id="project-1",
        created_at=created_at,
        requested_alias=requested,
        final_deployment=served,
        final_status=status,
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
        cached_tokens=cached,
        routing_decisions=routing,
    )


def _transform(tokens_saved: Any, engine: str = "scie-04") -> dict[str, Any]:
    return {"transform": {"engine": engine, "tokens_saved": tokens_saved}}


def _priced_config() -> SabiRouteConfig:
    config = make_config()
    updates = {
        "primary": {
            "input_cost_per_million_tokens": Decimal("10"),
            "output_cost_per_million_tokens": Decimal("20"),
            "currency": "USD",
            "price_version": "prices-2026-12",
        },
        "secondary": {
            "input_cost_per_million_tokens": Decimal("1"),
            "output_cost_per_million_tokens": Decimal("2"),
            "currency": "USD",
            "price_version": "prices-2026-12",
        },
    }
    entries = [
        entry.model_copy(update=updates[entry.model_name])
        if entry.model_name in updates
        else entry
        for entry in config.model_list
    ]
    return config.model_copy(update={"model_list": entries})


def _ledger_client(
    monkeypatch: pytest.MonkeyPatch,
    events: list[RequestUsageEvent],
    config: SabiRouteConfig | None = None,
) -> TestClient:
    store = InMemoryApiKeyStore()
    for event in events:
        store.usage_events[event.request_id] = event
    state = build_gateway_state(
        config=config or _priced_config(),
        client=StubLiteLLMClient(),
        key_store=store,
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    return TestClient(create_app(state=state))


def _ledger(
    client: TestClient,
    *,
    from_date: str = "2026-12-10",
    to_date: str = "2026-12-12",
    tz: str = "UTC",
) -> Any:
    return client.get(
        "/admin/usage/savings",
        params={"from": from_date, "to": to_date, "tz": tz},
        headers=HEADERS,
    )


# --- unit: each bucket ------------------------------------------------------


def test_routing_savings_is_requested_minus_chosen_price():
    # primary -> secondary: 1000*(10-1) + 500*(20-2) = 18000 micro-USD
    result = routing_contribution(_event("r1"), TABLE)
    assert result.micro == Decimal(18000)
    assert result.currency == "USD"
    assert result.reason == "cheaper_deployment"

    report = aggregate_savings([_event("r1")], prices=TABLE)
    row = report["keys"][0]
    assert row["routing_savings"] == "0.018000"


def test_routing_zero_when_same_or_not_cheaper_and_null_without_price():
    same = routing_contribution(_event("r2", served="primary"), TABLE)
    assert (same.micro, same.reason) == (Decimal(0), "same_deployment")

    worse = routing_contribution(
        _event("r3", requested="secondary", served="primary"), TABLE
    )
    assert (worse.micro, worse.reason) == (Decimal(0), "not_cheaper")

    unpriced_requested = routing_contribution(
        _event("r4", requested="cloudy", served="secondary"), TABLE
    )
    assert (unpriced_requested.micro, unpriced_requested.reason) == (
        None,
        "unknown_price",
    )

    unpriced_served = routing_contribution(
        _event("r5", requested="primary", served="cloudy"), TABLE
    )
    assert unpriced_served.micro is None

    mismatch = routing_contribution(
        _event("r6", requested="primary", served="euro"), TABLE
    )
    assert (mismatch.micro, mismatch.reason) == (None, "currency_mismatch")


def test_cache_savings_uses_provider_reported_tokens_only():
    # Provider reported 400 cached input tokens at 10% of secondary's $1 rate:
    # 400 * 1 * (1 - 0.1) = 360 micro-USD.
    result = cache_contribution(
        _event("c1", cached=400), TABLE, multiplier=Decimal("0.1")
    )
    assert result.micro == Decimal(360)
    assert result.currency == "USD"

    # No provider figure -> never inferred, never zero.
    missing = cache_contribution(
        _event("c2", cached=None), TABLE, multiplier=Decimal("0.1")
    )
    assert missing.micro is None
    assert missing.reason == "no_provider_cache_figure"

    # Provider explicitly reported zero cached tokens -> zero saving.
    zero = cache_contribution(
        _event("c3", cached=0), TABLE, multiplier=Decimal("0.1")
    )
    assert (zero.micro, zero.reason, zero.currency) == (
        Decimal(0),
        "provider_reported_zero",
        "USD",
    )

    # Unknown model price -> null, not zero.
    unpriced = cache_contribution(
        _event("c4", served="cloudy", cached=400),
        TABLE,
        multiplier=Decimal("0.1"),
    )
    assert (unpriced.micro, unpriced.reason) == (None, "unknown_price")

    # Zero cached tokens does NOT bypass the price lookup: an unpriced model
    # is unknown for the cache bucket too, never a zero.
    unpriced_zero = cache_contribution(
        _event("c6", served="cloudy", cached=0), TABLE, multiplier=Decimal("0.1")
    )
    assert (unpriced_zero.micro, unpriced_zero.reason) == (None, "unknown_price")

    # The multiplier is configurable.
    half = cache_contribution(
        _event("c5", cached=400), TABLE, multiplier=Decimal("0.5")
    )
    assert half.micro == Decimal(200)


def test_compression_savings_reads_transform_tokens_saved():
    # 250 tokens removed by R6.4 at secondary's $1 input rate = 250 micro-USD.
    single = compression_contribution(_event("p1", routing=(_transform(250),)), TABLE)
    assert single.micro == Decimal(250)
    assert single.currency == "USD"
    assert single.reason == "tokens_removed"

    # Several transform records on one request add their token deltas.
    several = compression_contribution(
        _event("p2", routing=(_transform(200), {}, _transform(300))), TABLE
    )
    assert several.micro == Decimal(500)

    # No transform record -> 0 (no tokens were removed by compression).
    none = compression_contribution(_event("p3"), TABLE)
    assert (none.micro, none.reason) == (Decimal(0), "no_transform")

    # Requested alias is priced at $10 but routing served the cheaper
    # `secondary` alias ($1): the transform record carries the serving
    # deployment, so the compression saving is priced at the rate the request
    # was actually served at — not the requested alias.
    served_cheaper = compression_contribution(
        _event(
            "p-routed",
            requested="primary",
            served="secondary",
            routing=(
                {
                    "transform": {
                        "engine": "scie-04",
                        "tokens_saved": 250,
                        "priced_deployment": "secondary",
                    }
                },
            ),
        ),
        TABLE,
    )
    assert (
        served_cheaper.micro,
        served_cheaper.currency,
        served_cheaper.reason,
    ) == (Decimal(250), "USD", "tokens_removed")

    # Fallback attempt: the first deployment failed and the request was served
    # by `secondary`; the recorded basis is the serving deployment, not the
    # failed first choice.
    fallback_served = compression_contribution(
        _event(
            "p-fallback",
            requested="primary",
            served="secondary",
            routing=(
                {
                    "transform": {
                        "engine": "scie-04",
                        "tokens_saved": 100,
                        "priced_deployment": "secondary",
                    }
                },
            ),
        ),
        TABLE,
    )
    assert fallback_served.micro == Decimal(100)

    # Transform record without a usable delta -> null, never zero.
    for bad in (
        {"transform": {"engine": "scie-04"}},
        _transform("250"),
        _transform(-1),
        _transform(True),
        {"transform": "not-a-mapping"},
    ):
        result = compression_contribution(_event("p4", routing=(bad,)), TABLE)
        assert result.micro is None
        assert result.reason == "unknown_delta"

    # Zero tokens removed -> 0.
    zero = compression_contribution(_event("p5", routing=(_transform(0),)), TABLE)
    assert zero.micro == Decimal(0)

    # Unknown served-model price -> null.
    unpriced = compression_contribution(
        _event("p6", served="cloudy", routing=(_transform(250),)), TABLE
    )
    assert (unpriced.micro, unpriced.reason) == (None, "unknown_price")


# --- unit: per-key ledger, buckets never summed -----------------------------


def test_buckets_are_separate_per_key_and_never_summed_into_one_figure():
    events = [
        # key-1: routing 18000 micro; zero cache; no transform.
        _event("e1", key_id="key-1", prompt=1000, completion=500, cached=0),
        # key-1: routing 500*9 = 4500; cache 360; compression 250.
        _event(
            "e2",
            key_id="key-1",
            prompt=500,
            completion=0,
            cached=400,
            routing=(_transform(250),),
        ),
        # key-2: routing 2000*9 = 18000; zero cache; no transform.
        _event("e3", key_id="key-2", prompt=2000, completion=0, cached=0),
    ]
    report = aggregate_savings(events, prices=TABLE)

    assert report["enabled"] is True
    assert report["buckets"] == ["routing", "cache", "compression"]
    assert [row["key_id"] for row in report["keys"]] == ["key-1", "key-2"]
    assert [row["requests"] for row in report["keys"]] == [2, 1]

    key_1, key_2 = report["keys"]
    assert key_1["routing_savings"] == "0.022500"
    assert key_1["cache_savings"] == "0.000360"
    assert key_1["compression_savings"] == "0.000250"
    assert key_1["currency"] == "USD"
    assert key_1["unpriced_requests"] == {}

    assert key_2["routing_savings"] == "0.018000"
    assert key_2["cache_savings"] == "0.000000"
    assert key_2["compression_savings"] == "0.000000"
    assert key_2["currency"] == "USD"

    # Totals are per bucket only: there is no combined-savings figure.
    assert set(report["totals"]) == {
        "routing_savings",
        "routing_currency",
        "cache_savings",
        "cache_currency",
        "compression_savings",
        "compression_currency",
    }
    assert "total_savings" not in report
    assert "total_savings" not in report["totals"]
    assert report["totals"]["routing_savings"] == "0.040500"
    assert report["totals"]["cache_savings"] == "0.000360"
    assert report["totals"]["compression_savings"] == "0.000250"
    assert report["totals"]["routing_currency"] == "USD"
    assert report["unknown_price"] is None

    # Definitions are carried so the UI can caption each bucket honestly.
    for bucket in ("routing_savings", "cache_savings", "compression_savings"):
        assert bucket in report["definitions"]
    assert "never as zero" in report["definitions"]["unknown_price"]


def test_unknown_price_is_null_not_zero_and_taints_only_its_bucket():
    events = [
        # Fully priced request with an explicit zero cache figure.
        _event("u1", key_id="key-a", cached=0),
        # Requested alias has no price: routing is unknown, others are known.
        _event(
            "u2",
            key_id="key-a",
            requested="cloudy",
            served="secondary",
            cached=0,
        ),
    ]
    report = aggregate_savings(events, prices=TABLE)
    row = report["keys"][0]
    assert row["key_id"] == "key-a"
    assert row["routing_savings"] is None
    # u2's cached=0 is on the priced `secondary`: the cache bucket is a known
    # zero and is NOT tainted, even though u2's requested alias is unpriced.
    assert row["cache_savings"] == "0.000000"
    assert row["compression_savings"] == "0.000000"
    assert row["currency"] == "USD"
    assert row["unpriced_requests"] == {"routing": 1}
    # A bucket total is null when any key in the window is null for it;
    # other buckets still total normally.
    assert report["totals"]["routing_savings"] is None
    assert report["totals"]["cache_savings"] == "0.000000"
    assert report["totals"]["compression_savings"] == "0.000000"

    # An unpriced served model with cached=0 makes the cache bucket unknown too:
    # zero cached tokens never masks an unknown price.
    unpriced_cache = aggregate_savings(
        [
            _event("u7", key_id="key-c", requested="cloudy", served="cloudy", cached=0),
            _event("u8", key_id="key-c", served="secondary", cached=400),
        ],
        prices=TABLE,
    )
    key_c = unpriced_cache["keys"][0]
    # u7 requested=cloudy served=cloudy (routing unknown); u8 is priced.
    assert key_c["cache_savings"] is None
    assert key_c["unpriced_requests"] == {"routing": 1, "cache": 1}
    assert unpriced_cache["totals"]["cache_savings"] is None

    # A missing provider cache figure is unknown for the whole key bucket:
    # the known 360 from u4 must not be reported as the total.
    cache_events = [
        _event("u3", key_id="key-b", cached=None),
        _event("u4", key_id="key-b", cached=400),
    ]
    cache_report = aggregate_savings(cache_events, prices=TABLE)
    cache_row = cache_report["keys"][0]
    assert cache_row["cache_savings"] is None
    assert cache_row["unpriced_requests"] == {"cache": 1}
    assert cache_row["routing_savings"] == "0.036000"
    assert cache_report["totals"]["cache_savings"] is None
    assert cache_report["totals"]["routing_savings"] == "0.036000"

    # A different currency is never added to a USD bucket total.
    mixed = aggregate_savings(
        [
            _event("u5", key_id="key-usd"),
            _event("u6", key_id="key-eur", requested="primary", served="euro", cached=0),
        ],
        prices=TABLE,
    )
    by_key = {row["key_id"]: row for row in mixed["keys"]}
    assert by_key["key-eur"]["routing_savings"] is None
    assert by_key["key-eur"]["unpriced_requests"] == {"routing": 1}
    assert by_key["key-usd"]["routing_savings"] == "0.018000"
    assert mixed["totals"]["routing_savings"] is None

    # No events -> no rows, no invented zero totals.
    empty = aggregate_savings([], prices=TABLE)
    assert empty["keys"] == []
    assert empty["totals"]["routing_savings"] is None
    assert empty["totals"]["cache_savings"] is None
    assert empty["totals"]["compression_savings"] is None


def test_bucket_selection_reports_only_requested_buckets():
    report = aggregate_savings(
        [_event("b1", cached=400, routing=(_transform(250),))],
        prices=TABLE,
        buckets=("routing",),
    )
    assert report["buckets"] == ["routing"]
    row = report["keys"][0]
    assert set(row) == {
        "key_id",
        "requests",
        "routing_savings",
        "currency",
        "unpriced_requests",
    }
    assert row["routing_savings"] == "0.018000"
    assert set(report["totals"]) == {"routing_savings", "routing_currency"}


def test_price_table_reads_config_model_list_and_currency_fallback():
    table = PriceTable.from_config(_priced_config())
    assert table.input_price("primary") == (Decimal("10"), "USD")
    assert table.full_price("secondary") == (Decimal("1"), Decimal("2"), "USD")
    assert table.full_price("cloudy") is None  # no price configured
    assert table.full_price("missing") is None

    # Entries without their own currency fall back to the account currency.
    config = make_config()
    bare = config.model_list[0].model_copy(
        update={
            "input_cost_per_million_tokens": Decimal("3"),
            "output_cost_per_million_tokens": Decimal("4"),
            "currency": None,
        }
    )
    fallback = PriceTable.from_config(
        config.model_copy(update={"model_list": [bare], "currency": "GBP"})
    )
    assert fallback.full_price(bare.model_name) == (
        Decimal("3"),
        Decimal("4"),
        "GBP",
    )

    # Malformed prices are unknown, never zero.
    junk = PriceTable.from_mapping(
        {
            "bad": {
                "input_per_million": "not-a-number",
                "output_per_million": Decimal("-1"),
                "currency": "USD",
            }
        }
    )
    assert junk.full_price("bad") is None


# --- config -----------------------------------------------------------------


def test_config_adds_savings_ledger_without_breaking_existing_settings():
    # Existing configs keep loading; the ledger defaults are additive.
    config = make_config()
    ledger = config.savings_ledger
    assert ledger.enabled is True
    assert ledger.buckets == ("routing", "cache", "compression")
    assert ledger.unknown_price is None
    assert ledger.cache_read_multiplier == Decimal("0.1")

    # The ledger only adds optional settings: without a price table the
    # prices are simply unknown.
    assert PriceTable.from_config(config).input_price("primary") is None

    # Unknown prices may only be represented as null.
    with pytest.raises(ValidationError):
        SabiRouteConfig.from_mapping(
            {"model_list": [], "savings_ledger": {"unknown_price": "zero"}}
        )
    # Unknown or repeated buckets are rejected.
    with pytest.raises(ValidationError):
        SavingsLedgerSettings(buckets=("routing", "magic"))
    with pytest.raises(ValidationError):
        SavingsLedgerSettings(buckets=("routing", "routing"))
    # Multiplier must be within (0, 1].
    with pytest.raises(ValidationError):
        SavingsLedgerSettings(cache_read_multiplier=Decimal("0"))
    with pytest.raises(ValidationError):
        SavingsLedgerSettings(cache_read_multiplier=Decimal("1.5"))


# --- admin route ------------------------------------------------------------


def test_admin_ledger_route_reports_per_key_buckets(monkeypatch):
    events = [
        _event(
            "in-1",
            key_id="key-1",
            prompt=1000,
            completion=500,
            cached=0,
            created_at=datetime(2026, 12, 10, 10, 0, tzinfo=UTC),
        ),
        _event(
            "in-2",
            key_id="key-1",
            prompt=500,
            completion=0,
            cached=400,
            routing=(_transform(250),),
            created_at=datetime(2026, 12, 11, 23, 59, 59, tzinfo=UTC),
        ),
        _event(
            "in-3",
            key_id="key-2",
            prompt=2000,
            completion=0,
            cached=0,
            created_at=datetime(2026, 12, 10, 0, 0, tzinfo=UTC),
        ),
        # Half-open window [2026-12-10, 2026-12-12) excludes both boundary
        # neighbours: before from and exactly at to.
        _event(
            "out-before",
            key_id="key-1",
            created_at=datetime(2026, 12, 9, 23, 59, 59, tzinfo=UTC),
        ),
        _event(
            "out-at-to",
            key_id="key-1",
            created_at=datetime(2026, 12, 12, 0, 0, tzinfo=UTC),
        ),
    ]
    with _ledger_client(monkeypatch, events) as client:
        response = _ledger(client)
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is True
    assert body["window"] == {
        "from": "2026-12-10",
        "to": "2026-12-12",
        "timezone": "UTC",
        "from_utc": "2026-12-10T00:00:00+00:00",
        "to_utc": "2026-12-12T00:00:00+00:00",
        "interval": "[from, to)",
    }
    assert body["buckets"] == ["routing", "cache", "compression"]
    assert [row["key_id"] for row in body["keys"]] == ["key-1", "key-2"]
    assert [row["requests"] for row in body["keys"]] == [2, 1]
    key_1, key_2 = body["keys"]
    assert key_1["routing_savings"] == "0.022500"
    assert key_1["cache_savings"] == "0.000360"
    assert key_1["compression_savings"] == "0.000250"
    assert key_2["routing_savings"] == "0.018000"
    assert key_2["cache_savings"] == "0.000000"
    assert key_2["compression_savings"] == "0.000000"
    assert body["totals"]["routing_savings"] == "0.040500"
    assert body["totals"]["cache_savings"] == "0.000360"
    assert body["totals"]["compression_savings"] == "0.000250"
    assert "total_savings" not in body["totals"]
    assert "routing_savings" in body["definitions"]
    # A successful admin read carries the freshness header.
    assert SNAPSHOT_MAX_AGE_HEADER in response.headers


def test_admin_ledger_route_reports_null_for_unknown_prices(monkeypatch):
    events = [
        _event(
            "unk-1", key_id="key-1", requested="cloudy", served="secondary", cached=0
        ),
        _event(
            "unk-2", key_id="key-2", requested="primary", served="secondary", cached=0
        ),
    ]
    with _ledger_client(monkeypatch, events) as client:
        response = _ledger(client)
    assert response.status_code == 200
    body = response.json()
    key_1, key_2 = body["keys"]
    assert key_1["routing_savings"] is None
    # key-1's cached=0 is on the priced `secondary`, so cache stays a known
    # zero; the unpriced `cloudy` is only the requested alias.
    assert key_1["cache_savings"] == "0.000000"
    assert key_1["unpriced_requests"] == {"routing": 1}
    assert key_2["routing_savings"] == "0.018000"
    # key-1's unknown routing price makes only the routing total null.
    assert body["totals"]["routing_savings"] is None
    assert body["totals"]["cache_savings"] == "0.000000"
    assert body["totals"]["compression_savings"] == "0.000000"


def test_admin_ledger_route_honours_configured_multiplier(monkeypatch):
    events = [_event("m-1", cached=400)]
    config = _priced_config()
    config = config.model_copy(
        update={
            "savings_ledger": config.savings_ledger.model_copy(
                update={"cache_read_multiplier": Decimal("0.5")}
            )
        }
    )
    with _ledger_client(monkeypatch, events, config=config) as client:
        response = _ledger(client)
    assert response.status_code == 200
    assert response.json()["keys"][0]["cache_savings"] == "0.000200"


def test_admin_ledger_route_disabled_returns_no_figures(monkeypatch):
    events = [_event("d-1")]
    config = _priced_config()
    config = config.model_copy(
        update={"savings_ledger": SavingsLedgerSettings(enabled=False)}
    )
    with _ledger_client(monkeypatch, events, config=config) as client:
        response = _ledger(client)
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is False
    assert body["keys"] == []
    assert body["buckets"] == ["routing", "cache", "compression"]
    assert body["totals"]["routing_savings"] is None
    assert body["totals"]["cache_savings"] is None
    assert body["totals"]["compression_savings"] is None


def test_admin_ledger_route_validates_window(monkeypatch):
    with _ledger_client(monkeypatch, []) as client:
        reversed_range = _ledger(
            client, from_date="2026-12-12", to_date="2026-12-12"
        )
        assert reversed_range.status_code == 422
        assert (
            reversed_range.json()["detail"]["error"]["type"] == "invalid_date_range"
        )

        too_long = _ledger(client, from_date="2020-01-01", to_date="2026-01-01")
        assert too_long.status_code == 422
        assert too_long.json()["detail"]["error"]["type"] == "date_range_too_wide"

        bad_tz = _ledger(client, tz="Not/AZone")
        assert bad_tz.status_code == 422
        assert bad_tz.json()["detail"]["error"]["type"] == "unknown_timezone"

        missing = client.get(
            "/admin/usage/savings",
            params={"from": "2026-12-10"},
            headers=HEADERS,
        )
        assert missing.status_code == 422
