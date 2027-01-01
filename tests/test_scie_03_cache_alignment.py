"""SCIE-03 / TE-2 (phase 66): prompt-cache alignment, provider profiles,
breakpoint placement, drift detection, prefix immutability guard.
"""

from __future__ import annotations

import logging
import statistics
import time
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from pydantic import ValidationError

from sabiroute.config.models import DeferredFeaturesSettings, SabiRouteConfig
from sabiroute.config.validation import OptimizationPolicy, validate_config
from sabiroute.context_intelligence.cache import (
    ANTHROPIC_PROFILE,
    CANONICAL_ORDER,
    GOOGLE_PROFILE,
    OPENAI_PROFILE,
    UNKNOWN_PROFILE,
    CacheAlignmentConfig,
    PrefixImmutabilityViolation,
    align,
    guard_prefix_immutability,
    prefix_snapshot,
    profile_for,
    profiles_as_dict,
    protected_prefix_end,
    recent_drift,
    reset_drift_cache,
)
from sabiroute.context_intelligence.config import ContextIntelligenceSettings
from sabiroute.context_intelligence.policy import cache_reuse_preferred
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.request_transform import run as run_transform
from sabiroute.request_transform.compression import compress
from sabiroute.security.budgets import estimate_input_tokens
from sabiroute.security.keys import issue_api_key

ADMIN_KEY = "scie03-test-admin-key-distinct-from-client"
LOGGER = logging.getLogger("test.scie03")
ENABLED = CacheAlignmentConfig(enabled=True)


@pytest.fixture(autouse=True)
def _clean_drift() -> None:
    reset_drift_cache()


def _stable_messages() -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "developer", "content": "static context block " * 500},
        {"role": "user", "content": "first question"},
        {"role": "assistant", "content": "first answer"},
        {"role": "user", "content": "second question"},
    ]


# --- config -------------------------------------------------------------------


def test_cache_alignment_config_sample_block_loads():
    sample = {
        "enabled": True,
        "order": ["system", "tools", "context", "conversation"],
        "breakpoints": "per_stable_block",
        "min_prefix_tokens": 1024,
        "drift_detection": True,
    }
    cfg = SabiRouteConfig.from_mapping({"cache_alignment": sample})
    assert cfg.cache_alignment.enabled is True
    assert cfg.cache_alignment.order == list(CANONICAL_ORDER)
    assert cfg.cache_alignment.breakpoints == "per_stable_block"
    assert cfg.cache_alignment.min_prefix_tokens == 1024
    assert cfg.cache_alignment.drift_detection is True


def test_cache_alignment_is_disabled_by_default():
    cfg = SabiRouteConfig.from_mapping({})
    assert cfg.cache_alignment.enabled is False
    assert cfg.cache_alignment.breakpoints == "per_stable_block"
    assert cfg.cache_alignment.min_prefix_tokens == 1024


def test_non_canonical_order_and_unknown_keys_fail_validation():
    with pytest.raises(ValidationError):
        CacheAlignmentConfig.model_validate(
            {"order": ["conversation", "system", "tools", "context"]}
        )
    with pytest.raises(ValidationError):
        CacheAlignmentConfig.model_validate({"surprise": True})


# --- provider profiles ----------------------------------------------------------


def test_provider_profiles_known_and_unknown():
    assert profile_for("anthropic") is ANTHROPIC_PROFILE
    assert ANTHROPIC_PROFILE.breakpoint_mode == "explicit"
    assert ANTHROPIC_PROFILE.supports_breakpoints is True
    assert ANTHROPIC_PROFILE.max_breakpoints == 4
    assert ANTHROPIC_PROFILE.cache_read_usage_field == "cache_read_input_tokens"
    assert profile_for("openai") is OPENAI_PROFILE
    assert OPENAI_PROFILE.breakpoint_mode == "automatic"
    assert OPENAI_PROFILE.cache_read_usage_field == "prompt_tokens_details.cached_tokens"
    assert profile_for("google") is GOOGLE_PROFILE
    assert GOOGLE_PROFILE.cache_read_usage_field == "cachedContentTokenCount"
    assert profile_for("groq") is UNKNOWN_PROFILE
    assert profile_for(None) is UNKNOWN_PROFILE
    assert profile_for("ANTHROPIC ") is ANTHROPIC_PROFILE
    table = profiles_as_dict()
    assert {"anthropic", "openai", "google"} <= set(table)


