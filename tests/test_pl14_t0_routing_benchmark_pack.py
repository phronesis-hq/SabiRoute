"""PL-14 T0-01..03: pack manifest, scenario fixtures, baseline/verdict rules.

Contract only. Nothing here runs a scenario (that is PL14-T1), calls a
provider, or trains anything; these tests pin the shapes and the
deterministic verdict rules a future runner must obey.
"""

from __future__ import annotations

import inspect
from decimal import Decimal

import pytest

from sabiroute.benchmarks import routing_packs
from sabiroute.benchmarks.routing_packs import (
    CODE_BASELINE,
    CODE_CAPABILITY,
    CODE_COST,
    CODE_DUPLICATE_SCENARIO,
    CODE_PROVENANCE,
    CODE_SCHEMA,
    CODE_SCHEMA_VERSION,
    ObservedOutcome,
    PackError,
    evaluate_scenario,
    load_pack_document,
    pack_digest,
    verdict_for_pack,
    verify_baseline_pin,
)
from sabiroute.cost import CostProvenance

PIN = "sha256:" + "a" * 64
HEX = "a" * 64


def _doc(**overrides: object) -> dict:
    doc: dict = {
        "schema_version": 1,
        "name": "routing-regression-v1",
        "version": "1.0.0",
        "source": "synthetic",
        "baselines": {"deterministic-v1": PIN},
        "scenarios": [
            {
                "id": "capability-denial",
                "source": "synthetic",
                "required_capabilities": ["streaming"],
                "candidate_deployments": ["d1"],
                "eligible_deployments": [],
                "capability_expectations": {"streaming": "unknown"},
                "expected_outcome": "model_unavailable",
            },
            {
                "id": "healthy-cooldown-excluded",
                "source": "synthetic",
                "candidate_deployments": ["d1", "d2"],
                "eligible_deployments": ["d2"],
                "health": [
                    {"deployment": "d1", "healthy": False, "in_cooldown": True},
                    {"deployment": "d2", "healthy": True},
                ],
                "expected_outcome": "selected",
                "expected_deployment": "d2",
            },
        ],
    }
    doc.update(overrides)
    return doc


def _pack(**overrides: object):
    return load_pack_document(_doc(**overrides))


# --- T0-01: pack manifest -------------------------------------------------

def test_manifest_validates_and_pins_baseline() -> None:
    pack = _pack()
    assert pack.name == "routing-regression-v1"
    assert pack.baseline_pin("deterministic-v1") == PIN
    assert pack.baseline_pin("other") is None


@pytest.mark.parametrize(
    "mutate,code",
    [
        (lambda d: d.update(bogus=1), CODE_SCHEMA),
        (lambda d: d.update(schema_version=99), CODE_SCHEMA_VERSION),
        (lambda d: d.update(version="1.0"), CODE_SCHEMA),
        (lambda d: d.update(baselines={"deterministic-v1": "deadbeef"}), CODE_BASELINE),
        (lambda d: d.update(baselines={"deterministic-v1": "sha256:" + "A" * 64}), CODE_BASELINE),
        (lambda d: d["scenarios"].append(dict(d["scenarios"][0])), CODE_DUPLICATE_SCENARIO),
        (lambda d: d.update(scenarios=[]), CODE_SCHEMA),
    ],
)
def test_manifest_rejects_invalid_documents(mutate, code: str) -> None:
    doc = _doc()
    mutate(doc)
    with pytest.raises(PackError) as exc:
        load_pack_document(doc)
    assert exc.value.code == code


def test_manifest_digest_is_stable() -> None:
    assert pack_digest(_pack()) == pack_digest(_pack())


# --- T0-02: scenario fixtures ---------------------------------------------

def test_unknown_capability_expectation_is_preserved() -> None:
    pack = _pack()
    scenario = pack.scenarios[0]
    assert scenario.capability_expectations == {"streaming": "unknown"}


@pytest.mark.parametrize(
    "mutate,code",
    [
        (lambda s: s.update(required_capabilities=["teleport"]), CODE_CAPABILITY),
        (lambda s: s.update(capability_expectations={"streaming": "probably"}), CODE_CAPABILITY),
        (lambda s: s.update(capability_expectations={"nope": "verified"}), CODE_CAPABILITY),
        (lambda s: s.pop("source"), CODE_SCHEMA),
        (lambda s: s.update(source="live"), CODE_SCHEMA),
    ],
)
def test_scenario_rejects_unknown_or_unstated_source(mutate, code: str) -> None:
    doc = _doc()
    mutate(doc["scenarios"][0])
    with pytest.raises(PackError) as exc:
        load_pack_document(doc)
    assert exc.value.code == code


