"""PL-14 T2-02: secret/redaction scan of all fixture fields.

Proof gate: fixtures contain no credentials or prompt data. The scan reuses
the dataset sensitive-value patterns (no new pattern set) and refuses with
``CODE_SECRET_SCAN`` without ever echoing the matched value.
"""

from __future__ import annotations

import pytest
from conftest import make_config

from sabiroute.benchmarks.routing_pack_integrity import (
    run_pack_checked,
    scan_pack_fixtures,
    validate_pack_for_run,
)
from sabiroute.benchmarks.routing_packs import (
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


def _pack_with(**scenario_overrides: object) -> PackManifest:
    scenario: dict = {
        "id": "clean",
        "source": "synthetic",
        "candidate_deployments": ["primary"],
        "expected_outcome": "selected",
        "expected_deployment": "primary",
    }
    scenario.update(scenario_overrides)
    doc = {
        "schema_version": 1,
        "name": "routing-regression-v1",
        "version": "1.0.0",
        "source": "synthetic",
        "baselines": {"deterministic-v1": PIN},
        "scenarios": [scenario],
    }
    doc["content_sha256"] = content_digest(load_pack_document(doc))
    return load_pack_document(doc)


def _construct(scenario: ScenarioFixture) -> PackManifest:
    """In-code manifest (bypasses document load) for scan-only shapes."""
    pack = PackManifest.model_construct(
        schema_version=1,
        name="routing-regression-v1",
        version="1.0.0",
        source="synthetic",
        baselines={"deterministic-v1": PIN},
        content_sha256=None,
        scenarios=(scenario,),
    )
    object.__setattr__(pack, "content_sha256", content_digest(pack))
    return pack


def _scenario(**overrides: object) -> ScenarioFixture:
    base: dict = {
        "id": "clean",
        "source": "synthetic",
        "required_capabilities": (),
        "candidate_deployments": ("primary",),
        "eligible_deployments": (),
        "capability_expectations": {},
        "health": (),
        "attempted_deployments": (),
        "expected_outcome": "selected",
        "expected_deployment": "primary",
        "cost": None,
        "provenance": None,
        "redaction": None,
    }
    base.update(overrides)
    return ScenarioFixture.model_construct(**base)


def test_clean_pack_admitted_and_runs(registry) -> None:
    pack = _pack_with()
    scan_pack_fixtures(pack)
    verdict = run_pack_checked(
        pack, registry, baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    assert verdict.passed


@pytest.mark.parametrize(
    "overrides",
    [
        {"candidate_deployments": ("sk-liveabcdef123",)},
        {"expected_deployment": "Bearer abcdefghij"},
        {"id": "api_key=supersecret"},
    ],
)
def test_credential_in_any_field_refused(overrides: dict) -> None:
    pack = _pack_with(**overrides) if "id" not in overrides else _construct(
        _scenario(**overrides)
    )
    # id with '=' fails load slug validation, hence the construct path;
    # deployment-carried credentials load fine and must still be refused.
    with pytest.raises(PackError) as exc:
        scan_pack_fixtures(pack)
    assert exc.value.code == CODE_SECRET_SCAN
    assert "sk-live" not in exc.value.message
    assert "supersecret" not in exc.value.message


def test_prompt_bearing_field_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    pack = _pack_with()
    original = PackManifest.model_dump

    def with_prompt(self, **kwargs: object) -> dict:
        doc = original(self, **kwargs)  # type: ignore[arg-type]
        doc["scenarios"][0]["prompt"] = "user said hello"
        return doc

    monkeypatch.setattr(PackManifest, "model_dump", with_prompt)
    with pytest.raises(PackError) as exc:
        scan_pack_fixtures(pack)
    assert exc.value.code == CODE_SECRET_SCAN
    assert "prompt" in exc.value.message
    assert "user said hello" not in exc.value.message


def test_gate_refuses_before_replay(registry) -> None:
    pack = _construct(_scenario(candidate_deployments=("sk-liveabcdef123",)))
    with pytest.raises(PackError) as exc:
        run_pack_checked(
            pack, registry, baseline_policy_version="deterministic-v1",
            computed_baseline_sha256_hex=HEX,
        )
    assert exc.value.code == CODE_SECRET_SCAN


def test_validate_pack_for_run_includes_scan() -> None:
    pack = _construct(_scenario(expected_deployment="postgres://u:pw@h/db"))
    with pytest.raises(PackError) as exc:
        validate_pack_for_run(pack)
    assert exc.value.code == CODE_SECRET_SCAN