# --- disabled pass-through, bypasses, ordering ---------------------------------


def test_disabled_alignment_passes_through_untouched():
    messages = _stable_messages()
    result = align(
        messages, config=CacheAlignmentConfig(), provider="anthropic"
    )
    assert result.aligned is False
    assert result.reason == "disabled"
    assert result.messages == messages
    assert protected_prefix_end(result.messages) == -1


def test_unsafe_shapes_pass_through_untouched_with_reason():
    multimodal = [
        {"role": "system", "content": "sys " * 500},
        {
            "role": "user",
            "content": [{"type": "image_url", "image_url": {"url": "x"}}],
        },
    ]
    result = align(multimodal, config=ENABLED, provider="anthropic")
    assert result.aligned is False and result.reason == "multimodal"
    assert result.messages == multimodal

    unknown_provider = align(_stable_messages(), config=ENABLED, provider="groq")
    assert unknown_provider.aligned is False
    assert unknown_provider.reason == "unknown_provider"
    assert unknown_provider.messages == _stable_messages()

    unknown_shape = align(
        [{"role": "system", "content": "s"}, "not-a-dict"],  # type: ignore[list-item]
        config=ENABLED,
        provider="anthropic",
    )
    assert unknown_shape.aligned is False and unknown_shape.reason == "unknown_shape"

    no_prefix = align(
        [{"role": "user", "content": "hello"}], config=ENABLED, provider="anthropic"
    )
    assert no_prefix.aligned is False and no_prefix.reason == "no_stable_prefix"

    assistant_first = align(
        [{"role": "assistant", "content": "hi"}, {"role": "user", "content": "yo"}],
        config=ENABLED,
        provider="anthropic",
    )
    assert assistant_first.aligned is False
    assert assistant_first.reason == "assistant_first"


def test_system_message_after_conversation_is_reordered_content_preserved():
    messages = [
        {"role": "user", "content": "hello"},
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "user", "content": "again"},
    ]
    snapshot = [dict(m) for m in messages]
    result = align(messages, config=ENABLED, provider="anthropic")
    assert result.aligned is True
    assert result.reason == "reordered"
    assert [m["role"] for m in result.messages] == ["system", "user", "user"]
    # Content untouched, caller list untouched.
    assert result.messages[0]["content"] == messages[1]["content"]
    assert messages == snapshot
    assert protected_prefix_end(result.messages) == 0


# --- breakpoint placement --------------------------------------------------------


def test_breakpoints_land_on_each_stable_block_never_in_conversation():
    messages = _stable_messages()
    result = align(messages, config=ENABLED, provider="anthropic")
    assert result.aligned is True
    assert result.breakpoints == (0, 1)
    assert result.messages[0]["cache_control"] == {"type": "ephemeral"}
    assert result.messages[1]["cache_control"] == {"type": "ephemeral"}
    for index in (2, 3, 4):
        assert "cache_control" not in result.messages[index]
    # Original input not mutated.
    assert all("cache_control" not in m for m in messages)


def test_breakpoint_attaches_to_last_text_block_and_never_edits_content():
    messages = [
        {
            "role": "system",
            "content": [
                {"type": "text", "text": "stable prompt " * 500},
                {"type": "text", "text": "tail"},
            ],
        },
        {"role": "user", "content": "hi"},
    ]
    result = align(messages, config=ENABLED, provider="anthropic")
    assert result.aligned is True
    blocks = result.messages[0]["content"]
    assert "cache_control" not in blocks[0]
    assert blocks[1]["cache_control"] == {"type": "ephemeral"}
    assert blocks[1]["text"] == "tail"
    assert "cache_control" not in messages[0]["content"][1]


def test_volatile_tail_is_never_covered_by_a_breakpoint():
    messages = [
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "system", "content": "tail system " * 500},
        {"role": "user", "content": "hi"},
    ]
    result = align(
        messages,
        config=ENABLED,
        provider="anthropic",
        volatile_indices=frozenset({1}),
    )
    assert result.aligned is True
    assert result.breakpoints == (0,)
    assert "cache_control" not in result.messages[1]


