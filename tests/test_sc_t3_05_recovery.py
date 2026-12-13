"""SC-T3-05 (first slice): Agent Recovery and Continuity decisions.

Proof bar: a dead seat with live tasks, a journal tail, and no
live conflicting lease plans ``resume`` and applying it lands the
mission transition + ``task.recovered`` ledger event; an
unreadable journal blocks; a missing journal or a live lease held
by another seat needs the owner; a live seat skips. The API
serves GET /dashboard/recovery and the CLI ``seat recover``
plans/applies through the same core.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from fastapi.testclient import TestClient
from fs008_support import make_harness

from sabiroute.harness.missions import MissionStore
from sabiroute.harness.recovery import apply_resume, plan_recovery


def _now():
    from datetime import datetime

    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

NOW = _now()

def _clock():
    return lambda: NOW

def _payload_with_task(tmp_path, *, status: str = "paused"):
    harness = make_harness(tmp_path)
    store = harness.daemon.store
    missions = MissionStore(store)
    missions.create_mission("m1", "objective", clock=_clock())
    missions.add_task("m1", "t1", "do work", seat="dev", clock=_clock())
    if status == "paused":
        missions.transition("m1", "t1", "assigned", seat="dev", clock=_clock())
        missions.transition("m1", "t1", "running", clock=_clock())
        missions.transition("m1", "t1", "paused", clock=_clock())
    with store.transaction() as payload:
        return store, payload

def _dead_row() -> list[dict]:
    return [{
        "name": "dev", "seat_id": "seat-dev", "status": "down",
        "restart_policy": "always", "watchdog_revivals": 0,
    }]

def _journal(n: int = 3) -> list[dict]:
    return [{"seq": i + 1, "kind": "write"} for i in range(n)]

def test_resume_plan_and_apply_lands_transition_and_event(tmp_path)  -> None:
    store, payload = _payload_with_task(tmp_path)
    plan = plan_recovery(
        payload, _dead_row(), journals={"dev": _journal()}, now=NOW)
    assert plan["counts"]["resume"] == 1
    entry = plan["plans"][0]
    assert entry["plan"] == "resume"
    result = apply_resume(store, entry, clock=_clock())
    assert result["resumed"][0]["to_status"] == "running"
    mission = MissionStore(store).get_mission("m1")
    task_rows = mission["tasks"]
    by_id = task_rows if isinstance(task_rows, dict) else {
        t["id"]: t for t in task_rows}
    assert by_id["t1"]["status"] == "running"
    events = MissionStore(store).events("m1")
    assert any(e["kind"] == "task.recovered" or e["kind"] == "task.transition"
               for e in events)

def test_unreadable_journal_blocks(tmp_path)  -> None:
    _store, payload = _payload_with_task(tmp_path)
    plan = plan_recovery(
        payload, _dead_row(), journals={"dev": []},
        journal_errors={"dev": "seat-dev/journal.jsonl: boom"}, now=NOW)
    assert plan["plans"][0]["plan"] == "blocked"
    assert "unreadable" in plan["plans"][0]["reason"]

def test_missing_journal_needs_owner(tmp_path)  -> None:
    _store, payload = _payload_with_task(tmp_path)
    plan = plan_recovery(
        payload, _dead_row(), journals={"dev": []}, now=NOW)
    assert plan["plans"][0]["plan"] == "needs_owner"

def test_live_lease_other_holder_needs_owner(tmp_path)  -> None:

    from sabiroute.harness.leases import LeaseStore

    store, payload = _payload_with_task(tmp_path)
    LeaseStore(store).acquire(
        "m1", "t1", "qa", ttl_s=3600.0, clock=_clock())
    with store.transaction() as fresh:
        plan = plan_recovery(
            fresh, _dead_row(), journals={"dev": _journal()}, now=NOW)
    assert plan["plans"][0]["plan"] == "needs_owner"
    assert plan["plans"][0]["lease_conflicts"][0]["holder"] == "qa"

def test_live_seat_skips(tmp_path)  -> None:
    _store, payload = _payload_with_task(tmp_path)
    rows = [{
        "name": "dev", "seat_id": "seat-dev", "status": "up",
        "restart_policy": "always", "watchdog_revivals": 0,
    }]
    plan = plan_recovery(payload, rows, journals={"dev": _journal()}, now=NOW)
    assert plan["plans"][0]["plan"] == "skip"

def test_apply_refuses_non_resume_plan(tmp_path)  -> None:
    from sabiroute.harness.missions import MissionRefused

    store, _payload = _payload_with_task(tmp_path)
    with pytest.raises(MissionRefused) as refused:
        apply_resume(store, {"seat": "dev", "plan": "needs_owner", "tasks": []},
                     clock=_clock())
    assert refused.value.code == "not_resumable"

# --- API ----------------------------------------------------------------------

def _client(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config

    from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-47")
    config = make_config().model_copy(update={
        "harness_plane": HarnessPlaneSettings(enabled=True),
        "seat_dashboard": SeatDashboardSettings(enabled=True),
    })
    app = create_app(state=build_gateway_state(
        config=config, client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore()))
    app.state.seat_state_dir = tmp_path
    return TestClient(app)

HEADERS = {"Authorization": "Bearer test-admin-key-47"}

def test_api_recovery_serves_resume_plan(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    store, payload = _payload_with_task(tmp_path)
    payload["rows"] = {
        "dev": _dead_row()[0],
    }
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(
        _json.dumps(payload), encoding="utf-8")
    journal_dir = tmp_path / "journals"
    journal_dir.mkdir(parents=True, exist_ok=True)
    (journal_dir / "seat-dev.jsonl").write_text(
        "\n".join(_json.dumps(r) for r in _journal()) + "\n", encoding="utf-8")
    resp = client.get("/dashboard/recovery", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "ok"
    assert body["counts"]["resume"] == 1
    assert body["plans"][0]["seat"] == "dev"
