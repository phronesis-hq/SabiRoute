"""PL-14 closeout gap pin: recorded-shaped fixtures replay, not just validate.

Gap audit (feat/pl14-closeout): the committed pack is synthetic-only.
Recorded scenarios were contract/gate-tested (T0 load, T2-01 provenance,
T2-04 chronology) but no test ever replayed a recorded pack through the
T1 runner to a verdict, nor reported one through T3. This file pins that
end-to-end recorded path with synthetic-shaped content only -- invented
provenance text describing an export, never real prompt data.

Also pins T4-03 byte-identity: loading shipped route policies must leave
the benchmark report byte-identical (canonical JSON), not merely equal
as a dict.
"""

from __future__ import annotations

import pytest
from conftest import REPO_ROOT, make_config

from sabiroute.benchmarks.routing_pack_integrity import run_pack_checked
from sabiroute.benchmarks.routing_pack_report import render_json, run_and_report
from sabiroute.benchmarks.routing_packs import content_digest, load_pack_document
from sabiroute.providers.registry import registry_from_config
from sabiroute.routing.policies import PolicyRegistry

PIN = "sha256:" + "a" * 64
HEX = "a" * 64


@pytest.fixture
def registry():
    return registry_from_config(make_config())


def _recorded_pack():
    doc = {
        "schema_version": 1,
        "name": "recorded-pack",
        "version": "1.0.0",
        "source": "recorded",
        "baselines": {"deterministic-v1": PIN},
        "scenarios": [
            {
                "id": "replay-cooldown",
                "source": "recorded",
                "candidate_deployments": ["primary", "secondary"],
                "eligible_deployments": ["secondary"],
                "health": [
                    {"deployment": "primary", "healthy": False, "in_cooldown": True}
                ],
                "expected_outcome": "selected",
                "expected_deployment": "secondary",
                "provenance": "decision export 2026-12-01 (synthetic-shaped fixture)",
                "redaction": "prompt content stripped; ids only",
                "recorded_at": "2026-12-01T09:00:00Z",
            },
            {
                "id": "replay-denial",
                "source": "recorded",
                "required_capabilities": ["streaming"],
                "candidate_deployments": ["cloudy"],
                "eligible_deployments": [],
                "capability_expectations": {"streaming": "unknown"},
                "expected_outcome": "model_unavailable",
                "provenance": "decision export 2026-12-02 (synthetic-shaped fixture)",
                "redaction": "prompt content stripped; ids only",
                "recorded_at": "2026-12-02T09:00:00Z",
            },
        ],
    }
    doc["content_sha256"] = content_digest(load_pack_document(doc))
    return load_pack_document(doc)


def test_recorded_pack_replays_to_pass_verdict(registry) -> None:
    verdict = run_pack_checked(
        _recorded_pack(),
        registry,
        baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    assert verdict.passed
    scenarios = verdict.as_dict()["scenarios"]
    assert [s["scenario_id"] for s in scenarios] == [
        "replay-cooldown",
        "replay-denial",
    ]
    assert [s["status"] for s in scenarios] == ["pass", "pass"]


def test_recorded_pack_report_keeps_unknownness(registry) -> None:
    report, _, _ = run_and_report(
        _recorded_pack(),
        registry,
        baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    assert report["status"] == "pass"
    assert report["source"] == "recorded"
    by_id = {s["scenario_id"]: s for s in report["scenarios"]}
    assert by_id["replay-denial"]["capability_states"] == {"streaming": "unknown"}
    assert by_id["replay-cooldown"]["observed_deployment"] == "secondary"


def test_route_policy_load_leaves_report_byte_identical(registry) -> None:
    from sabiroute.config.loader import DEFAULT_CONFIG_PATH, load_config

    before, _, _ = run_and_report(
        _recorded_pack(),
        registry,
        baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    PolicyRegistry.from_directory(
        REPO_ROOT / "config" / "routes",
        registry_from_config(load_config(DEFAULT_CONFIG_PATH)),
    )
    after, _, _ = run_and_report(
        _recorded_pack(),
        registry,
        baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    assert render_json(after) == render_json(before)