def test_breakpoints_skipped_below_min_prefix_tokens():
    messages = [
        {"role": "system", "content": "tiny"},
        {"role": "user", "content": "hi"},
    ]
    result = align(messages, config=ENABLED, provider="anthropic")
    assert result.aligned is False
    assert result.reason == "prefix_below_min_tokens"
    assert result.messages == messages


def test_automatic_provider_gets_ordering_but_no_breakpoints():
    messages = _stable_messages()
    result = align(messages, config=ENABLED, provider="openai")
    assert result.aligned is True
    assert result.reason == "automatic_prefix"
    assert result.breakpoints == ()
    assert result.messages == messages
    assert protected_prefix_end(result.messages) == -1


def test_existing_cache_control_is_not_destructively_reordered():
    late = {
        "role": "system",
        "content": "late system " * 500,
        "cache_control": {"type": "ephemeral"},
    }
    messages = [{"role": "user", "content": "hello"}, late]
    result = align(messages, config=ENABLED, provider="anthropic")
    assert result.aligned is False
    assert result.reason == "existing_cache_control"
    assert result.messages == messages
    assert result.messages[0]["role"] == "user"

    # Client placed breakpoints at a non-canonical position: placement wins.
    partial = [
        {
            "role": "system",
            "content": "stable system prompt " * 500,
            "cache_control": {"type": "ephemeral"},
        },
        {"role": "developer", "content": "static context block " * 500},
        {"role": "user", "content": "hello"},
    ]
    result = align(partial, config=ENABLED, provider="anthropic")
    assert result.aligned is False
    assert result.reason == "existing_cache_control"
    assert result.messages == partial


# --- review-r1 PR #286 fixes: volatility across reorder ------------------------------


def test_volatile_trailing_system_never_gets_breakpoint_after_reorder():
    # HIGH: volatile indices are payload-order; the reorder moves the volatile
    # system, so the volatile flag must move with it.
    messages = [
        {"role": "user", "content": "hello"},
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "system", "content": "volatile injected tail " * 500},
    ]
    result = align(
        messages,
        config=ENABLED,
        provider="anthropic",
        volatile_indices=frozenset({2}),
    )
    assert result.aligned is True
    assert result.reason == "reordered"
    assert [m["role"] for m in result.messages] == ["system", "system", "user"]
    assert result.breakpoints == (0,)
    assert result.messages[0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in result.messages[1]
    assert protected_prefix_end(result.messages) == 0


def test_reordered_sole_volatile_system_message_is_never_breakpointed():
    messages = [
        {"role": "user", "content": "hello"},
        {"role": "system", "content": "volatile tail " * 1000},
    ]
    result = align(
        messages,
        config=ENABLED,
        provider="anthropic",
        volatile_indices=frozenset({1}),
    )
    assert result.aligned is False
    assert result.reason == "no_stable_block"
    assert protected_prefix_end(result.messages) == -1


# --- review-r1 PR #286 fixes: developer static context canonicalisation --------------


def test_developer_context_after_conversation_is_canonicalised():
    messages = [
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "user", "content": "hello"},
        {"role": "developer", "content": "static context block " * 500},
        {"role": "user", "content": "again"},
    ]
    result = align(messages, config=ENABLED, provider="anthropic")
    assert result.aligned is True
    assert result.reason == "reordered"
    assert [m["role"] for m in result.messages] == [
        "system",
        "developer",
        "user",
        "user",
    ]
    assert result.breakpoints == (0, 1)
    assert result.messages[0]["cache_control"] == {"type": "ephemeral"}
    assert result.messages[1]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in result.messages[2]


