"""SCIE-01 (phase 64): contracts, config validation and policy selection.

Covers the acceptance criteria in the SCIE-01 brief: disabled-by-default,
observe never changes payloads, invalid settings fail validation, and the
policy rules (mode precedence, most-restrictive-wins, at-most-one-lossy,
lossless stacking only when non-conflicting).
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from pydantic import ValidationError

from sabiroute.config.models import DeferredFeaturesSettings, SabiRouteConfig
from sabiroute.context_intelligence.classifier import classify_content
from sabiroute.context_intelligence.config import ContextIntelligenceSettings
from sabiroute.context_intelligence.contracts import (
    FailurePolicy,
    LossClass,
    OptimizationContext,
    OptimizerDescriptor,
)
from sabiroute.context_intelligence.dispatcher import OptimizerRegistry
from sabiroute.context_intelligence.errors import OptimizerUnavailable
from sabiroute.context_intelligence.inspector import inspect_request
from sabiroute.context_intelligence.policy import (
    TenantPolicy,
    effective_mode,
    select,
)
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "scie-test-admin-key-distinct-from-client"


def descriptor(
    name: str,
    loss_class: LossClass,
    *,
    version: str = "1.0.0",
    content_types: frozenset[str] = frozenset({"natural_language", "json"}),
    conflicts_with: frozenset[str] = frozenset(),
) -> OptimizerDescriptor:
    return OptimizerDescriptor(
        name=name,
        version=version,
        loss_class=loss_class,
        deterministic=True,
        max_execution_time_ms=100,
        max_input_bytes=1_048_576,
        supported_content_types=content_types,
        failure_policy=FailurePolicy.SKIP,
        conflicts_with=conflicts_with,
    )


def context(content_type: str = "natural_language") -> OptimizationContext:
    return OptimizationContext(
        tenant_id="t1",
        request_id="r1",
        provider=None,
        model=None,
        workload="chat",
        query=None,
        token_budget=None,
        cache_sensitive=False,
        content_type=content_type,
    )


def settings(**overrides: Any) -> ContextIntelligenceSettings:
    # §4.2 default: an optimizer absent from the block is not enabled, so
    # the tests name the ones they exercise explicitly. ``semantic`` is
    # absent here: config defaults it to irreversible_lossy, and the tests
    # that use a semantic descriptor declare the matching class.
    raw: dict[str, Any] = {
        "enabled": True,
        "mode": "balanced",
        "optimizers": {name: {} for name in ("json", "logs", "terminal", "diffs")},
    }
    raw.update(overrides)
    return ContextIntelligenceSettings.model_validate(raw)


# --- configuration validation ------------------------------------------------


def test_absent_block_is_disabled():
    cfg = SabiRouteConfig.from_mapping({})
    assert cfg.context_intelligence.enabled is False
    assert cfg.context_intelligence.mode.value == "observe"


def test_unknown_mode_fails_validation():
    with pytest.raises(ValidationError):
        ContextIntelligenceSettings.model_validate({"mode": "turbo"})


def test_negative_limits_fail_validation():
    with pytest.raises(ValidationError):
        ContextIntelligenceSettings.model_validate(
            {"budgets": {"max_inspection_ms": -1}}
        )


def test_invalid_ttl_fails_validation():
    with pytest.raises(ValidationError):
        ContextIntelligenceSettings.model_validate(
            {"recovery": {"default_ttl_seconds": 700_000, "max_ttl_seconds": 600}}
        )


def test_unknown_optimizer_name_fails_validation():
    with pytest.raises(ValidationError):
        ContextIntelligenceSettings.model_validate(
            {"optimizers": {"semantic-compressor": {}}}
        )


def test_lossy_optimizer_without_recovery_fails_validation():
    with pytest.raises(ValidationError):
        ContextIntelligenceSettings.model_validate(
            {
                "optimizers": {
                    "semantic": {"loss_class": "irreversible_lossy"}
                },
                "recovery": {"require_recovery_for_lossy": False},
            }
        )


def test_observe_mode_cannot_enable_lossy_optimizer():
    with pytest.raises(ValidationError):
        ContextIntelligenceSettings.model_validate(
            {"mode": "observe", "optimizers": {"json": {"loss_class": "reversible_lossy"}}}
        )


def test_bogus_loss_class_fails_validation():
    # review-r1 HIGH 1 on PR #284: loss_class is the enum, not a bare str.
    with pytest.raises(ValidationError):
        ContextIntelligenceSettings.model_validate(
            {"optimizers": {"json": {"loss_class": "bogus"}}}
        )
    with pytest.raises(ValidationError):
        ContextIntelligenceSettings.model_validate(
            {"optimizers": {"json": {"mode": "bogus"}}}
        )


def test_spec_42_sample_block_loads():
    # review-r1 HIGH 2 on PR #284: the spec's published sample must load.
    block = {
        "enabled": True,
        "mode": "balanced",
        "budgets": {
            "max_inspection_ms": 25,
            "max_optimization_ms": 150,
            "max_request_bytes": 8388608,
            "max_recovery_object_bytes": 33554432,
            "minimum_expected_token_savings": 64,
            "minimum_expected_cost_savings_ratio": 0.02,
        },
        "token_accounting": {
            "estimator": "provider_tokenizer_when_available",
            "fallback_estimator": "conservative",
            "record_estimates": True,
            "prefer_provider_reported_usage": True,
        },
        "cache": {
            "preserve_stable_prefix": True,
            "allow_prefix_mutation": False,
            "prefer_cache_reuse_over_small_savings": True,
            "provider_specific_controls": True,
            "record_cache_read_tokens": True,
            "record_cache_write_tokens": True,
        },
        "recovery": {
            "enabled": True,
            "backend": "local",
            "encrypt_at_rest": True,
            "default_ttl_seconds": 86400,
            "max_ttl_seconds": 604800,
            "require_recovery_for_lossy": True,
            "tenant_isolation": "strict",
        },
        "safety": {
            "protect_code": True,
            "protect_json": True,
            "protect_secrets": True,
            "protect_system_instructions": True,
            "protect_tool_schemas": True,
            "protect_legal_and_policy_text": True,
            "reject_unknown_content_type_for_lossy": True,
        },
        "optimizers": {
            "json": {
                "enabled": True,
                "mode": "lossless",
                "remove_null_fields": True,
                "remove_empty_fields": False,
                "preserve_key_order": True,
            },
            "logs": {
                "enabled": True,
                "deduplicate_repeated_lines": True,
                "preserve_first_and_last_occurrence": True,
                "preserve_timestamps": True,
                "preserve_error_causes": True,
            },
            "terminal": {
                "enabled": True,
                "summarize_known_commands": True,
                "preserve_exit_code": True,
                "preserve_stderr": True,
            },
            "diffs": {
                "enabled": True,
                "preserve_hunks": True,
                "preserve_file_paths": True,
                "preserve_line_numbers": True,
            },
            "semantic": {
                "enabled": False,
                "require_recovery": True,
                "minimum_quality_score": 0.98,
                "allowed_content_types": ["natural_language"],
            },
        },
    }
    parsed = ContextIntelligenceSettings.model_validate(block)
    assert parsed.optimizers["json"].effective_loss_class() is LossClass.LOSSLESS
    assert parsed.optimizers["semantic"].minimum_quality_score == 0.98


def test_conflicting_mode_and_loss_class_rejected():
    with pytest.raises(ValidationError):
        ContextIntelligenceSettings.model_validate(
            {"optimizers": {"json": {"mode": "reversible_lossy", "loss_class": "lossless"}}}
        )


def test_disabled_selects_nothing():
    # review-r1 HIGH 3 on PR #284.
    disabled = ContextIntelligenceSettings.model_validate({"enabled": False, "mode": "aggressive"})
    decision = select(
        disabled,
        context(),
        [descriptor("json", LossClass.LOSSLESS),
         descriptor("semantic", LossClass.IRREVERSIBLE_LOSSY)],
    )
    assert decision.primary_lossy is None
    assert decision.lossless_stack == ()


# --- dispatcher --------------------------------------------------------------


def test_registry_unknown_name_raises_optimizer_unavailable():
    registry = OptimizerRegistry()
    with pytest.raises(OptimizerUnavailable):
        registry.get("json", "1.0.0")
    with pytest.raises(OptimizerUnavailable):
        registry.latest("json")


def test_registry_round_trip_and_duplicate_refusal():
    registry = OptimizerRegistry()
    registry.register(descriptor("json", LossClass.LOSSLESS))
    registry.register(descriptor("semantic", LossClass.REVERSIBLE_LOSSY, version="2.0.0"))
    assert registry.get("json", "1.0.0").name == "json"
    assert registry.latest("semantic").version == "2.0.0"
    assert registry.known_names() == frozenset({"json", "semantic"})
    with pytest.raises(OptimizerUnavailable):
        registry.register(descriptor("json", LossClass.LOSSLESS))


# --- policy selection --------------------------------------------------------


def test_mode_precedence_observe_never_selects():
    decision = select(
        settings(mode="observe"),
        context(),
        [descriptor("json", LossClass.LOSSLESS),
         descriptor("semantic", LossClass.REVERSIBLE_LOSSY)],
    )
    assert decision.primary_lossy is None
    assert decision.lossless_stack == ()


def test_mode_safe_allows_only_lossless():
    decision = select(
        settings(mode="safe"),
        context(),
        [descriptor("semantic", LossClass.REVERSIBLE_LOSSY)],
    )
    assert decision.primary_lossy is None


def test_mode_balanced_allows_reversible_but_not_irreversible():
    ok = select(
        settings(
            mode="balanced",
            optimizers={"semantic": {"loss_class": "reversible_lossy"}},
        ),
        context(),
        [descriptor("semantic", LossClass.REVERSIBLE_LOSSY)],
    )
    assert ok.primary_lossy is not None
    refused = select(
        settings(
            mode="balanced",
            optimizers={"semantic": {"loss_class": "irreversible_lossy"}},
        ),
        context(),
        [descriptor("semantic", LossClass.IRREVERSIBLE_LOSSY)],
    )
    assert refused.primary_lossy is None


def test_semantic_defaults_to_irreversible_and_probe_refused():
    # review-r1 HIGH on re-review: the config's semantic entry is the
    # authority, and §6.5 rule 1 refuses lossy-without-recovery at load.
    with pytest.raises(ValidationError):
        ContextIntelligenceSettings.model_validate(
            {
                "enabled": True,
                "mode": "aggressive",
                "optimizers": {"semantic": {"enabled": True}},
                "recovery": {"enabled": False},
            }
        )
    cfg = ContextIntelligenceSettings.model_validate(
        {"enabled": True, "mode": "aggressive", "optimizers": {"semantic": {"enabled": True}}}
    )
    assert cfg.optimizers["semantic"].effective_loss_class() is LossClass.IRREVERSIBLE_LOSSY


def test_descriptor_must_match_config_loss_class():
    cfg = settings(optimizers={"semantic": {"loss_class": "reversible_lossy"}})
    ok = select(cfg, context(), [descriptor("semantic", LossClass.REVERSIBLE_LOSSY)])
    assert ok.primary_lossy is not None
    mismatch = select(cfg, context(), [descriptor("semantic", LossClass.LOSSLESS)])
    assert mismatch.primary_lossy is None


def test_most_restrictive_wins_when_tenant_conflicts():
    base = settings(mode="aggressive")
    assert effective_mode(base, TenantPolicy(mode="safe")) is not base.mode
    assert effective_mode(base, TenantPolicy(mode="aggressive")) == base.mode
    decision = select(
        base,
        context(),
        [descriptor("json", LossClass.LOSSLESS),
         descriptor("semantic", LossClass.IRREVERSIBLE_LOSSY)],
        tenant=TenantPolicy(disallowed_loss_classes=frozenset({LossClass.IRREVERSIBLE_LOSSY})),
    )
    assert decision.primary_lossy is None
    decision2 = select(
        base,
        context(),
        [descriptor("json", LossClass.LOSSLESS)],
        tenant=TenantPolicy(disallowed_loss_classes=frozenset({LossClass.LOSSLESS})),
    )
    assert decision2.lossless_stack == ()


def test_at_most_one_primary_lossy_per_segment():
    decision = select(
        settings(
            optimizers={
                "logs": {"loss_class": "reversible_lossy"},
                "terminal": {"loss_class": "reversible_lossy"},
            }
        ),
        context(),
        [
            descriptor("logs", LossClass.REVERSIBLE_LOSSY),
            descriptor("terminal", LossClass.REVERSIBLE_LOSSY),
        ],
    )
    assert decision.primary_lossy is not None
    assert decision.primary_lossy.name == "logs"  # deterministic stable order


def test_lossless_stacks_only_when_non_conflicting():
    clean = select(
        settings(),
        context(),
        [descriptor("logs", LossClass.LOSSLESS), descriptor("terminal", LossClass.LOSSLESS)],
    )
    assert [d.name for d in clean.lossless_stack] == ["logs", "terminal"]
    conflicting = select(
        settings(),
        context(),
        [
            descriptor("logs", LossClass.LOSSLESS, conflicts_with=frozenset({"terminal"})),
            descriptor("terminal", LossClass.LOSSLESS),
        ],
    )
    assert [d.name for d in conflicting.lossless_stack] == ["logs"]


def test_optimizer_block_disable_excludes_candidate():
    cfg = settings(optimizers={"json": {"enabled": False}})
    decision = select(cfg, context(), [descriptor("json", LossClass.LOSSLESS)])
    assert decision.lossless_stack == ()


# --- observe-only inspection -------------------------------------------------

CORPUS: list[dict[str, Any]] = [
    {"role": "user", "content": "hello there"},
    {"role": "system", "content": "You are helpful."},
    {"role": "user", "content": [{"type": "text", "text": '{"a": 1}'}, {"type": "image_url"}]},
    {"role": "assistant", "content": None},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x"}]},
    {"role": "user", "content": 12345},
]


def test_observe_inspection_never_mutates_payload():
    cfg = settings()
    for messages in (CORPUS, CORPUS[:1], []):
        snapshot = copy.deepcopy(messages)
        first = inspect_request(cfg, messages, request_id="r1")
        assert messages == snapshot  # byte-identical: nothing was touched
        second = inspect_request(cfg, messages, request_id="r1")
        # deterministic content: same input, same report (timing differs)
        assert first.segments == second.segments
        assert first.content_types == second.content_types
        assert first.total_bytes == second.total_bytes
        assert first.over_budget is False


def test_classifier_is_pure_and_typed():
    assert classify_content("plain text").content_type == "natural_language"
    assert classify_content('{"a": 1}').content_type == "json"
    assert classify_content([{"type": "image_url"}]).content_type == "multimodal"
    assert classify_content(None).content_type == "unknown"


def test_tool_results_are_not_schemas():
    # review-r1 MED 6 on PR #284: tool output is payload, not a tool schema.
    result = classify_content([{"type": "tool_result", "content": "line of output"}])
    assert result.content_type == "natural_language"
    schema = classify_content([{"type": "tool", "name": "x"}])
    assert schema.content_type == "tool_schema"


def test_tool_result_unreadable_content_is_unknown():
    # review-r1 LOW on re-review: missing or non-string content is unknown.
    assert classify_content([{"type": "tool_result"}]).content_type == "unknown"
    assert classify_content([{"type": "tool_result", "content": 5}]).content_type == "unknown"
    nested = classify_content(
        [{"type": "tool_result", "content": [{"type": "text", "text": "hello"}]}]
    )
    assert nested.content_type == "natural_language"


def _generated_corpus(size: int) -> list[dict[str, Any]]:
    """A deterministic generated corpus for the no-mutation property test."""

    messages: list[dict[str, Any]] = []
    for index in range(size):
        kind = index % 5
        if kind == 0:
            messages.append({"role": "user", "content": f"msg {index}" * (index + 1)})
        elif kind == 1:
            messages.append({"role": "system", "content": f'{{"n": {index}}}'})
        elif kind == 2:
            messages.append(
                {"role": "user", "content": [{"type": "text", "text": f"t{index}"}]}
            )
        elif kind == 3:
            messages.append({"role": "assistant", "content": None})
        else:
            messages.append(
                {"role": "user", "content": [{"type": "tool_result", "content": f"o{index}"}]}
            )
    return messages


@pytest.mark.parametrize("size", [1, 2, 17, 200])
def test_observe_inspection_never_mutates_generated_corpora(size: int):
    # review-r1 LOW 9 on PR #284: a property test, not one fixed corpus.
    # Phase-67 carry-forward (orch-lead): the default 25 ms wall-clock
    # deadline is not the property under test here. Under a loaded suite
    # the 200-message corpus overran it, so the second inspection stopped
    # early and the determinism assertions failed 1/152 in a combined
    # targeted run (41/41 alone, 4587/18 in the full suite). The budget is
    # widened for this test only; the deadline itself stays covered by the
    # 1 ms tests below.
    cfg = settings(budgets={"max_inspection_ms": 60_000})
    messages = _generated_corpus(size)
    snapshot = copy.deepcopy(messages)
    report = inspect_request(cfg, messages, request_id=f"r{size}")
    assert messages == snapshot
    again = inspect_request(cfg, messages, request_id=f"r{size}")
    assert report.segments == again.segments
    assert report.content_types == again.content_types
    assert report.total_bytes == again.total_bytes
    assert len(report.segments) == size  # corpora stay fully covered
    assert report.truncated is False
    assert report.over_budget is False


def test_inspection_stops_early_at_the_time_budget():
    # review-r1 MED 7 on PR #284: the budget is checked during the scan.
    cfg = settings(budgets={"max_inspection_ms": 1})
    messages = _generated_corpus(20000)
    report = inspect_request(cfg, messages, request_id="big")
    assert report.truncated is True
    assert report.over_budget is True
    assert len(report.segments) < 20000


def test_single_huge_message_stops_at_the_budget():
    # review-r1 MED on re-review: the deadline is checked inside the
    # per-part classification loop, not only between messages.
    cfg = settings(budgets={"max_inspection_ms": 1})
    parts = [{"type": "text", "text": f"p{i}"} for i in range(30000)]
    report = inspect_request(cfg, [{"role": "user", "content": parts}], request_id="one")
    assert report.truncated is True
    assert report.over_budget is True


def test_size_pass_overrun_is_truncated_not_absorbed():
    # review-r1 MED7(a) on re-review 3: the deadline is checked AFTER the
    # size pass too; an overrun breaks out marked truncated and drops the
    # half-measured segment. Scripted clock: classification and the
    # pre-size check stay under the 25ms budget, the size pass crosses it.
    cfg = settings()
    scripted = iter([0.0, 0.010, 0.020, 0.030, 0.030, 0.030, 0.030])
    report = inspect_request(
        cfg,
        [{"role": "user", "content": "x" * 6_600_000}],
        request_id="size",
        _clock=lambda: next(scripted, 0.030),
    )
    assert report.truncated is True
    assert report.over_budget is True
    assert report.segments == ()  # the over-budget segment is dropped


def test_size_pass_never_reprs_arbitrary_objects():
    # review-r1 MED7 on re-review 3: the size pass is bounded — text is
    # measured in UTF-8 bytes, every non-text part is a fixed estimate.
    class Exploding:
        def __repr__(self):  # pragma: no cover — must never be called
            raise AssertionError("repr must not be called")

    cfg = settings()
    report = inspect_request(
        cfg, [{"role": "user", "content": [Exploding()]}], request_id="no-repr"
    )
    assert report.segments[0].size_bytes == 64  # NON_TEXT_PART_SIZE_BYTES


def test_text_parts_measure_real_bytes():
    # Phase-64 carry-forward (review-r1 LOW on PR #284): a dict text part
    # measures its actual UTF-8 bytes, not the fixed estimate.
    cfg = settings()
    report = inspect_request(
        cfg,
        [{"role": "user", "content": [{"type": "text", "text": "x" * 1000}]}],
        request_id="bytes",
    )
    assert report.segments[0].size_bytes == 1000


def test_nested_tool_result_blocks_respect_budget():
    # review-r1 MED on re-review 2: the nested block loop is checked too.
    cfg = settings(budgets={"max_inspection_ms": 1})
    blocks = [{"type": "text", "text": f"b{i}"} for i in range(40000)]
    report = inspect_request(
        cfg,
        [{"role": "user", "content": [{"type": "tool_result", "content": blocks}]}],
        request_id="nested",
    )
    assert report.truncated is True
    assert report.over_budget is True


def test_deeply_nested_tool_result_does_not_recurse():
    # review-r1 LOW on PR #285 re-review: the size pass walks nested
    # tool_result content iteratively; depth 1200 must not RecursionError.
    cfg = settings()
    part: dict[str, Any] = {"type": "text", "text": "leaf"}
    for _ in range(1200):
        part = {"type": "tool_result", "content": [part]}
    report = inspect_request(
        cfg, [{"role": "user", "content": [part]}], request_id="deep"
    )
    assert report.segments[0].size_bytes == 4
    assert report.total_bytes == 4

def test_semantic_default_does_not_mutate_caller_dict():
    # review-r1 LOW on re-review 2: the before-validator copies.
    raw: dict[str, Any] = {
        "enabled": True,
        "mode": "aggressive",
        "optimizers": {"semantic": {"enabled": True}},
    }
    ContextIntelligenceSettings.model_validate(raw)
    assert "loss_class" not in raw["optimizers"]["semantic"]


# --- endpoint ----------------------------------------------------------------


def _app(monkeypatch: pytest.MonkeyPatch, config: SabiRouteConfig):
    config = config.model_copy(
        update={
            "deferred_features": DeferredFeaturesSettings(scie=True),
            "context_intelligence": config.context_intelligence.model_copy(
                update={"enabled": True}
            ),
        }
    )
    state = build_gateway_state(
        config=config, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    return TestClient(create_app(state=state))


def test_policies_endpoint_requires_admin(monkeypatch):
    with _app(monkeypatch, make_config()) as client:
        assert client.get("/internal/context/policies").status_code == 401


def test_policies_endpoint_reports_enabled_context_when_mounted(monkeypatch):
    with _app(monkeypatch, make_config()) as client:
        body = client.get(
            "/internal/context/policies",
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        ).json()
    assert body["enabled"] is True
    assert body["mode"] == "observe"
    # review-r1 MED 4 on PR #284: the effective policy reports every block.
    assert "token_accounting" in body and "cache" in body
    assert body["token_accounting"]["fallback_estimator"] == "conservative"
    assert body["cache"]["allow_prefix_mutation"] is False


def test_policies_endpoint_reflects_configured_block(monkeypatch):
    config = make_config()
    enabled = ContextIntelligenceSettings.model_validate(
        {"enabled": True, "mode": "safe", "optimizers": {"json": {}}}
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state = build_gateway_state(
        config=config.model_copy(
            update={
                "context_intelligence": enabled,
                "deferred_features": DeferredFeaturesSettings(scie=True),
            }
        ),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    with TestClient(create_app(state=state)) as client:
        body = client.get(
            "/internal/context/policies",
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        ).json()
    assert body["enabled"] is True
    assert body["mode"] == "safe"
    entry = body["optimizers"]["json"]
    assert entry["enabled"] is True
    assert entry["loss_class"] == "lossless"
