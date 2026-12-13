"""PL-14 T2-04: dataset chronology gate.

Proof gate: "Chronological split rule is enforced if used" (PL-14 spec
PL14-T2-04). When a pack uses ``recorded_at`` at all, every scenario must
carry a valid timezone-aware timestamp and the timestamps must admit a
leakage-safe chronological split under the same overlap rule as
``intelligence.dataset.chronological_split`` -- per the dataset rule a cut
exists when ``latest_training <= earliest_evaluation``, so equal
timestamps across a boundary are admissible and only a pack with *no*
usable cut is refused. Packs with no timestamps skip the gate entirely:
no timeline is invented for them. Synthetic scenarios must leave
``recorded_at`` null (no invented timestamps).
"""

from __future__ import annotations

import pytest
from conftest import make_config

from sabiroute.benchmarks.routing_pack_integrity import (
    run_pack_checked,
    validate_pack_chronology,
    validate_pack_for_run,
)
from sabiroute.benchmarks.routing_packs import (
    CODE_CHRONOLOGY,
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


def _scenario(stamp: str | None, scenario_id: str = "replay-1") -> dict:
    scenario: dict = {
        "id": scenario_id,
        "source": "recorded",
        "expected_outcome": "route_unavailable",
        "provenance": "decision export 2026-12-01",
        "redaction": "prompt content stripped; ids only",
    }
    if stamp is not None:
        scenario["recorded_at"] = stamp
    return scenario


def _recorded_pack(stamps: list[str | None]):
    doc = {
        "schema_version": 1,
        "name": "recorded-pack",
        "version": "1.0.0",
        "source": "recorded",
        "baselines": {"deterministic-v1": PIN},
        "scenarios": [
            _scenario(stamp, f"replay-{index}") for index, stamp in enumerate(stamps)
        ],
    }
    doc["content_sha256"] = content_digest(load_pack_document(doc))
    return load_pack_document(doc)


def _pinned_doc(**overrides: object):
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
    doc.update(overrides)
    doc["content_sha256"] = content_digest(load_pack_document(doc))
    return doc


def test_no_timestamps_skips_gate() -> None:
    pack = _recorded_pack([None, None])
    validate_pack_chronology(pack)  # no raise: rule enforced only if used
    validate_pack_for_run(pack)


def test_distinct_timestamps_admitted() -> None:
    pack = _recorded_pack(["2026-12-01T09:00:00Z", "2026-12-02T09:00:00+00:00"])
    validate_pack_chronology(pack)


def test_equal_timestamps_admit_boundary_cut() -> None:
    # ``chronological_split`` accepts ``latest_training <=
    # earliest_evaluation``; equal stamps across the cut are leakage-safe
    # under that rule, so the gate must not refuse them.
    pack = _recorded_pack(["2026-12-01T09:00:00Z", "2026-12-01T09:00:00Z"])
    validate_pack_chronology(pack)


def test_single_timestamped_scenario_admitted() -> None:
    pack = _recorded_pack(["2026-12-01T09:00:00Z"])
    validate_pack_chronology(pack)


def test_partial_timeline_refused() -> None:
    pack = _recorded_pack(["2026-12-01T09:00:00Z", None])
    with pytest.raises(PackError) as exc:
        validate_pack_chronology(pack)
    assert exc.value.code == CODE_CHRONOLOGY


@pytest.mark.parametrize(
    "stamp",
    ["2026-12-01T09:00:00", "not-a-timestamp", "2026-13-01T09:00:00Z"],
)
def test_invalid_or_naive_timestamp_refused(stamp: str) -> None:
    pack = _recorded_pack([stamp, "2026-12-02T09:00:00Z"])
    with pytest.raises(PackError) as exc:
        validate_pack_chronology(pack)
    assert exc.value.code == CODE_CHRONOLOGY


def test_chronology_refusal_precedes_replay(registry) -> None:
    pack = _recorded_pack(["2026-12-01T09:00:00", None])
    with pytest.raises(PackError) as exc:
        run_pack_checked(
            pack,
            registry,
            baseline_policy_version="deterministic-v1",
            computed_baseline_sha256_hex=HEX,
        )
    assert exc.value.code == CODE_CHRONOLOGY


def test_synthetic_must_not_carry_recorded_at() -> None:
    doc = _pinned_doc()
    doc["scenarios"][0]["recorded_at"] = "2026-12-01T09:00:00Z"
    with pytest.raises(PackError):
        load_pack_document(doc)


def test_recorded_at_round_trips_and_is_pinned() -> None:
    pack = _recorded_pack(["2026-12-01T09:00:00Z"])
    assert pack.scenarios[0].recorded_at == "2026-12-01T09:00:00Z"
    other = _recorded_pack(["2026-12-02T09:00:00Z"])
    assert content_digest(pack) != content_digest(other)