def test_developer_only_request_is_aligned_without_system_message():
    tools = [{"name": "lookup"}]
    messages = [
        {"role": "developer", "content": "static context block " * 500},
        {"role": "user", "content": "hello"},
    ]
    result = align(
        messages,
        config=ENABLED,
        provider="anthropic",
        tools=tools,
        key="dev-key",
        route="r",
    )
    assert result.aligned is True
    assert result.reason == "aligned"
    assert result.breakpoints == (0,)
    assert result.messages[0]["cache_control"] == {"type": "ephemeral"}
    first_digest = result.prefix_digest
    assert first_digest is not None

    changed = [
        {"role": "developer", "content": "different context block " * 500},
        {"role": "user", "content": "hello"},
    ]
    second = align(
        changed,
        config=ENABLED,
        provider="anthropic",
        tools=tools,
        key="dev-key",
        route="r",
    )
    assert second.prefix_digest != first_digest
    assert "context_changed" in second.drift


# --- review-r1 PR #286 fixes: tool-level cache_control budget ------------------------


def test_tool_level_cache_control_markers_count_against_breakpoint_budget():
    messages = _stable_messages()  # stable ends (0, 1)
    four_tools = [
        {"name": f"tool{i}", "cache_control": {"type": "ephemeral"}}
        for i in range(4)
    ]
    exhausted = align(messages, config=ENABLED, provider="anthropic", tools=four_tools)
    assert exhausted.aligned is True
    assert exhausted.reason == "breakpoint_budget_exhausted"
    assert exhausted.breakpoints == ()
    assert protected_prefix_end(exhausted.messages) == -1
    assert all("cache_control" not in m for m in exhausted.messages)

    three_tools = four_tools[:3]
    limited = align(messages, config=ENABLED, provider="anthropic", tools=three_tools)
    assert limited.breakpoints == (0,)
    assert limited.messages[0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in limited.messages[1]


def test_mixed_tool_and_message_breakpoints_are_idempotent_within_budget():
    messages = _stable_messages()
    three_tools = [
        {"name": f"tool{i}", "cache_control": {"type": "ephemeral"}}
        for i in range(3)
    ]
    first = align(messages, config=ENABLED, provider="anthropic", tools=three_tools)
    assert first.breakpoints == (0,)
    second = align(
        first.messages, config=ENABLED, provider="anthropic", tools=three_tools
    )
    assert second.aligned is True
    assert second.reason == "already_aligned"
    assert second.messages == first.messages
    assert second.prefix_digest == first.prefix_digest


# --- review-r1 PR #286 re-review fixes ------------------------------------------------


def test_later_block_breakpoint_never_covers_an_earlier_volatile_message():
    messages = [
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "system", "content": "volatile injected tail " * 500},
        {"role": "developer", "content": "static context block " * 500},
        {"role": "user", "content": "hello"},
    ]
    result = align(
        messages,
        config=ENABLED,
        provider="anthropic",
        volatile_indices=frozenset({1}),
    )
    assert result.aligned is True
    assert result.breakpoints == (0,)
    assert "cache_control" not in result.messages[1]
    assert "cache_control" not in result.messages[2]
    assert protected_prefix_end(result.messages) == 0


def test_volatile_system_before_developer_drops_every_breakpoint():
    messages = [
        {"role": "system", "content": "volatile system " * 500},
        {"role": "developer", "content": "static context block " * 500},
        {"role": "user", "content": "hello"},
    ]
    result = align(
        messages,
        config=ENABLED,
        provider="anthropic",
        volatile_indices=frozenset({0}),
    )
    assert result.aligned is False
    assert result.reason == "no_stable_block"
    assert protected_prefix_end(result.messages) == -1


def test_developer_before_system_is_reordered_and_system_enters_digest():
    inverted = [
        {"role": "developer", "content": "static context block " * 500},
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "user", "content": "hello"},
    ]
    canonical = [
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "developer", "content": "static context block " * 500},
        {"role": "user", "content": "hello"},
    ]
    result = align(inverted, config=ENABLED, provider="anthropic")
    assert result.aligned is True
    assert result.reason == "reordered"
    assert [m["role"] for m in result.messages] == ["system", "developer", "user"]
    assert result.breakpoints == (0, 1)
    assert result.messages[0]["cache_control"] == {"type": "ephemeral"}
    assert result.messages[1]["cache_control"] == {"type": "ephemeral"}
    # The system message is part of the prefix digest.
    expected = align(canonical, config=ENABLED, provider="anthropic")
    assert result.prefix_digest == expected.prefix_digest


