"""SC-T4-10 (execution slice): stub-seat workflow execution.

Proof bar (row): a 3-seat workflow runs on stub seats — one
mission task per stage on its seat, stage events ledgered in
topological order; a failed verification gate halts the run
in ``needs_owner`` with later stages never started; replaying
the produced ledger reconstructs the same verdict. Missing
stub outcomes refuse before execution invents anything;
re-execution refuses ``run_exists``.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from fs008_support import make_harness

from sabiroute.harness.workflow import (
    WorkflowRefused,
    execute_run,
    plan_run,
    replay_run,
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

def _now():
    from datetime import datetime

    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

def test_three_seat_run_executes_on_stubs(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-1")
    result = execute_run(
        store, run, clock=lambda: _now(),
        stub_results={"build": "pass", "test": "pass", "verify": "pass"})
    assert result["status"] == "completed"
    assert result["halted_at"] is None
    kinds = [(e["kind"], e["task_id"]) for e in result["events"]]
    assert ("workflow.stage_started", "build") in kinds
    assert ("workflow.stage_completed", "verify") in kinds
    # Topological order: build before test before verify.
    started = [t for k, t in kinds if k == "workflow.stage_started"]
    assert started == ["build", "test", "verify"]
    # One mission task per stage, on its declared seat.
    from sabiroute.harness.missions import MissionStore

    mission = MissionStore(store).get_mission("run-1")
    seats = {t["id"]: t["seat"] for t in mission["tasks"]}
    assert seats == {"build": "dev", "test": "qa", "verify": "verifier"}

def test_failed_gate_halts_needs_owner(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-2")
    result = execute_run(
        store, run, clock=lambda: _now(),
        stub_results={"build": "pass", "test": "pass", "verify": "fail"})
    assert result["status"] == "needs_owner"
    assert result["halted_at"] == "verify"
    kinds = [e["kind"] for e in result["events"]]
    assert "workflow.gate_failed" in kinds

def test_replay_of_produced_ledger_agrees(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-3")
    result = execute_run(
        store, run, clock=lambda: _now(),
        stub_results={"build": "pass", "test": "fail", "verify": "pass"})
    replayed = replay_run(run, result["events"])
    assert replayed["status"] == result["status"]

def test_missing_stub_outcome_refuses(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-4")
    with pytest.raises(WorkflowRefused) as refused:
        execute_run(store, run, clock=lambda: _now(),
                    stub_results={"build": "pass"})
    assert refused.value.code == "stub_missing"

def test_reexecution_refused(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-5")
    outcomes = {"build": "pass", "test": "pass", "verify": "pass"}
    execute_run(store, run, clock=lambda: _now(), stub_results=outcomes)
    with pytest.raises(WorkflowRefused) as refused:
        execute_run(store, run, clock=lambda: _now(), stub_results=outcomes)
    assert refused.value.code == "run_exists"