def test_recorded_requires_provenance_and_redaction() -> None:
    doc = _doc(
        source="recorded",
        scenarios=[
            {
                "id": "replay-1",
                "source": "recorded",
                "expected_outcome": "route_unavailable",
            }
        ],
    )
    with pytest.raises(PackError) as exc:
        load_pack_document(doc)
    assert exc.value.code == CODE_PROVENANCE

    doc["scenarios"][0].update(
        provenance="decision export 2026-12-01 (redacted)",
        redaction="prompt/user content stripped; deployment ids only",
    )
    assert load_pack_document(doc).scenarios[0].source == "recorded"


def test_synthetic_must_not_claim_recorded_provenance() -> None:
    doc = _doc()
    doc["scenarios"][0]["provenance"] = "captured traffic"
    with pytest.raises(PackError) as exc:
        load_pack_document(doc)
    assert exc.value.code == CODE_PROVENANCE


def test_pack_and_scenario_source_must_agree() -> None:
    doc = _doc()
    doc["scenarios"][0]["source"] = "recorded"
    doc["scenarios"][0].update(provenance="p", redaction="r")
    with pytest.raises(PackError):
        load_pack_document(doc)


def test_selected_requires_deployment_and_unknown_cost_expectation_refused() -> None:
    doc = _doc()
    doc["scenarios"][1].pop("expected_deployment")
    with pytest.raises(PackError):
        load_pack_document(doc)

    doc = _doc()
    doc["scenarios"][0]["cost"] = {"cost_usd": 0.0, "cost_source": "unknown"}
    with pytest.raises(PackError) as exc:
        load_pack_document(doc)
    assert exc.value.code == CODE_COST


# --- T0-03: baseline and verdict rules ------------------------------------

def test_verdict_pass_is_deterministic() -> None:
    pack = _pack()
    observed = {
        "capability-denial": ObservedOutcome(
            "model_unavailable", capability_states=(("streaming", "unknown"),)
        ),
        "healthy-cooldown-excluded": ObservedOutcome("selected", deployment="d2"),
    }
    first = verdict_for_pack(
        pack,
        baseline_policy_version="deterministic-v1",
        observed=observed,
        computed_baseline_sha256_hex=HEX,
    )
    second = verdict_for_pack(
        pack,
        baseline_policy_version="deterministic-v1",
        observed=observed,
        computed_baseline_sha256_hex=HEX,
    )
    assert first.passed and first.as_dict() == second.as_dict()
    assert first.as_dict()["status"] == "pass"


def test_verdict_fails_on_outcome_capability_and_deployment_mismatch() -> None:
    pack = _pack()
    verdict = evaluate_scenario(
        pack.scenarios[0],
        ObservedOutcome(
            "selected", deployment="d1", capability_states=(("streaming", "verified"),)
        ),
    )
    assert not verdict.passed
    assert any("expected 'unknown'" in r for r in verdict.reasons)


def test_missing_and_absent_capability_states_stay_unknown_not_verified() -> None:
    pack = _pack()
    verdict = evaluate_scenario(pack.scenarios[0], ObservedOutcome("model_unavailable"))
    # No observed state defaults to unknown, which is exactly the expectation.
    assert verdict.passed
    expecting_verified = evaluate_scenario(
        pack.scenarios[1], ObservedOutcome("selected", deployment="d2")
    )
    assert expecting_verified.passed  # fixture 2 declares no capability expectation


def test_calculable_cost_only_and_unknown_observed_cost_fails() -> None:
    doc = _doc()
    doc["scenarios"][1]["cost"] = {
        "cost_usd": 0.01,
        "cost_source": "actual_config_price",
        "currency": "USD",
    }
    pack = load_pack_document(doc)
    good = CostProvenance(Decimal("0.01"), "actual_config_price", currency="USD")
    assert evaluate_scenario(
        pack.scenarios[1], ObservedOutcome("selected", "d2", cost=good)
    ).passed
    unknown = CostProvenance(None, "unknown")
    verdict = evaluate_scenario(
        pack.scenarios[1], ObservedOutcome("selected", "d2", cost=unknown)
    )
    assert not verdict.passed
    assert any("unknown" in r for r in verdict.reasons)


def test_unpinned_or_tampered_baseline_refuses_verdict() -> None:
    pack = _pack()
    with pytest.raises(PackError) as exc:
        verdict_for_pack(pack, baseline_policy_version="nope", observed={})
    assert exc.value.code == CODE_BASELINE
    with pytest.raises(PackError) as exc:
        verify_baseline_pin(pack, "deterministic-v1", "b" * 64)
    assert exc.value.code == CODE_BASELINE
    verify_baseline_pin(pack, "deterministic-v1", HEX)  # exact pin passes


def test_module_has_no_runner_provider_or_training_surface() -> None:
    source = inspect.getsource(routing_packs)
    for forbidden in ("litellm", "complete(", "chat.completions", "httpx", "requests."):
        assert forbidden not in source, forbidden
    assert "train" not in source.lower().replace("training", "").replace("trains", "")