def test_volatile_developer_remapped_through_system_developer_reorder():
    messages = [
        {"role": "developer", "content": "volatile context " * 500},
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "user", "content": "hello"},
    ]
    result = align(
        messages,
        config=ENABLED,
        provider="anthropic",
        volatile_indices=frozenset({0}),
    )
    assert result.aligned is True
    assert [m["role"] for m in result.messages] == ["system", "developer", "user"]
    assert result.breakpoints == (0,)
    assert result.messages[0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in result.messages[1]


# --- idempotence and drift ---------------------------------------------------------


def test_alignment_is_idempotent():
    messages = _stable_messages()
    first = align(messages, config=ENABLED, provider="anthropic", key="k1", route="r")
    second = align(
        first.messages, config=ENABLED, provider="anthropic", key="k1", route="r"
    )
    assert first.aligned is True
    assert second.aligned is True
    assert second.reason == "already_aligned"
    assert second.messages == first.messages
    assert second.prefix_digest == first.prefix_digest
    assert second.drift == ()


def test_identical_requests_same_key_same_digest_no_drift():
    messages = _stable_messages()
    first = align(messages, config=ENABLED, provider="anthropic", key="k2", route="r")
    second = align(messages, config=ENABLED, provider="anthropic", key="k2", route="r")
    assert first.prefix_digest == second.prefix_digest
    assert second.drift == ()
    assert recent_drift() == []


def test_tool_schema_change_is_reported_as_drift():
    messages = _stable_messages()
    first = align(
        messages,
        config=ENABLED,
        provider="anthropic",
        tools=[{"name": "lookup", "schema": {"a": 1}}],
        key="k3",
        route="r",
    )
    second = align(
        messages,
        config=ENABLED,
        provider="anthropic",
        tools=[{"name": "lookup", "schema": {"a": 2}}],
        key="k3",
        route="r",
    )
    assert "tool_schema_changed" in second.drift
    record = recent_drift()[-1]
    assert record["key"] == "k3" and record["route"] == "r"
    assert "tool_schema_changed" in record["reasons"]
    assert first.prefix_digest != second.prefix_digest


def test_system_prompt_change_is_reported_as_drift():
    base = _stable_messages()
    align(base, config=ENABLED, provider="anthropic", key="k4", route="r")
    changed = [dict(m) for m in base]
    changed[0] = {"role": "system", "content": "a different system prompt " * 500}
    result = align(changed, config=ENABLED, provider="anthropic", key="k4", route="r")
    assert "system_prompt_changed" in result.drift


def test_context_block_removal_is_reported_as_ordering_drift():
    base = _stable_messages()
    align(base, config=ENABLED, provider="anthropic", key="k5", route="r")
    without_context = [base[0], base[2], base[3], base[4]]
    result = align(
        without_context, config=ENABLED, provider="anthropic", key="k5", route="r"
    )
    assert "ordering_changed" in result.drift
    assert "context_changed" in result.drift


def test_drift_detection_disabled_records_nothing():
    cfg = CacheAlignmentConfig(enabled=True, drift_detection=False)
    base = _stable_messages()
    align(base, config=cfg, provider="anthropic", key="k6", route="r")
    changed = [dict(m) for m in base]
    changed[0] = {"role": "system", "content": "changed " * 500}
    result = align(changed, config=cfg, provider="anthropic", key="k6", route="r")
    assert result.drift == ()
    assert recent_drift() == []


def test_prefix_snapshot_excludes_conversation_turns():
    base = _stable_messages()
    extended = base + [
        {"role": "assistant", "content": "next answer"},
        {"role": "user", "content": "next question"},
    ]
    aligned_base = align(base, config=ENABLED, provider="anthropic").messages
    aligned_ext = align(extended, config=ENABLED, provider="anthropic").messages
    assert prefix_snapshot(aligned_base).digest == prefix_snapshot(aligned_ext).digest


# --- R6.4 interaction ----------------------------------------------------------------


@pytest.mark.parametrize("ratio", [0.25, 0.5, 0.75])
@pytest.mark.parametrize("turns", [0, 2, 6])
def test_compression_never_removes_a_message_at_or_before_last_breakpoint(
    ratio: float, turns: int
) -> None:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "developer", "content": "static context block " * 500},
    ]
    for i in range(turns):
        messages.append({"role": "user", "content": f"user {i} " + "filler " * 80})
        messages.append(
            {"role": "assistant", "content": f"answer {i} " + "filler " * 80}
        )
    messages.append({"role": "user", "content": "latest question"})
    aligned = align(messages, config=ENABLED, provider="anthropic").messages
    end = protected_prefix_end(aligned)
    assert end >= 1
    out = compress(aligned, max_ratio=ratio, count_tokens=estimate_input_tokens)
    assert out[: end + 1] == aligned[: end + 1]
    guard_prefix_immutability(aligned, out)


