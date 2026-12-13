"""PL-14 T3-01..03: reporting for routing benchmark packs.

Proof gates (spec section 7):
- T3-01 machine-readable result: JSON is stable across runs.
- T3-02 human route explanation: score and fallback reasons visible.
- T3-03 artifact naming and retention: runs are reproducibly named.

Reports render only what the T1 runner observed (router explanations
copied verbatim); nothing here routes, scores, or calls a provider.
"""

from __future__ import annotations

import json
import re

import pytest
from conftest import make_config

from sabiroute.benchmarks.routing_pack_report import (
    artifact_name,
    pack_report,
    render_json,
    render_text,
    run_and_report,
)
from sabiroute.benchmarks.routing_pack_runner import replay_one, run_pack
from sabiroute.benchmarks.routing_packs import (
    PackError,
    content_digest,
    load_pack_document,
)
from sabiroute.providers.registry import registry_from_config

PIN = "sha256:" + "a" * 64
HEX = "a" * 64


@pytest.fixture
def registry():
    return registry_from_config(make_config())


def _pack(scenarios: list[dict]):
    doc = {
        "schema_version": 1,
        "name": "routing-regression-v1",
        "version": "1.0.0",
        "source": "synthetic",
        "baselines": {"deterministic-v1": PIN},
        "scenarios": scenarios,
    }
    doc["content_sha256"] = content_digest(load_pack_document(doc))
    return load_pack_document(doc)


def _full_pack():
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
                "health": [
                    {"deployment": "primary", "healthy": False, "in_cooldown": True}
                ],
                "expected_outcome": "selected",
                "expected_deployment": "secondary",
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


def _report(registry):
    pack = _full_pack()
    verdict = run_pack(
        pack,
        registry,
        baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    observed = {fixture.id: replay_one(fixture, registry) for fixture in pack.scenarios}
    return pack, pack_report(pack, verdict, observed)


def _by_id(report: dict) -> dict:
    return {entry["scenario_id"]: entry for entry in report["scenarios"]}


# --- T3-01: stable machine-readable result ---------------------------------

def test_json_result_is_stable_across_runs(registry) -> None:
    _, first = _report(registry)
    _, second = _report(registry)
    assert render_json(first) == render_json(second)
    # Round-trips as JSON and is canonically ordered.
    assert json.loads(render_json(first)) == first
    assert render_json(first) == json.dumps(
        first, sort_keys=True, separators=(",", ":")
    )


def test_report_carries_pack_identity_and_summary(registry) -> None:
    pack, report = _report(registry)
    assert report["schema_version"] == 1
    assert report["pack"] == "routing-regression-v1"
    assert report["pack_version"] == "1.0.0"
    assert report["baseline_policy_version"] == "deterministic-v1"
    assert report["baseline_pin"] == PIN
    assert report["content_sha256"] == pack.content_sha256
    assert report["status"] == "pass"
    assert report["summary"] == {"total": 4, "passed": 4, "failed": 0}


def test_selected_scenario_explanation_is_captured(registry) -> None:
    _, report = _report(registry)
    entry = _by_id(report)["cooldown-skip"]
    assert entry["observed_outcome"] == "selected"
    assert entry["observed_deployment"] == "secondary"
    explanation = entry["explanation"]
    assert explanation["selected"] == "secondary"
    assert explanation["refusal"] is None
    assert explanation["selection_reason"]
    assert explanation["ranked_candidates"] == ["secondary"]
    assert "primary" in explanation["unhealthy_deployments"]
    assert _by_id(report)["capability-denial"]["capability_states"] == {
        "streaming": "unknown"
    }


def test_refused_scenario_explanation_names_reason(registry) -> None:
    _, report = _report(registry)
    denial = _by_id(report)["capability-denial"]["explanation"]
    assert denial["selected"] is None
    assert denial["refusal"] == "model_unavailable"
    assert "cloudy" in denial["capability_excluded_deployments"]
    exhausted = _by_id(report)["exhausted"]["explanation"]
    assert exhausted["refusal"] == "exhausted"
    assert exhausted["capability_eligible_deployments"] == ["primary"]


def test_run_and_report_matches_manual_report(registry) -> None:
    pack = _full_pack()
    report, text, name = run_and_report(
        pack,
        registry,
        baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    _, manual = _report(registry)
    assert report == manual
    assert json.loads(text) == report
    assert name == artifact_name(report)


def test_report_gate_refuses_before_replay(registry) -> None:
    pack = _full_pack()
    doc = pack.model_dump(mode="json")
    doc["scenarios"][0]["expected_outcome"] = "selected"
    doc["scenarios"][0]["expected_deployment"] = "cloudy"
    tampered = load_pack_document(doc)
    with pytest.raises(PackError):
        run_and_report(
            tampered,
            registry,
            baseline_policy_version="deterministic-v1",
            computed_baseline_sha256_hex=HEX,
        )


# --- T3-02: human route explanation ----------------------------------------

def test_text_shows_selection_fallback_and_scores(registry) -> None:
    _, report = _report(registry)
    text = render_text(report)
    assert "Status: pass (4/4 scenarios passed)" in text
    assert "selected: secondary" in text
    assert "selection:" in text
    assert "scoring fallback:" in text
    # Fallback sequence is visible: primary was attempted, secondary won.
    fallback = _by_id(report)["fallback-attempted"]["explanation"]
    assert fallback["ranked_candidates"] == ["secondary"]
    assert "primary" not in fallback["ranked_candidates"]
    assert "scenario" in text.lower()


def test_text_shows_refusals_and_exclusions(registry) -> None:
    _, report = _report(registry)
    text = render_text(report)
    assert "refused: model_unavailable" in text
    assert "refused: exhausted" in text
    assert "excluded cloudy:" in text
    assert "unhealthy/cooling: primary" in text


def test_text_labels_missing_explanation(registry) -> None:
    _, report = _report(registry)
    for entry in report["scenarios"]:
        entry["explanation"] = None
    assert "explanation unavailable" in render_text(report)


# --- T3-03: reproducible artifact naming ------------------------------------

def test_artifact_name_is_reproducible(registry) -> None:
    _, first = _report(registry)
    _, second = _report(registry)
    assert artifact_name(first) == artifact_name(second)
    assert re.fullmatch(
        r"routing-regression-v1-1\.0\.0--deterministic-v1--[0-9a-f]{12}\.json",
        artifact_name(first),
    )


def test_artifact_name_changes_with_content(registry) -> None:
    _, first = _report(registry)
    changed = json.loads(render_json(first))
    changed["scenarios"][0]["status"] = "fail"
    assert artifact_name(changed) != artifact_name(first)
    repinned = json.loads(render_json(first))
    repinned["baseline_pin"] = "sha256:" + "b" * 64
    assert artifact_name(repinned) != artifact_name(first)
