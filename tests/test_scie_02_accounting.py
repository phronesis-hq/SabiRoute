"""SCIE-02 (phase 65): token estimators, provider-usage parser, pricing
profile and the benchmark dataset/replay harness.

Zero new runtime dependencies; unknown never becomes zero.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from sabiroute.benchmarks.scie import (
    load_dataset,
    replay_dataset,
    scrub_entry,
)
from sabiroute.config.models import SabiRouteConfig
from sabiroute.context_intelligence.telemetry.cost_model import (
    PricingProfile,
    profile_from_config,
)
from sabiroute.context_intelligence.token_accounting import (
    CacheUsage,
    ConservativeTokenEstimator,
    parse_provider_cache_usage,
    summarize_cache_usage,
)
from sabiroute.security.budgets import UnsupportedBudgetRequest

SECRET = "sk-live-DO-NOT-LOG-0000000000000000000000000000"


# --- provider-usage parser ---------------------------------------------------


def test_parser_reads_each_provider_shape():
    anthropic = parse_provider_cache_usage(
        {"cache_read_input_tokens": 100, "cache_creation_input_tokens": 50}
    )
    assert anthropic == CacheUsage(100, 50, "anthropic")
    openai = parse_provider_cache_usage({"prompt_tokens_details": {"cached_tokens": 30}})
    assert openai == CacheUsage(30, None, "openai")
    google = parse_provider_cache_usage({"cachedContentTokenCount": 12})
    assert google == CacheUsage(12, None, "google")


def test_parser_missing_fields_stay_none_never_zero():
    plain = parse_provider_cache_usage({"prompt_tokens": 10})
    assert plain == CacheUsage(None, None, "none")
    # a bogus count is unknown, not zero
    bogus = parse_provider_cache_usage({"prompt_tokens_details": {"cached_tokens": "x"}})
    assert bogus.cached_tokens is None
    assert parse_provider_cache_usage(None) is None


def test_negative_counts_are_unknown():
    negative = parse_provider_cache_usage({"prompt_tokens_details": {"cached_tokens": -5}})
    assert negative.cached_tokens is None


def test_summarizer_sums_known_and_keeps_unknown():
    parts = [
        CacheUsage(10, 5, "anthropic"),
        CacheUsage(None, None, "anthropic"),
    ]
    summary = summarize_cache_usage(parts)
    assert summary.cached_tokens == 10
    assert summary.cache_write_tokens == 5
    assert summary.cache_source == "anthropic"
    empty = summarize_cache_usage([])
    assert empty == CacheUsage(None, None, "unknown")


def test_summarizer_honours_allowed_sources():
    parts = [CacheUsage(40, None, "openai")]
    restricted = summarize_cache_usage(parts, allowed_sources=frozenset({"anthropic"}))
    assert restricted.cached_tokens is None
    assert restricted.cache_source == "none"


# --- estimator ---------------------------------------------------------------


def test_conservative_estimator_wraps_budget_estimator():
    estimator = ConservativeTokenEstimator()
    count = estimator.estimate([{"role": "user", "content": "hello world"}])
    assert isinstance(count, int) and count > 0


def test_estimator_fail_closed_propagates():
    # Multimodal input is unsupported: an error, never a fabricated number.
    with pytest.raises(UnsupportedBudgetRequest):
        ConservativeTokenEstimator().estimate(
            [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}]
        )


# --- pricing profile ---------------------------------------------------------


def test_unknown_price_is_none_not_zero():
    profile = PricingProfile(
        version="2026-12", currency="usd", prices={"primary": Decimal("0.000002")}
    )
    assert profile.price_per_token("primary") == Decimal("0.000002")
    assert profile.price_per_token("never-configured") is None


def test_profile_from_config_reads_existing_prices():
    config = SabiRouteConfig.from_mapping(
        {
            "model_list": [
                {
                    "model_name": "primary",
                    "litellm_params": {
                        "model": "openai/x",
                        "input_cost_per_token": "0.000002",
                    },
                }
            ]
        }
    )
    profile = profile_from_config(config)
    assert profile is not None
    assert profile.price_per_token("primary") == Decimal("0.000002")
    assert profile.price_per_token("absent") is None


def test_profile_from_config_without_prices_is_none():
    config = SabiRouteConfig.from_mapping({"model_list": []})
    assert profile_from_config(config) is None


# --- benchmark dataset + replay ----------------------------------------------


def _entry(index: int, secret: str | None = None) -> dict[str, Any]:
    return {
        "id": f"entry-{index}",
        "created_at": f"2026-12-{10 + index:02d}T00:00:00Z",
        "model": "primary",
        "messages": [
            {
                "role": "user",
                "content": f"question {index}"
                + (f" token {secret}" if secret else ""),
            }
        ],
        "baseline": {
            "latency_ms": 120.0 + index,
            "task_quality": 0.9,
            "prompt_tokens": 100 + index,
            "completion_tokens": 20,
            "cached_tokens": 0 if index % 2 else None,
        },
    }


def test_scrubber_removes_secrets(tmp_path: Path):
    dataset = tmp_path / "corpus.jsonl"
    dataset.write_text(
        "\n".join(json.dumps(_entry(i, SECRET if i == 0 else None)) for i in range(2)),
        encoding="utf-8",
    )
    raw = scrub_entry(_entry(0, SECRET))
    assert SECRET not in json.dumps(raw)
    entries = load_dataset(dataset)
    assert len(entries) == 2
    assert SECRET not in json.dumps(entries[0].messages)


def test_replay_reports_latency_quality_and_tokens(tmp_path: Path):
    dataset = tmp_path / "corpus.jsonl"
    dataset.write_text("\n".join(json.dumps(_entry(i)) for i in range(3)), encoding="utf-8")
    report = replay_dataset(load_dataset(dataset), ConservativeTokenEstimator()).as_dict()
    assert report["entries"] == 3
    assert report["estimated_input_tokens_total"] is not None
    assert report["baseline_latency_ms_avg"] == pytest.approx(121.0)
    assert report["baseline_task_quality_avg"] == pytest.approx(0.9)
    assert all(row["baseline_prompt_tokens"] is not None for row in report["rows"])


def test_replay_records_fail_closed_estimates_as_errors(tmp_path: Path):
    entry = {
        "id": "multimodal",
        "created_at": "2026-12-18T00:00:00Z",
        "model": "primary",
        "messages": [
            {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}
        ],
        "baseline": {"latency_ms": None, "task_quality": None},
    }
    dataset = tmp_path / "corpus.jsonl"
    dataset.write_text(json.dumps(entry), encoding="utf-8")
    report = replay_dataset(load_dataset(dataset), ConservativeTokenEstimator()).as_dict()
    row = report["rows"][0]
    assert row["estimated_input_tokens"] is None
    assert row["estimate_error"] == "UnsupportedBudgetRequest"
    assert report["estimated_input_tokens_total"] is None
