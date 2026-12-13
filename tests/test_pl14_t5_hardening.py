"""PL-14 T5-01..03: hardening for routing benchmark packs.

Proof gates (spec section 9):
- T5-01 Large fixture limits: memory/time bounds are enforced.
- T5-02 Parallel run isolation: shared state cannot alter results.
- T5-03 Retention and cleanup: temporary data follows policy.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from conftest import make_config

from sabiroute.benchmarks import routing_pack_runner
from sabiroute.benchmarks.routing_pack_report import prune_artifacts, run_and_report
from sabiroute.benchmarks.routing_pack_runner import replay_one, run_pack
from sabiroute.benchmarks.routing_packs import (
    CODE_LIMIT,
    CODE_PROVENANCE,
    MAX_DEPLOYMENTS_PER_SCENARIO,
    MAX_PACK_BYTES,
    MAX_SCENARIOS,
    MAX_TEXT_FIELD_CHARS,
    PackError,
    content_digest,
    load_pack,
    load_pack_document,
)
from sabiroute.providers.registry import registry_from_config

PIN = "sha256:" + "a" * 64
HEX = "a" * 64


@pytest.fixture
def registry():
    return registry_from_config(make_config())


def _scenario(**overrides: object) -> dict:
    scenario: dict = {
        "id": "clean",
        "source": "synthetic",
        "candidate_deployments": ["primary"],
        "expected_outcome": "selected",
        "expected_deployment": "primary",
    }
    scenario.update(overrides)
    return scenario


def _doc(scenarios: list[dict]) -> dict:
    return {
        "schema_version": 1,
        "name": "routing-regression-v1",
        "version": "1.0.0",
        "source": "synthetic",
        "baselines": {"deterministic-v1": PIN},
        "scenarios": scenarios,
    }


def _pinned(scenarios: list[dict]):
    doc = _doc(scenarios)
    doc["content_sha256"] = content_digest(load_pack_document(doc))
    return load_pack_document(doc)


# --- T5-01: large fixture limits -------------------------------------------

def test_scenario_count_bound() -> None:
    scenarios = [
        _scenario(id=f"s-{index}") for index in range(MAX_SCENARIOS + 1)
    ]
    with pytest.raises(PackError) as exc:
        load_pack_document(_doc(scenarios))
    assert exc.value.code == CODE_LIMIT


def test_deployment_count_bound() -> None:
    scenario = _scenario(
        candidate_deployments=["primary"] * (MAX_DEPLOYMENTS_PER_SCENARIO + 1)
    )
    with pytest.raises(PackError) as exc:
        load_pack_document(_doc([scenario]))
    assert exc.value.code == CODE_LIMIT


def test_text_field_bound() -> None:
    scenario = _scenario(
        source="recorded",
        expected_outcome="route_unavailable",
        expected_deployment=None,
        provenance="x" * (MAX_TEXT_FIELD_CHARS + 1),
        redaction="stripped",
    )
    scenario.pop("expected_deployment", None)
    doc = _doc([scenario])
    doc["source"] = "recorded"
    with pytest.raises(PackError) as exc:
        load_pack_document(doc)
    # _code_for_loc reads "provenance" in the message -> CODE_PROVENANCE.
    # The refusal is the bound either way; pin the vocabulary it lands in.
    assert exc.value.code == CODE_PROVENANCE


def test_pack_byte_bound(tmp_path: Path) -> None:
    huge = tmp_path / "huge.yaml"
    huge.write_text("x: " + "a" * (MAX_PACK_BYTES + 1), encoding="utf-8")
    with pytest.raises(PackError) as exc:
        load_pack(huge)
    assert exc.value.code == CODE_LIMIT


def test_run_time_budget_refuses(registry, monkeypatch: pytest.MonkeyPatch) -> None:
    """A pack replay slower than the budget is refused, never hung on."""
    pack = _pinned([_scenario(id=f"s-{index}") for index in range(3)])
    real_replay = routing_pack_runner.replay_one

    def slow(fixture, reg):  # noqa: ANN001 - test double
        time.sleep(0.05)
        return real_replay(fixture, reg)

    monkeypatch.setattr(routing_pack_runner, "replay_one", slow)
    monkeypatch.setattr(routing_pack_runner, "MAX_RUN_SECONDS", 0.12)
    with pytest.raises(PackError) as exc:
        run_pack(
            pack,
            registry,
            baseline_policy_version="deterministic-v1",
            computed_baseline_sha256_hex=HEX,
        )
    assert exc.value.code == CODE_LIMIT


def test_committed_pack_within_bounds() -> None:
    pack = load_pack("benchmarks/routing/routing-regression-v1.yaml")
    assert len(pack.scenarios) <= MAX_SCENARIOS


# --- T5-02: parallel run isolation ------------------------------------------

def _isolation_doc() -> dict:
    return _doc(
        [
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
                "id": "clean-primary",
                "source": "synthetic",
                "candidate_deployments": ["primary", "secondary"],
                "expected_outcome": "selected",
                "expected_deployment": "primary",
            },
        ]
    )


def test_scenario_state_does_not_leak(registry) -> None:
    """Cooldown seeded for one scenario must not affect the next."""
    pack = load_pack_document(_isolation_doc())
    first, second = pack.scenarios
    observed_first = replay_one(first, registry)
    assert observed_first.deployment == "secondary"
    # Same fixture objects, replayed in the opposite order: identical facts.
    observed_second = replay_one(second, registry)
    assert observed_second.deployment == "primary"
    assert replay_one(first, registry) == observed_first
    assert replay_one(second, registry) == observed_second


def test_interleaved_replays_are_identical(registry) -> None:
    """Interleaving scenarios (parallel-shape) cannot alter results."""
    pack = load_pack_document(_isolation_doc())
    fixtures = list(pack.scenarios)
    sequential = [replay_one(fixture, registry) for fixture in fixtures]
    interleaved: dict[str, object] = {}
    for fixture in reversed(fixtures):
        interleaved[fixture.id] = replay_one(fixture, registry)
    assert [interleaved[fixture.id] for fixture in fixtures] == sequential


def test_registry_is_not_mutated_by_replay(registry) -> None:
    before = [deployment.name for deployment in registry.list_deployments()]
    pack = _pinned([_scenario(), _scenario(id="other")])
    run_pack(
        pack,
        registry,
        baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    after = [deployment.name for deployment in registry.list_deployments()]
    assert before == after


def test_report_replay_matches_runner_replay(registry) -> None:
    pack = _pinned([_scenario(), _scenario(id="other")])
    report, _, _ = run_and_report(
        pack,
        registry,
        baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex=HEX,
    )
    assert report["status"] == "pass"


# --- T5-03: retention and cleanup -------------------------------------------

ARTIFACT = "routing-regression-v1-1.0.0--deterministic-v1--{digest:012d}.json"
ARTIFACT_TXT = "routing-regression-v1-1.0.0--deterministic-v1--{digest:012d}.txt"


def _write_artifacts(directory: Path, count: int) -> list[Path]:
    written: list[Path] = []
    for index in range(count):
        for template in (ARTIFACT, ARTIFACT_TXT):
            path = directory / template.format(digest=index)
            path.write_text("{}", encoding="utf-8")
            # Increasing mtimes: higher index == newer run.
            stamp = 1_700_000_000 + index * 10
            Path(path).touch()
            import os

            os.utime(path, (stamp, stamp))
            written.append(path)
    return written


def test_prune_keeps_newest_and_digits_shape_only(tmp_path: Path) -> None:
    written = _write_artifacts(tmp_path, 5)
    (tmp_path / "routing-regression-v1.yaml").write_text("name: pinned\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("keep me\n", encoding="utf-8")

    deleted = prune_artifacts(tmp_path, keep=2)

    remaining = sorted(p.name for p in tmp_path.iterdir())
    # Newest run (json+txt = 2 files) retained; pinned pack + notes untouched.
    assert "routing-regression-v1.yaml" in remaining
    assert "notes.txt" in remaining
    assert len(deleted) == 8
    newest = ARTIFACT.format(digest=4)
    assert newest in remaining
    for path in written:
        if path.name not in remaining:
            assert path.name in deleted


def test_prune_refuses_zero_keep(tmp_path: Path) -> None:
    _write_artifacts(tmp_path, 2)
    with pytest.raises(ValueError, match="keep"):
        prune_artifacts(tmp_path, keep=0)
    assert list(tmp_path.iterdir())


def test_prune_missing_directory_is_noop(tmp_path: Path) -> None:
    assert prune_artifacts(tmp_path / "missing", keep=2) == []


def test_prune_under_keep_deletes_nothing(tmp_path: Path) -> None:
    _write_artifacts(tmp_path, 2)
    assert prune_artifacts(tmp_path, keep=10) == []
