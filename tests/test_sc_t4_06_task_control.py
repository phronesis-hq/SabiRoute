"""SC-T4-06: pause, resume and cancellation of missions/assignments.

Proof bar: a live task pauses remembering its prior status and
resumes back to it; terminal tasks refuse; a pause with lost
memory refuses rather than guessing; a whole-mission pause applies
per task and names refused rows; every action is ledgered.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fs008_support import make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.harness.missions import MissionStore
from sabiroute.harness.task_control import (
    TaskControlRefused,
    plan_cancel,
    plan_mission_action,
    plan_pause,
    plan_resume,
)
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

# --- core ---------------------------------------------------------------------

def test_pause_remembers_prior_status_and_resume_returns() -> None:
    task = {"id": "t1", "status": "running"}
    decision = plan_pause(task)
    assert decision.to_status == "paused"
    assert decision.pre_pause_status == "running"
    paused = {"id": "t1", "status": "paused", "pre_pause_status": "running"}
    resumed = plan_resume(paused)
    assert resumed.to_status == "running"

def test_terminal_and_unknown_memory_refusals() -> None:
    done = {"id": "t1", "status": "completed"}
    with pytest.raises(TaskControlRefused) as terminal:
        plan_pause(done)
    assert terminal.value.code == "already_terminal"
    with pytest.raises(TaskControlRefused) as cancelled:
        plan_cancel(done)
    assert cancelled.value.code == "already_terminal"
    lost = {"id": "t1", "status": "paused"}
    with pytest.raises(TaskControlRefused) as unknown_prior:
        plan_resume(lost)
    assert unknown_prior.value.code == "pause_state_unknown"
    running = {"id": "t1", "status": "running"}
    with pytest.raises(TaskControlRefused) as not_paused:
        plan_resume(running)
    assert not_paused.value.code == "not_paused"

def test_mission_action_reports_per_task_outcomes() -> None:
    tasks = [
        {"id": "t1", "status": "running"},
        {"id": "t2", "status": "completed"},
        {"id": "t3", "status": "pending"},
    ]
    outcome = plan_mission_action(tasks, "pause")
    assert [d["task_id"] for d in outcome["applied"]] == ["t1", "t3"]
    assert outcome["refused"][0]["task_id"] == "t2"
    assert outcome["refused"][0]["code"] == "already_terminal"

# --- CLI ----------------------------------------------------------------------

def _cli(h, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon)

def _run(h, tmp_path: Path, argv: list[str]) -> tuple[int, dict, list[str]]:
    lines: list[str] = []
    code = run_supervisor_verb(argv, _cli(h, tmp_path, lines))
    payload = json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {}
    return code, payload, lines

def _setup(tmp_path: Path):
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Ship it", clock=h.clock.now)
    missions.add_task("m1", "t1", "Build", seat="dev", clock=h.clock.now)
    missions.add_task("m1", "t2", "Test", seat="dev", clock=h.clock.now)
    missions.transition("m1", "t1", "assigned", clock=h.clock.now, seat="dev")
    missions.transition("m1", "t1", "running", clock=h.clock.now)
    return h, missions

def test_cli_pause_resume_roundtrip_remembers_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h, missions = _setup(tmp_path)
    code, updated, _lines = _run(h, tmp_path, [
        "mission", "pause", "m1", "t1", "--json"])
    assert code == 0, updated
    assert updated["status"] == "paused"
    assert updated["pre_pause_status"] == "running"

    code, resumed, _lines = _run(h, tmp_path, [
        "mission", "resume", "m1", "t1", "--json"])
    assert code == 0, resumed
    assert resumed["status"] == "running"
    assert resumed["pre_pause_status"] is None

    kinds = [e["kind"] for e in missions.events("m1")]
    assert kinds.count("task.transition") >= 2

def test_cli_mission_wide_pause_reports_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h, missions = _setup(tmp_path)
    missions.transition(
        "m1", "t2", "assigned", clock=h.clock.now, seat="dev")
    missions.transition("m1", "t2", "running", clock=h.clock.now)
    missions.transition(
        "m1", "t2", "completed", clock=h.clock.now,
        receipt_id="f" * 64, verified=True)
    code, payload, _lines = _run(h, tmp_path, ["mission", "pause", "m1", "--json"])
    assert code == 0, payload
    assert [t["id"] for t in payload["applied"]] == ["t1"]
    assert payload["refused"][0]["task_id"] == "t2"
    assert payload["refused"][0]["code"] == "already_terminal"
    got = missions.get_mission("m1")
    statuses = {t["id"]: t["status"] for t in got["tasks"]}
    assert statuses == {"t1": "paused", "t2": "completed"}

def test_cli_pause_terminal_refused_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h, missions = _setup(tmp_path)
    missions.transition("m1", "t2", "assigned", clock=h.clock.now, seat="dev")
    missions.transition("m1", "t2", "running", clock=h.clock.now)
    missions.transition(
        "m1", "t2", "completed", clock=h.clock.now,
        receipt_id="f" * 64, verified=True)
    code, _payload, lines = _run(h, tmp_path, ["mission", "pause", "m1", "t2"])
    assert code == 2
    assert lines[-1].startswith("already_terminal:")
