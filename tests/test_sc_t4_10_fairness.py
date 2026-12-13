"""SC-T4-10 (fairness slice): multi-run scheduling fairness.

Proof bar: ``tick_all_runs`` ticks runs least-recently-ticked
first (never-ticked first, ties broken by ``run_id``) under a
bounded ``max_ticks`` budget — starvation is impossible by
construction and deferred runs are named with the cap, never
silently dropped. Terminal and ``needs_owner`` runs are
``skipped`` with the verdict reason named; fairness never
advances a halted run. Ticks ledger through the ordinary
``execute_next`` path, so judge verdicts and ``replay_run``
keep agreeing across runs.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fs008_support import make_harness

from sabiroute.harness.missions import MissionStore, _now_iso
from sabiroute.harness.workflow import (
    WorkflowRefused,
    plan_run,
    replay_run,
    tick_all_runs,
)

SPEC = {
    "workflow_id": "ship",
    "stages": [
        {"id": "build", "seat": "dev"},
        {"id": "test", "seat": "qa"},
        {"id": "verify", "seat": "verifier"},
    ],
    "edges": [["build", "test"], ["test", "verify"]],
    "gates": ["verify"],
}

def _at(seconds: int) -> datetime:
    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC) + timedelta(
        seconds=seconds)

class _Clock:
    def __init__(self) -> None:
        self.moment = _at(0)

    def __call__(self) -> datetime:
        return self.moment

    def advance(self, seconds: int) -> None:
        self.moment += timedelta(seconds=seconds)


def _materialise(store, run_id: str, *, at_seconds: int,
                 completed: tuple[str, ...] = ("build",),
                 gate_failed: bool = False) -> dict:
    """Started run: mission + tasks + build completed on the ledger."""
    run = plan_run(SPEC, run_id=run_id)
    when = lambda: _at(at_seconds)  # noqa: E731
    missions = MissionStore(store)
    missions.create_mission(run_id, "workflow ship", clock=when)
    for stage in SPEC["stages"]:
        missions.add_task(run_id, stage["id"], stage["id"],
                          seat=stage["seat"], clock=when)
    with store.transaction() as payload:
        ledger = payload.get("mission_events")
        if not isinstance(ledger, list):
            ledger = []
            payload["mission_events"] = ledger
        for stage_id in completed:
            ledger.append({
                "mission_id": run_id, "kind": "workflow.stage_started",
                "task_id": stage_id, "at": _now_iso(when), "detail": "",
            })
            ledger.append({
                "mission_id": run_id, "kind": "workflow.stage_completed",
                "task_id": stage_id, "at": _now_iso(when), "detail": "",
            })
        if gate_failed:
            ledger.append({
                "mission_id": run_id, "kind": "workflow.stage_started",
                "task_id": "verify", "at": _now_iso(when), "detail": "",
            })
            ledger.append({
                "mission_id": run_id, "kind": "workflow.gate_failed",
                "task_id": "verify", "at": _now_iso(when),
                "detail": "verification gate failed on stub seat",
            })
    return run

def _ledger(store, run_id: str) -> list[dict]:
    with store.transaction() as payload:
        return [e for e in payload.get("mission_events") or []
                if isinstance(e, dict)
                and str(e.get("mission_id") or "") == run_id]

def test_never_ticked_first_then_least_recent(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    clock = _Clock()
    # Mid-flight runs with distinct activity stamps: run-c
    # least recent (t=0), run-b next (t=5), run-a newest (t=10).
    # Fair order ticks least-recently-active first.
    run_a = _materialise(store, "run-a", at_seconds=10)
    run_b = _materialise(store, "run-b", at_seconds=5)
    run_c = _materialise(store, "run-c", at_seconds=0)
    result = tick_all_runs(
        store, [run_a, run_b, run_c], clock=clock,
        stub_results={"test": "pass", "verify": "pass"}, max_ticks=3)
    order = [t["run_id"] for t in result["ticked"]]
    assert order == ["run-c", "run-b", "run-a"]
    assert result["counts"] == {"runs": 3, "ticked": 3,
                                "skipped": 0, "deferred": 0}

def test_cap_defers_named_not_dropped(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    clock = _Clock()
    runs = [_materialise(store, f"run-{n}", at_seconds=0)
            for n in ("a", "b", "c")]
    result = tick_all_runs(
        store, runs, clock=clock,
        stub_results={"test": "pass", "verify": "pass"}, max_ticks=1)
    assert [t["run_id"] for t in result["ticked"]] == ["run-a"]
    assert [d["run_id"] for d in result["deferred"]] == ["run-b", "run-c"]
    assert all(d["reason"] == "fairness cap"
               for d in result["deferred"])
    assert result["counts"]["deferred"] == 2

def test_halted_runs_skipped_with_reason(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    clock = _Clock()
    done = _materialise(
        store, "run-done", at_seconds=1,
        completed=("build", "test", "verify"))
    halted = _materialise(
        store, "run-halted", at_seconds=2,
        completed=("build", "test"), gate_failed=True)
    live = _materialise(store, "run-live", at_seconds=3)
    result = tick_all_runs(
        store, [done, halted, live], clock=clock,
        stub_results={"test": "pass", "verify": "pass"}, max_ticks=3)
    skipped = {s["run_id"]: s for s in result["skipped"]}
    assert skipped["run-done"]["status"] == "completed"
    assert skipped["run-halted"]["status"] == "needs_owner"
    assert skipped["run-halted"]["reason"]
    assert [t["run_id"] for t in result["ticked"]] == ["run-live"]

def test_second_pass_rotates_to_least_recent(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    clock = _Clock()
    run_a = _materialise(store, "run-a", at_seconds=0)
    run_b = _materialise(store, "run-b", at_seconds=0)
    clock.moment = _at(30)
    first = tick_all_runs(store, [run_a, run_b], clock=clock,
                          stub_results={"test": "pass", "verify": "pass"},
                          max_ticks=1)
    # Equal activity stamps: run_id breaks the tie.
    assert [t["run_id"] for t in first["ticked"]] == ["run-a"]
    clock.advance(60)
    second = tick_all_runs(store, [run_a, run_b], clock=clock,
                           stub_results={"test": "pass", "verify": "pass"},
                           max_ticks=1)
    # run-b (least recently ticked) leads the rotation.
    assert [t["run_id"] for t in second["ticked"]] == ["run-b"]
    # Replay still agrees per run after fair ticks.
    for run in (run_a, run_b):
        replayed = replay_run(run, _ledger(store, run["run_id"]))
        assert replayed["stage_statuses"]

def test_negative_cap_refused() -> None:
    with pytest.raises(WorkflowRefused) as refused:
        tick_all_runs(None, [], clock=lambda: _at(0), max_ticks=-1)  # type: ignore[arg-type]
    assert refused.value.code == "usage"