def test_guard_refuses_a_rewritten_protected_prefix():
    aligned = align(_stable_messages(), config=ENABLED, provider="anthropic").messages
    end = protected_prefix_end(aligned)
    assert end == 1
    rewritten = [dict(m) for m in aligned]
    rewritten[0]["content"] = "rewritten"
    with pytest.raises(PrefixImmutabilityViolation) as excinfo:
        guard_prefix_immutability(aligned, rewritten)
    assert excinfo.value.indices == (0,)
    assert excinfo.value.last_breakpoint == end

    dropped = aligned[1:]
    with pytest.raises(PrefixImmutabilityViolation):
        guard_prefix_immutability(aligned, dropped)


def test_pipeline_preserves_aligned_prefix_under_compression():
    messages = _stable_messages() + [
        {"role": "assistant", "content": "filler " * 200},
        {"role": "user", "content": "filler " * 200},
        {"role": "assistant", "content": "filler " * 200},
        {"role": "user", "content": "latest question"},
    ]
    aligned = align(messages, config=ENABLED, provider="anthropic").messages
    end = protected_prefix_end(aligned)
    outcome = run_transform(
        messages=aligned,
        policy=OptimizationPolicy(enabled=True, max_ratio=0.25),
        request_id="scie03-pipeline",
        logger=LOGGER,
    )
    assert outcome.messages[: end + 1] == aligned[: end + 1]
    guard_prefix_immutability(aligned, outcome.messages)


# --- cache-aware optimization decision -----------------------------------------------


def test_cache_reuse_preferred_over_small_savings():
    # Unknown usage is never a cache hit.
    assert (
        cache_reuse_preferred(
            cached_prefix_tokens=None,
            estimated_savings_tokens=10,
            min_savings_tokens=100,
        )
        is False
    )
    assert (
        cache_reuse_preferred(
            cached_prefix_tokens=0,
            estimated_savings_tokens=10,
            min_savings_tokens=100,
        )
        is False
    )
    # A live cached prefix beats a small saving.
    assert (
        cache_reuse_preferred(
            cached_prefix_tokens=2048,
            estimated_savings_tokens=50,
            min_savings_tokens=100,
        )
        is True
    )
    # A saving above the floor wins over reuse.
    assert (
        cache_reuse_preferred(
            cached_prefix_tokens=2048,
            estimated_savings_tokens=500,
            min_savings_tokens=100,
        )
        is False
    )
    # Preference off: never skip the optimizer.
    assert (
        cache_reuse_preferred(
            cached_prefix_tokens=2048,
            estimated_savings_tokens=1,
            min_savings_tokens=100,
            prefer_cache_reuse=False,
        )
        is False
    )


# --- latency ------------------------------------------------------------------------


def test_alignment_p50_under_two_ms_on_twenty_messages():
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": "stable system prompt " * 500},
        {"role": "developer", "content": "static context block " * 500},
    ]
    for i in range(9):
        messages.append(
            {"role": "user", "content": f"question {i} " + "detail " * 40}
        )
        messages.append(
            {"role": "assistant", "content": f"answer {i} " + "detail " * 40}
        )
    assert len(messages) == 20
    align(messages, config=ENABLED, provider="anthropic")  # warm-up
    samples: list[float] = []
    for _ in range(30):
        start = time.perf_counter()
        align(messages, config=ENABLED, provider="anthropic")
        samples.append((time.perf_counter() - start) * 1000.0)
    p50 = statistics.median(samples)
    assert p50 < 2.0, f"alignment p50 {p50:.3f} ms exceeds 2 ms"


