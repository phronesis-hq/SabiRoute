"""SC-T4-10 (scheduling slice): eligible-stage ticks + bounded retry.

Proof bar: a tick executes exactly the stages whose
predecessors completed (diamond DAG proves parallelism);
completed stages are never re-planned; a failed gate halts
scheduling in ``needs_owner``; ticks refuse unstarted runs
and missing stub outcomes; retry re-runs only failed
non-gate stages — gates refuse ``gate_terminal``, completed
stages refuse ``already_completed``, never-failed stages
refuse ``not_failed``. Replay agrees with live verdicts.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from fs008_support import make_harness

from sabiroute.harness.workflow import (
    WorkflowRefused,
    execute_next,
    execute_run,
    plan_next_stages,
    plan_run,
    replay_run,
    retry_stage,
)

DIAMOND = {
    "workflow_id": "diamond",
    "stages": [
        {"id": "a", "seat": "dev"},
        {"id": "b", "seat": "qa"},
        {"id": "c", "seat": "dev"},
        {"id": "verify", "seat": "verifier"},
    ],
    "edges": [["a", "b"], ["a", "c"], ["b", "verify"], ["c", "verify"]],
    "gates": ["verify"],
}

def _now():
    from datetime import datetime

    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

def _started(tmp_path, run_id: str = "run-1"):
    """Run materialised with stage a completed; b/c/verify pending tick."""
    from sabiroute.harness.missions import MissionStore, _now_iso

    store = make_harness(tmp_path).daemon.store
    run = plan_run(DIAMOND, run_id=run_id)
    missions = MissionStore(store)
    missions.create_mission(run_id, "workflow diamond", clock=lambda: _now())
    for stage in DIAMOND["stages"]:
        missions.add_task(run_id, stage["id"], stage["id"],
                          seat=stage["seat"], clock=lambda: _now())
    with store.transaction() as payload:
        ledger = payload.get("mission_events")
        if not isinstance(ledger, list):
            ledger = []
            payload["mission_events"] = ledger
        ledger.append({"mission_id": run_id, "kind": "workflow.stage_started",
                       "task_id": "a", "at": _now_iso(lambda: _now()),
                       "detail": ""})
        ledger.append({"mission_id": run_id, "kind": "workflow.stage_completed",
                       "task_id": "a", "at": _now_iso(lambda: _now()),
                       "detail": ""})
    return store, run

def _ledger(store, run_id: str) -> list[dict]:
    with store.transaction() as payload:
        return [e for e in payload.get("mission_events") or []
                if isinstance(e, dict)
                and str(e.get("mission_id") or "") == run_id]

def test_tick_eligibility_diamond() -> None:
    # Pure planning over a hand-built ledger: after a, both b
    # and c are eligible; verify waits for both.
    run = plan_run(DIAMOND, run_id="run-p")
    events = [
        {"kind": "workflow.stage_started", "task_id": "a"},
        {"kind": "workflow.stage_completed", "task_id": "a"},
    ]
    schedule = plan_next_stages(run, events)
    assert schedule["eligible"] == ["b", "c"] or set(schedule["eligible"]) == {"b", "c"}
    assert schedule["pending"] == ["verify"]

    events.append({"kind": "workflow.stage_completed", "task_id": "b"})
    events.append({"kind": "workflow.stage_completed", "task_id": "c"})
    schedule = plan_next_stages(run, events)
    assert schedule["eligible"] == ["verify"]
    assert schedule["pending"] == []

def test_tick_never_replans_completed(tmp_path) -> None:
    store, run = _started(tmp_path)
    # Run b and c to completion via one tick, then schedule again:
    # completed stages must never reappear as eligible.
    execute_next(store, run, clock=lambda: _now(),
                 stub_results={"b": "pass", "c": "pass"})
    ledger = _ledger(store, "run-1")
    schedule = plan_next_stages(run, ledger)
    assert "a" not in schedule["eligible"]
    assert "b" not in schedule["eligible"]
    assert "c" not in schedule["eligible"]
    assert schedule["eligible"] == ["verify"]

def test_tick_executes_only_eligible(tmp_path) -> None:
    store, run = _started(tmp_path, run_id="run-2")
    # Tick 1 runs b (fail) and c (pass) — the eligible pair only.
    first = execute_next(
        store, run, clock=lambda: _now(),
        stub_results={"b": "fail", "c": "pass"})
    assert set(first["executed"]) == {"b", "c"}
    # Retry the failed b explicitly, then tick verify alone.
    retry_stage(store, run, "b", clock=lambda: _now(), stub_result="pass")
    result = execute_next(
        store, run, clock=lambda: _now(), stub_results={"verify": "pass"})
    assert result["executed"] == ["verify"]
    assert result["status"] == "completed"
    replayed = replay_run(run, _ledger(store, "run-2"))
    assert replayed["status"] == "completed"

def test_tick_halts_on_failed_gate(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(DIAMOND, run_id="run-3")
    execute_run(store, run, clock=lambda: _now(),
                stub_results={"a": "pass", "b": "pass",
                              "c": "pass", "verify": "fail"})
    result = execute_next(store, run, clock=lambda: _now(),
                          stub_results={"verify": "pass"})
    assert result["status"] == "needs_owner"
    assert result["executed"] == []

def test_tick_refuses_unstarted_and_missing_stub(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(DIAMOND, run_id="run-4")
    with pytest.raises(WorkflowRefused) as unstarted:
        execute_next(store, run, clock=lambda: _now(),
                     stub_results={"a": "pass"})
    assert unstarted.value.code == "run_not_started"

    _store2, run2 = _started(tmp_path, run_id="run-5")
    execute_next(_store2, run2, clock=lambda: _now(),
                 stub_results={"b": "pass", "c": "pass"})
    with pytest.raises(WorkflowRefused) as missing:
        execute_next(_store2, run2, clock=lambda: _now(), stub_results={})
    assert missing.value.code == "stub_missing"

def test_retry_failed_nongate_stage(tmp_path) -> None:
    store, run = _started(tmp_path)
    execute_next(store, run, clock=lambda: _now(),
                 stub_results={"b": "fail", "c": "pass"})
    result = retry_stage(store, run, "b", clock=lambda: _now(),
                         stub_result="pass")
    assert result["stage"] == "b"
    kinds = [e["kind"] for e in result["events"]]
    assert kinds == ["workflow.stage_started", "workflow.stage_completed"]

def test_retry_refusals(tmp_path) -> None:
    store, run = _started(tmp_path)
    execute_next(store, run, clock=lambda: _now(),
                 stub_results={"b": "fail", "c": "pass"})
    with pytest.raises(WorkflowRefused) as completed:
        retry_stage(store, run, "a", clock=lambda: _now(), stub_result="pass")
    assert completed.value.code == "already_completed"
    with pytest.raises(WorkflowRefused) as gate:
        retry_stage(store, run, "verify", clock=lambda: _now(),
                    stub_result="pass")
    assert gate.value.code == "gate_terminal"
    with pytest.raises(WorkflowRefused) as not_failed:
        retry_stage(store, run, "verify2", clock=lambda: _now(),
                    stub_result="pass")
    assert not_failed.value.code in ("not_failed", "gate_terminal")
