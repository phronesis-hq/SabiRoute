"""SC-T4-10 (first slice): Declarative Workflow Specs.

Proof bar (row): a 3-seat workflow is declarable and its run
shapes per stage/seat; a failed verification gate halts in
``needs_owner`` (never auto-retried); replaying the ledger
reconstructs run state. Spec validation refuses cycles,
unknown stages, and duplicates by name. The API serves specs
+ replayed runs read-only.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sabiroute.harness.workflow import (
    WorkflowRefused,
    advance_run,
    plan_run,
    plan_workflow,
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

def test_three_seat_spec_validates_and_run_shapes() -> None:
    planned = plan_workflow(SPEC)
    assert planned["digest"]
    run = plan_run(SPEC, run_id="run-1")
    assert run["status"] == "ready"
    assert run["spec_digest"] == planned["digest"]
    assert [s["seat"] for s in run["spec"]["stages"]] == ["dev", "qa", "verifier"]

def test_cycle_refused_naming_loop() -> None:
    spec = {**SPEC, "edges": [["build", "test"], ["test", "build"]]}
    with pytest.raises(WorkflowRefused) as refused:
        plan_workflow(spec)
    assert refused.value.code == "cycle"
    assert "build" in refused.value.reason

def test_unknown_stage_and_gate_refused() -> None:
    with pytest.raises(WorkflowRefused) as edge:
        plan_workflow({**SPEC, "edges": [["build", "nope"]]})
    assert edge.value.code == "unknown_stage"
    with pytest.raises(WorkflowRefused) as gate:
        plan_workflow({**SPEC, "gates": ["nope"]})
    assert gate.value.code == "unknown_stage"

def test_duplicate_stage_refused() -> None:
    spec = {**SPEC, "stages": SPEC["stages"] + [{"id": "build", "seat": "qa"}]}
    with pytest.raises(WorkflowRefused) as refused:
        plan_workflow(spec)
    assert refused.value.code == "duplicate_stage"

def _event(kind: str, stage: str, run_id: str = "run-1") -> dict:
    return {"mission_id": run_id, "kind": kind, "task_id": stage}

def test_failed_gate_halts_needs_owner() -> None:
    run = plan_run(SPEC, run_id="run-1")
    events = [
        _event("workflow.stage_completed", "build"),
        _event("workflow.stage_completed", "test"),
        _event("workflow.gate_failed", "verify"),
    ]
    verdict = advance_run(run, events)
    assert verdict["status"] == "needs_owner"
    assert "verify" in verdict["reason"]

def test_replay_reconstructs_completed_run() -> None:
    run = plan_run(SPEC, run_id="run-1")
    events = [
        _event("workflow.stage_completed", s)
        for s in ("build", "test", "verify")
    ]
    replayed = replay_run(run, events)
    assert replayed["status"] == "completed"
    assert replayed["events_replayed"] == 3
    assert replayed["spec_digest"] == run["spec_digest"]

def test_partial_run_reports_running() -> None:
    run = plan_run(SPEC, run_id="run-1")
    verdict = advance_run(run, [_event("workflow.stage_completed", "build")])
    assert verdict["status"] == "running"
    assert "1/3" in verdict["reason"]

# --- API ----------------------------------------------------------------------

def _client(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config

    from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-50")
    config = make_config().model_copy(update={
        "harness_plane": HarnessPlaneSettings(enabled=True),
        "seat_dashboard": SeatDashboardSettings(enabled=True),
    })
    app = create_app(state=build_gateway_state(
        config=config, client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore()))
    app.state.seat_state_dir = tmp_path
    return TestClient(app)

HEADERS = {"Authorization": "Bearer test-admin-key-50"}

def test_api_workflows_validates_and_replays(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    run = plan_run(SPEC, run_id="run-1")
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(_json.dumps({
        "rows": {
            "dev": {"name": "dev", "seat_id": "seat-dev", "state": "up"},
        },
        "events": [],
        "workflow_specs": [SPEC, {**SPEC, "workflow_id": "bad",
                                   "edges": [["build", "build"]]}],
        "workflow_runs": [run],
        "mission_events": [
            _event("workflow.stage_completed", "build"),
            _event("workflow.gate_failed", "verify"),
        ],
    }), encoding="utf-8")
    resp = client.get("/dashboard/workflows", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "ok"
    by_id = {s["workflow_id"]: s for s in body["specs"]}
    assert by_id["ship"]["digest"]
    assert by_id["bad"]["state"] == "refused"
    assert by_id["bad"]["code"] == "cycle"
    assert body["runs"][0]["status"] == "needs_owner"
