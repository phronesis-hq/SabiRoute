"""PL-14 T2-03: baseline checksum validation.

Proof gate: tampered baseline is rejected. The content digest covers
identity + scenarios with pins excluded, so (a) editing any scenario
without repinning refuses the run, and (b) repinning *baselines* does
not by itself break the content pin. Missing pin refuses the run.
"""

from __future__ import annotations

import copy

import pytest
from conftest import make_config

from sabiroute.benchmarks.routing_pack_integrity import run_pack_checked, validate_pack_for_run
from sabiroute.benchmarks.routing_packs import (
    CODE_BASELINE,
    PackError,
    content_digest,
    load_pack_document,
    verify_content_digest,
)
from sabiroute.providers.registry import registry_from_config

PIN = "sha256:" + "a" * 64
HEX = "a" * 64


@pytest.fixture
def registry():
    return registry_from_config(make_config())


def _doc() -> dict:
    return {
        "schema_version": 1,
        "name": "routing-regression-v1",
        "version": "1.0.0",
        "source": "synthetic",
        "baselines": {"deterministic-v1": PIN},
        "scenarios": [
            {
                "id": "clean",
                "source": "synthetic",
                "candidate_deployments": ["primary"],
                "expected_outcome": "selected",
                "expected_deployment": "primary",
            }
        ],
    }


def _pinned(**overrides: object):
    doc = _doc()
    doc.update(overrides)
    digest = content_digest(load_pack_document(doc))
    doc["content_sha256"] = digest
    return load_pack_document(doc)


def test_correct_pin_verifies_and_runs(registry) -> None:
    pack = _pinned()
    verify_content_digest(pack)
    verdict = run_pack_checked(
        pack, registry, baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    assert verdict.passed


def test_missing_pin_refuses_run() -> None:
    pack = load_pack_document(_doc())
    with pytest.raises(PackError) as exc:
        verify_content_digest(pack)
    assert exc.value.code == CODE_BASELINE
    with pytest.raises(PackError) as exc:
        validate_pack_for_run(pack)
    assert exc.value.code == CODE_BASELINE


def test_tampered_scenario_refused() -> None:
    pack = _pinned()
    doc = pack.model_dump(mode="json")
    doc["scenarios"][0]["expected_deployment"] = "secondary"
    tampered = load_pack_document(doc)
    with pytest.raises(PackError) as exc:
        verify_content_digest(tampered)
    assert exc.value.code == CODE_BASELINE


def test_tampered_identity_refused() -> None:
    pack = _pinned()
    doc = pack.model_dump(mode="json")
    doc["version"] = "1.0.1"
    with pytest.raises(PackError):
        verify_content_digest(load_pack_document(doc))


def test_baseline_repin_does_not_break_content_pin() -> None:
    pack = _pinned()
    doc = pack.model_dump(mode="json")
    doc["baselines"] = {"deterministic-v1": "sha256:" + "b" * 64}
    repinned = load_pack_document(doc)
    verify_content_digest(repinned)  # no raise: baselines are pins, not content
    assert content_digest(repinned) == content_digest(pack)


def test_malformed_pin_refused_at_load() -> None:
    doc = _doc()
    doc["content_sha256"] = "not-hex"
    with pytest.raises(PackError) as exc:
        load_pack_document(doc)
    assert exc.value.code == "schema"


def test_digest_is_stable_and_scenario_sensitive() -> None:
    pack = _pinned()
    assert content_digest(pack) == content_digest(_pinned())
    doc = copy.deepcopy(_doc())
    doc["scenarios"][0]["candidate_deployments"] = ["secondary"]
    assert content_digest(load_pack_document(doc)) != content_digest(pack)
