"""P-2 slice 3 (phase 51) — cache metrics: hit rate, saved tokens, saved cost.

Per ``docs/planning/parking-lot/P-2_semantic_caching.md`` §6 slice 3:

* A served hit is credited with the stored body's tokens at the stored
  deployment's recorded prices — the tokens the equivalent miss would buy.
* A body without usage, or a deployment without recorded prices, counts as
  an unpriced hit, never as invented savings.
* Both layers are reported separately; the admin status carries them.
* Metrics are counts and money only — never content.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
    with_deferred_features,
)
from fastapi.testclient import TestClient

from sabiroute.cache.cache_metrics import (
    EXACT_LAYER,
    SEMANTIC_LAYER,
    CacheMetrics,
    cost_micro_usd,
    usage_tokens,
)
from sabiroute.cache.response_cache import ResponseCache, ResponseCachePolicy
from sabiroute.cache.semantic_cache import SemanticCache, SemanticCachePolicy
from sabiroute.config.models import ResponseCacheSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "test-admin-p2-metrics-secret"

BODY_WITH_USAGE: dict[str, Any] = {
    "choices": [{"message": {"content": "stored"}}],
    "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
}
BODY_WITHOUT_USAGE: dict[str, Any] = {"choices": [{"message": {"content": "stored"}}]}


# --- token / cost derivation ----------------------------------------------


def test_usage_tokens_reads_the_stored_body() -> None:
    assert usage_tokens(BODY_WITH_USAGE) == (100, 50)


def test_usage_tokens_is_none_without_a_usage_object() -> None:
    assert usage_tokens(BODY_WITHOUT_USAGE) is None
    assert usage_tokens(None) is None
    assert usage_tokens({"usage": {"prompt_tokens": "many"}}) is None


def test_cost_is_exact_micro_usd_at_recorded_prices() -> None:
    # 100 in-tokens at $1/MTok + 50 out-tokens at $2/MTok = $0.0002 = 200 µUSD.
    assert cost_micro_usd(100, 50, Decimal("1"), Decimal("2")) == 200


def test_cost_rounds_half_up() -> None:
    # 1 token at $0.5/MTok = 0.5 µUSD -> 1.
    assert cost_micro_usd(1, 0, Decimal("0.5"), Decimal("0")) == 1


@pytest.mark.parametrize(
    ("input_price", "output_price"),
    [
        (None, Decimal("2")),
        (Decimal("1"), None),
        (Decimal("-1"), Decimal("2")),
        ("x", Decimal("2")),
    ],
)
def test_cost_is_none_when_unpriced(input_price: Any, output_price: Any) -> None:
    assert cost_micro_usd(100, 50, input_price, output_price) is None


# --- accumulator ----------------------------------------------------------


def test_a_hit_credits_saved_tokens_and_cost() -> None:
    metrics = CacheMetrics()
    metrics.record_hit(
        EXACT_LAYER,
        body=BODY_WITH_USAGE,
        input_price=Decimal("1"),
        output_price=Decimal("2"),
    )

    layer = metrics.snapshot()[EXACT_LAYER]
    assert layer["hits"] == 1
    assert layer["saved_prompt_tokens"] == 100
    assert layer["saved_completion_tokens"] == 50
    assert layer["saved_tokens"] == 150
    assert layer["saved_cost_micro_usd"] == 200
    assert layer["unpriced_hits"] == 0


def test_a_hit_without_usage_is_counted_but_not_credited() -> None:
    metrics = CacheMetrics()
    metrics.record_hit(
        EXACT_LAYER,
        body=BODY_WITHOUT_USAGE,
        input_price=Decimal("1"),
        output_price=Decimal("2"),
    )

    layer = metrics.snapshot()[EXACT_LAYER]
    assert layer["hits"] == 1
    assert layer["unpriced_hits"] == 1
    assert layer["saved_tokens"] == 0
    assert layer["saved_cost_micro_usd"] == 0


def test_a_hit_without_prices_is_counted_but_not_credited() -> None:
    metrics = CacheMetrics()
    metrics.record_hit(SEMANTIC_LAYER, body=BODY_WITH_USAGE, input_price=None, output_price=None)

    layer = metrics.snapshot()[SEMANTIC_LAYER]
    assert layer["hits"] == 1
    assert layer["unpriced_hits"] == 1
    assert layer["saved_cost_micro_usd"] == 0


def test_hit_rate_counts_lookups_and_hits() -> None:
    metrics = CacheMetrics()
    assert metrics.snapshot()[EXACT_LAYER]["hit_rate"] == 0.0
    for _ in range(3):
        metrics.record_lookup(EXACT_LAYER)
    metrics.record_hit(
        EXACT_LAYER,
        body=BODY_WITH_USAGE,
        input_price=Decimal("1"),
        output_price=Decimal("2"),
    )

    assert metrics.snapshot()[EXACT_LAYER]["hit_rate"] == pytest.approx(0.25)


def test_layers_are_reported_separately_and_combined() -> None:
    metrics = CacheMetrics()
    metrics.record_hit(
        EXACT_LAYER,
        body=BODY_WITH_USAGE,
        input_price=Decimal("1"),
        output_price=Decimal("2"),
    )
    metrics.record_hit(
        SEMANTIC_LAYER,
        body=BODY_WITH_USAGE,
        input_price=Decimal("1"),
        output_price=Decimal("2"),
    )

    snapshot = metrics.snapshot()
    assert snapshot[EXACT_LAYER]["hits"] == 1
    assert snapshot[SEMANTIC_LAYER]["hits"] == 1
    assert snapshot["combined"]["hits"] == 2
    assert snapshot["combined"]["saved_cost_micro_usd"] == 400


def test_an_unknown_layer_is_refused() -> None:
    metrics = CacheMetrics()
    with pytest.raises(ValueError, match="unknown cache layer"):
        metrics.record_lookup("media")


def test_metrics_carry_no_content() -> None:
    metrics = CacheMetrics()
    metrics.record_hit(
        EXACT_LAYER,
        body=BODY_WITH_USAGE,
        input_price=Decimal("1"),
        output_price=Decimal("2"),
    )
    assert "stored" not in repr(metrics.snapshot())


# --- cache status surfaces -------------------------------------------------


def test_exact_cache_status_reports_metrics() -> None:
    cache = ResponseCache(ResponseCachePolicy(enabled=True))
    cache.put("k", BODY_WITH_USAGE, "primary")
    cache.metrics.record_lookup(EXACT_LAYER)
    cache.metrics.record_hit(
        EXACT_LAYER,
        body=BODY_WITH_USAGE,
        input_price=Decimal("1"),
        output_price=Decimal("2"),
    )

    status = cache.status()
    assert status["metrics"]["saved_tokens"] == 150
    assert status["metrics"]["saved_cost_micro_usd"] == 200


def test_semantic_cache_status_reports_its_own_metrics() -> None:
    cache = SemanticCache(SemanticCachePolicy(enabled=True))
    cache.metrics.record_hit(
        SEMANTIC_LAYER,
        body=BODY_WITH_USAGE,
        input_price=Decimal("1"),
        output_price=Decimal("2"),
    )

    status = cache.status()
    assert status["metrics"]["hits"] == 1
    assert status["metrics"]["saved_cost_micro_usd"] == 200


# --- gateway path ----------------------------------------------------------


def _app(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    config = make_config()
    priced = [
        entry.model_copy(
            update={
                "input_cost_per_million_tokens": Decimal("1"),
                "output_cost_per_million_tokens": Decimal("2"),
            }
        )
        for entry in config.model_list
    ]
    config = with_deferred_features(
        config.model_copy(
            update={
                "model_list": priced,
                "response_cache": ResponseCacheSettings(enabled=True),
            }
        ),
        admin_extensions=True,
    )
    client = StubLiteLLMClient()
    state = build_gateway_state(config=config, client=client, key_store=InMemoryApiKeyStore())
    app = create_app(state=state)
    app.state.stub_client = client
    app.state.test_key = provision_test_key(state)
    return app


def _body() -> dict[str, Any]:
    return {
        "model": "primary",
        "messages": [{"role": "user", "content": "hello"}],
    }


def test_admin_status_reports_saved_tokens_after_a_real_hit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        first = client.post("/v1/chat/completions", json=_body())
        assert first.status_code == 200
        second = client.post("/v1/chat/completions", json=_body())
        assert second.status_code == 200
        assert second.headers.get("x-sabiroute-cache") == "hit"

        status = client.get("/admin/cache/status", headers={"Authorization": f"Bearer {ADMIN_KEY}"})
    assert status.status_code == 200
    document = status.json()
    metrics = document["metrics"]
    assert metrics["hits"] == 1
    # The stub provider reports usage; a hit must credit what it saved.
    assert metrics["saved_tokens"] > 0
    assert metrics["saved_cost_micro_usd"] > 0
    assert metrics["hit_rate"] > 0
    # The semantic layer is off: its metrics are present and zero.
    assert document["semantic"] is None