# --- admin endpoint -------------------------------------------------------------------


def _app(monkeypatch: pytest.MonkeyPatch, config: SabiRouteConfig) -> TestClient:
    config = config.model_copy(
        update={
            "context_intelligence": ContextIntelligenceSettings(enabled=True),
            "deferred_features": DeferredFeaturesSettings(scie=True),
        }
    )
    state = build_gateway_state(
        config=config, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    return TestClient(create_app(state=state))


def test_cache_alignment_endpoint_requires_admin(monkeypatch):
    with _app(monkeypatch, make_config()) as client:
        assert client.get("/internal/context/cache-alignment").status_code == 401


def test_cache_alignment_endpoint_reports_config_profiles_and_drift(monkeypatch):
    align(
        _stable_messages(),
        config=ENABLED,
        provider="anthropic",
        tools=[{"name": "a"}],
        key="endpoint-key",
        route="r",
    )
    align(
        _stable_messages(),
        config=ENABLED,
        provider="anthropic",
        tools=[{"name": "b"}],
        key="endpoint-key",
        route="r",
    )
    config = make_config().model_copy(
        update={"cache_alignment": CacheAlignmentConfig(enabled=True)}
    )
    with _app(monkeypatch, config) as client:
        body = client.get(
            "/internal/context/cache-alignment",
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        ).json()
    assert body["config"]["enabled"] is True
    assert body["config"]["order"] == list(CANONICAL_ORDER)
    assert body["provider_profiles"]["anthropic"]["breakpoint_mode"] == "explicit"
    assert body["provider_profiles"]["openai"]["breakpoint_mode"] == "automatic"
    assert body["recent_drift"]
    assert "tool_schema_changed" in body["recent_drift"][-1]["reasons"]


# --- request-path seam (api/completions.py) ------------------------------------------


class _CapturingStub(StubLiteLLMClient):
    """Records the messages each attempt actually sent to the provider."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[list[dict[str, Any]]] = []

    async def chat_completion(self, decision, messages, **extra):  # noqa: ANN001
        self.sent.append([dict(message) for message in messages])
        return await super().chat_completion(decision, messages, **extra)


def _claude_config(alignment: CacheAlignmentConfig | None = None) -> SabiRouteConfig:
    payload: dict[str, Any] = {
        "model_list": [
            {
                "model_name": "claude-test",
                "capabilities": {"chat": True},
                "litellm_params": {
                    "model": "anthropic/claude-3-5-sonnet-20241022",
                    "api_key": "os.environ/ANTHROPIC_API_KEY",
                },
            }
        ]
    }
    if alignment is not None:
        payload["cache_alignment"] = alignment.model_dump()
    return validate_config(SabiRouteConfig.from_mapping(payload))


def _post_chat(
    config: SabiRouteConfig,
    stub: _CapturingStub,
    messages: list[dict[str, Any]],
) -> int:
    store = InMemoryApiKeyStore()
    state = build_gateway_state(config=config, client=stub, key_store=store)
    _, secret = issue_api_key(store, project_id="p-scie03", name="client")
    with TestClient(create_app(state=state)) as client:
        response = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {secret}"},
            json={"model": "claude-test", "messages": messages},
        )
    return response.status_code


def test_request_path_aligns_when_enabled_and_passes_through_when_disabled():
    system = {"role": "system", "content": "stable system prompt " * 500}
    user = {"role": "user", "content": "hello"}
    messages = [system, user]

    disabled_stub = _CapturingStub()
    assert _post_chat(_claude_config(), disabled_stub, messages) == 200
    assert disabled_stub.sent == [[system, user]]

    enabled_stub = _CapturingStub()
    config = _claude_config(alignment=CacheAlignmentConfig(enabled=True))
    assert _post_chat(config, enabled_stub, messages) == 200
    sent = enabled_stub.sent[0]
    assert sent[0]["cache_control"] == {"type": "ephemeral"}
    assert sent[0]["content"] == system["content"]
    assert sent[1] == user
    # Caller payload not mutated.
    assert "cache_control" not in system
