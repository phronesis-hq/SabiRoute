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

from sabiroute.config.models import SabiRouteConfig
from sabiroute.context_intelligence.classifier import classify_content
from sabiroute.context_intelligence.config import ContextIntelligenceSettings
from sabiroute.context_intelligence.contracts import (
    FailurePolicy,
    LossClass,
    OptimizationContext,
    OptimizerDescriptor,
)
from sabiroute.context_intelligence.dispatcher import OptimizerRegistry
from sabiroute.context_intelligence.errors import InvalidPolicy, OptimizerUnavailable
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
    raw: dict[str, Any] = {"enabled": True, "mode": "balanced"}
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


def test_parse_converts_faults_to_invalid_policy():
    with pytest.raises(InvalidPolicy):
        ContextIntelligenceSettings.parse({"mode": "turbo"})
    assert ContextIntelligenceSettings.parse(None).enabled is False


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
        [descriptor("json", LossClass.LOSSLESS), descriptor("sem", LossClass.REVERSIBLE_LOSSY)],
    )
    assert decision.primary_lossy is None
    assert decision.lossless_stack == ()


def test_mode_safe_allows_only_lossless():
    decision = select(
        settings(mode="safe"),
        context(),
        [descriptor("sem", LossClass.REVERSIBLE_LOSSY)],
    )
    assert decision.primary_lossy is None


def test_mode_balanced_allows_reversible_but_not_irreversible():
    ok = select(
        settings(mode="balanced"), context(), [descriptor("sem", LossClass.REVERSIBLE_LOSSY)]
    )
    assert ok.primary_lossy is not None
    refused = select(
        settings(mode="balanced"), context(), [descriptor("sem", LossClass.IRREVERSIBLE_LOSSY)]
    )
    assert refused.primary_lossy is None


def test_most_restrictive_wins_when_tenant_conflicts():
    base = settings(mode="aggressive")
    assert effective_mode(base, TenantPolicy(mode="safe")) is not base.mode
    assert effective_mode(base, TenantPolicy(mode="aggressive")) == base.mode
    decision = select(
        base,
        context(),
        [descriptor("json", LossClass.LOSSLESS), descriptor("sem", LossClass.IRREVERSIBLE_LOSSY)],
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
        settings(),
        context(),
        [
            descriptor("a", LossClass.REVERSIBLE_LOSSY),
            descriptor("b", LossClass.REVERSIBLE_LOSSY),
        ],
    )
    assert decision.primary_lossy is not None
    assert decision.primary_lossy.name == "a"  # deterministic stable order


def test_lossless_stacks_only_when_non_conflicting():
    clean = select(
        settings(),
        context(),
        [descriptor("a", LossClass.LOSSLESS), descriptor("b", LossClass.LOSSLESS)],
    )
    assert [d.name for d in clean.lossless_stack] == ["a", "b"]
    conflicting = select(
        settings(),
        context(),
        [
            descriptor("a", LossClass.LOSSLESS, conflicts_with=frozenset({"b"})),
            descriptor("b", LossClass.LOSSLESS),
        ],
    )
    assert [d.name for d in conflicting.lossless_stack] == ["a"]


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


# --- endpoint ----------------------------------------------------------------


def _app(monkeypatch: pytest.MonkeyPatch, config: SabiRouteConfig):
    state = build_gateway_state(
        config=config, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    return TestClient(create_app(state=state))


def test_policies_endpoint_requires_admin(monkeypatch):
    with _app(monkeypatch, make_config()) as client:
        assert client.get("/internal/context/policies").status_code == 401


def test_policies_endpoint_reports_disabled_by_default(monkeypatch):
    with _app(monkeypatch, make_config()) as client:
        body = client.get(
            "/internal/context/policies",
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        ).json()
    assert body["enabled"] is False
    assert body["mode"] == "observe"


def test_policies_endpoint_reflects_configured_block(monkeypatch):
    config = make_config()
    enabled = ContextIntelligenceSettings.model_validate(
        {"enabled": True, "mode": "safe", "optimizers": {"json": {}}}
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state = build_gateway_state(
        config=config.model_copy(update={"context_intelligence": enabled}),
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
    assert body["optimizers"] == {"json": {"enabled": True, "loss_class": "lossless"}}
