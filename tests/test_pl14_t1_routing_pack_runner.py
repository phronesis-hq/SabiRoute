"""PL-14 T1-01..04: in-process scenario runner over the real Router.

Proof gates (spec section 5):
- T1-01 deterministic result reproduced (same pack + registry => same verdict)
- T1-02 unknown capability is not confirmed support
- T1-03 unhealthy/cooling route is excluded
- T1-04 fallback-attempted and exhausted outcomes differ from a clean select

The runner performs no provider execution; these tests use the in-memory
``make_config`` registry (real ``ProviderRegistry``/``Router`` code paths,
no network, no credentials).
"""

from __future__ import annotations

import inspect

import pytest
from conftest import make_config

from sabiroute.benchmarks import routing_pack_runner
from sabiroute.benchmarks.routing_pack_runner import replay_one, run_pack
from sabiroute.benchmarks.routing_packs import (
    CODE_BASELINE,
    PackError,
    PackManifest,
    load_pack_document,
)
from sabiroute.providers.registry import registry_from_config

PIN = "sha256:" + "a" * 64
HEX = "a" * 64


@pytest.fixture
def registry():
    return registry_from_config(make_config())


def _pack(scenarios: list[dict]) -> PackManifest:
    return load_pack_document(
        {
            "schema_version": 1,
            "name": "routing-regression-v1",
            "version": "1.0.0",
            "source": "synthetic",
            "baselines": {"deterministic-v1": PIN},
            "scenarios": scenarios,
        }
    )


def _full_pack() -> PackManifest:
    return _pack(
        [
            {
                "id": "capability-denial",
                "source": "synthetic",
                "required_capabilities": ["streaming"],
                "candidate_deployments": ["cloudy"],
                "eligible_deployments": [],
                "capability_expectations": {"streaming": "unknown"},
                "expected_outcome": "model_unavailable",
            },
            {
                "id": "cooldown-skip",
                "source": "synthetic",
                "candidate_deployments": ["primary", "secondary"],
                "eligible_deployments": ["secondary"],
                "health": [{"deployment": "primary", "healthy": False, "in_cooldown": True}],
                "expected_outcome": "selected",
                "expected_deployment": "secondary",
            },
            {
                "id": "all-cooling",
                "source": "synthetic",
                "candidate_deployments": ["primary"],
                "health": [{"deployment": "primary", "healthy": False, "in_cooldown": True}],
                "expected_outcome": "route_unavailable",
            },
            {
                "id": "fallback-attempted",
                "source": "synthetic",
                "candidate_deployments": ["primary", "secondary"],
                "attempted_deployments": ["primary"],
                "expected_outcome": "selected",
                "expected_deployment": "secondary",
            },
            {
                "id": "exhausted",
                "source": "synthetic",
                "candidate_deployments": ["primary"],
                "attempted_deployments": ["primary"],
                "expected_outcome": "exhausted",
            },
        ]
    )


# --- T1-01: deterministic replay -------------------------------------------

def test_run_pack_passes_and_is_deterministic(registry) -> None:
    pack = _full_pack()
    first = run_pack(
        pack, registry, baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    second = run_pack(
        pack, registry, baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    assert first.passed
    assert first.as_dict() == second.as_dict()
    assert [s["scenario_id"] for s in first.as_dict()["scenarios"]] == [
        "capability-denial", "cooldown-skip", "all-cooling",
        "fallback-attempted", "exhausted",
    ]


def test_scenarios_are_isolated(registry) -> None:
    # Replaying the cooldown scenario first must not leak health state into
    # the next scenario: primary is selectable again.
    cooldown = _full_pack().scenarios[1]
    assert replay_one(cooldown, registry).deployment == "secondary"
    clean = _pack(
        [
            {
                "id": "clean",
                "source": "synthetic",
                "candidate_deployments": ["primary", "secondary"],
                "expected_outcome": "selected",
                "expected_deployment": "primary",
            }
        ]
    ).scenarios[0]
    assert replay_one(clean, registry).deployment == "primary"


# --- T1-02: capability filtering; unknown is not support --------------------

def test_unknown_capability_never_selects(registry) -> None:
    pack = _full_pack()
    outcome = replay_one(pack.scenarios[0], registry)
    assert outcome.outcome == "model_unavailable"
    assert outcome.deployment is None
    assert outcome.capability_states == (("streaming", "unknown"),)


def test_verified_capability_selects_declared_deployment(registry) -> None:
    pack = _pack(
        [
            {
                "id": "streaming-ok",
                "source": "synthetic",
                "required_capabilities": ["streaming"],
                "candidate_deployments": ["cloudy", "primary"],
                "eligible_deployments": ["primary"],
                "capability_expectations": {"streaming": "unknown"},
                "expected_outcome": "selected",
                "expected_deployment": "primary",
            }
        ]
    )
    outcome = replay_one(pack.scenarios[0], registry)
    assert outcome.deployment == "primary"


# --- T1-03: health/cooldown filtering ---------------------------------------

def test_cooling_deployment_excluded_and_all_cooling_is_route_unavailable(registry) -> None:
    pack = _full_pack()
    skip = replay_one(pack.scenarios[1], registry)
    assert (skip.outcome, skip.deployment) == ("selected", "secondary")
    none_left = replay_one(pack.scenarios[2], registry)
    assert none_left.outcome == "route_unavailable"


def test_unreachable_health_state_refused(registry) -> None:
    pack = _pack(
        [
            {
                "id": "bad-health",
                "source": "synthetic",
                "candidate_deployments": ["primary"],
                "health": [{"deployment": "primary", "healthy": False}],
                "expected_outcome": "selected",
                "expected_deployment": "primary",
            }
        ]
    )
    with pytest.raises(PackError) as exc:
        replay_one(pack.scenarios[0], registry)
    assert exc.value.code == "schema" 


# --- T1-04: fallback sequence (attempted exclusion vs exhaustion) ----------

def test_attempted_excluded_then_exhausted(registry) -> None:
    pack = _full_pack()
    fallback = replay_one(pack.scenarios[3], registry)
    assert (fallback.outcome, fallback.deployment) == ("selected", "secondary")
    exhausted = replay_one(pack.scenarios[4], registry)
    assert exhausted.outcome == "exhausted"
    assert exhausted.deployment is None


def test_tampered_baseline_refuses_run(registry) -> None:
    with pytest.raises(PackError) as exc:
        run_pack(
            _full_pack(), registry, baseline_policy_version="deterministic-v1",
            computed_baseline_sha256_hex="b" * 64,
        )
    assert exc.value.code == CODE_BASELINE


def test_runner_has_no_provider_execution_surface() -> None:
    source = inspect.getsource(routing_pack_runner)
    for forbidden in ("LiteLLMClient", "chat_completion", "httpx", "requests."):
        assert forbidden not in source, forbidden
