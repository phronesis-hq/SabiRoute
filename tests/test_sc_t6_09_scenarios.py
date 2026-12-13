"""SC-T6-09: behavioural scenario library — named, runnable, isolated.

Proof bar: every shipped scenario passes on a fresh stub harness;
each result names its steps; scenarios are isolated (fresh harness
per scenario); an unknown id refuses naming the known set.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fs008_support import make_harness, up_default

from sabiroute.harness.scenarios import (
    SCENARIOS,
    get_scenario,
    run_all,
    run_scenario,
    scenario_ids,
)


def _factory_factory(tmp_path: Path):
    counter = {"n": 0}

    def factory():
        counter["n"] += 1
        root = tmp_path / f"sc{counter['n']}"
        root.mkdir(parents=True, exist_ok=True)
        h = make_harness(root)
        ctx = {"root": root, "up": lambda name="dev": up_default(h, name)}
        return h, ctx

    return factory

def test_registry_covers_each_family(tmp_path: Path) -> None:
    families = {sid.split(".")[0] for sid in scenario_ids()}
    assert families == {"lifecycle", "messaging", "diagnostics", "handshake", "keys"}
    assert len(SCENARIOS) >= 8

def test_every_scenario_passes_on_fresh_harness(tmp_path: Path) -> None:
    results = run_all(_factory_factory(tmp_path))
    failed = [r for r in results if not r.passed]
    assert failed == [], [r.as_dict() for r in failed]
    assert len(results) == len(SCENARIOS)

def test_steps_named_in_results(tmp_path: Path) -> None:
    factory = _factory_factory(tmp_path)
    h, ctx = factory()
    result = run_scenario("lifecycle.park-unpark", h, ctx)
    assert result.passed is True
    assert [s.step for s in result.steps] == ["park-dev"]

def test_scenarios_isolated_fresh_harness_each(tmp_path: Path) -> None:
    calls = {"n": 0}
    base = _factory_factory(tmp_path)

    def counting_factory():
        calls["n"] += 1
        return base()

    run_all(counting_factory)
    assert calls["n"] == len(SCENARIOS)

def test_unknown_scenario_refused_naming_known(tmp_path: Path) -> None:
    factory = _factory_factory(tmp_path)
    h, ctx = factory()
    with pytest.raises(Exception) as excinfo:
        run_scenario("nope.nope", h, ctx)
    assert "lifecycle" in str(excinfo.value)

def test_failing_step_reported_not_raised(tmp_path: Path) -> None:
    factory = _factory_factory(tmp_path)
    h, ctx = factory()
    # Sabotage: up now returns a down row; the scenario must report the
    # named step failure instead of raising through run_scenario.
    ctx["up"] = lambda name="dev": _down_row()
    result = run_scenario("lifecycle.up-down", h, ctx)
    assert result.passed is False
    assert result.failures()
    assert result.failures()[0].step == "up-dev"

class _DownRow:
    status = "down"
    pid = 1

def _down_row() -> _DownRow:
    return _DownRow()

def test_get_scenario_round_trip() -> None:
    scenario = get_scenario("messaging.ask-answer")
    assert scenario.id == "messaging.ask-answer"
    assert scenario.step_names() == ("ask-answer-roundtrip",)
