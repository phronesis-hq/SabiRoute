"""PL-14 T2-01: run-time provenance gate.

Proof gate: missing source metadata prevents run. Covers the bypass T0
load-time validation cannot see -- manifests constructed in code with
blank or credential-bearing provenance -- plus the happy paths (synthetic
pack admitted and run; clean recorded provenance admitted).
"""

from __future__ import annotations

import pytest
from conftest import make_config

from sabiroute.benchmarks.routing_pack_integrity import run_pack_checked, validate_pack_for_run
from sabiroute.benchmarks.routing_packs import (
    CODE_PROVENANCE,
    CODE_SECRET_SCAN,
    PackError,
    PackManifest,
    ScenarioFixture,
    content_digest,
    load_pack_document,
)
from sabiroute.providers.registry import registry_from_config

PIN = "sha256:" + "a" * 64
HEX = "a" * 64


@pytest.fixture
def registry():
    return registry_from_config(make_config())


def _synthetic() -> PackManifest:
    doc = {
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
    doc["content_sha256"] = content_digest(load_pack_document(doc))
    return load_pack_document(doc)


def _recorded(provenance: str | None, redaction: str | None) -> PackManifest:
    # Built via model_construct so the T2-01 gate -- not T0 construction
    # validation -- is what refuses these shapes. That is the point: an
    # in-code manifest can bypass document load, and the run must still
    # be refused on missing provenance metadata.
    scenario = ScenarioFixture.model_construct(
        id="replay-1",
        source="recorded",
        required_capabilities=(),
        candidate_deployments=(),
        eligible_deployments=(),
        capability_expectations={},
        health=(),
        attempted_deployments=(),
        expected_outcome="route_unavailable",
        expected_deployment=None,
        cost=None,
        provenance=provenance,
        redaction=redaction,
    )
    pack = PackManifest.model_construct(
        schema_version=1,
        name="recorded-pack",
        version="1.0.0",
        source="recorded",
        baselines={"deterministic-v1": PIN},
        content_sha256=None,
        scenarios=(scenario,),
    )
    object.__setattr__(pack, "content_sha256", content_digest(pack))
    return pack


def test_synthetic_pack_admitted_and_runs(registry) -> None:
    pack = _synthetic()
    validate_pack_for_run(pack)  # no raise
    verdict = run_pack_checked(
        pack, registry, baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    assert verdict.passed


def test_clean_recorded_provenance_admitted() -> None:
    validate_pack_for_run(
        _recorded("decision export 2026-12-01", "prompt content stripped; ids only")
    )


@pytest.mark.parametrize(
    "provenance,redaction",
    [
        (None, "stripped"),
        ("export 2026-12-01", None),
        ("   ", "stripped"),
        ("export 2026-12-01", "  "),
    ],
)
def test_missing_metadata_prevents_run(provenance, redaction) -> None:
    with pytest.raises(PackError) as exc:
        validate_pack_for_run(_recorded(provenance, redaction))
    assert exc.value.code == CODE_PROVENANCE


@pytest.mark.parametrize(
    "provenance,redaction",
    [
        ("exported with sk-liveabcdef123", "stripped"),
        ("decision export", "still had Bearer abcdefghij"),
        ("api_key=supersecret", "stripped"),
    ],
)
def test_sensitive_provenance_prevents_run(provenance, redaction) -> None:
    with pytest.raises(PackError) as exc:
        validate_pack_for_run(_recorded(provenance, redaction))
    # T2-02's whole-fixture scan runs first and is the more specific
    # refusal for credential-bearing text; the T2-01 provenance check
    # remains as backstop. Either stable code prevents the run.
    assert exc.value.code in (CODE_PROVENANCE, CODE_SECRET_SCAN)
    # Refusal must not echo the secret back.
    assert "sk-live" not in exc.value.message
    assert "supersecret" not in exc.value.message


def test_run_refused_before_replay(registry) -> None:
    pack = _recorded(None, None)
    with pytest.raises(PackError) as exc:
        run_pack_checked(
            pack, registry, baseline_policy_version="deterministic-v1",
            computed_baseline_sha256_hex=HEX,
        )
    assert exc.value.code == CODE_PROVENANCE


def test_tampered_baseline_still_refuses_after_gate(registry) -> None:
    with pytest.raises(PackError) as exc:
        run_pack_checked(
            _synthetic(), registry, baseline_policy_version="deterministic-v1",
            computed_baseline_sha256_hex="b" * 64,
        )
    assert exc.value.code == "baseline"
