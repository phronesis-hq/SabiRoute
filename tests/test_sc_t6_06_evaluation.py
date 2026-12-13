"""SC-T6-06 (first slice): Agent Performance and Evaluation Engine.

Proof bar: per-seat outcome sheets reconcile with the mission
task records (status counts, terminal/live splits); verified
completion rate counts only SC-T6-08-verified receipts and
names unverified completions; samples below the minimum are
labelled insufficient with sizes and never ranked; ranking
holds only within the sufficient cohort; unknown payload
renders the honest unknown board; the API serves
GET /dashboard/evaluation read-only.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from fastapi.testclient import TestClient
from fs008_support import make_harness

from sabiroute.harness.evaluation import evaluate_all, evaluate_seat


def _now():
    from datetime import datetime

    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

def _seed(tmp_path, seat_tasks: dict[str, list[tuple[str, str | None]]]):
    """seat_tasks: seat -> [(status, receipt_id)] completed via store."""
    from sabiroute.harness.missions import MissionStore

    harness = make_harness(tmp_path)
    store = harness.daemon.store
    missions = MissionStore(store)
    clock = lambda: _now()  # noqa: E731
    missions.create_mission("m1", "objective", clock=clock)
    counter = 0
    for seat, tasks in seat_tasks.items():
        for status, receipt_id in tasks:
            counter += 1
            task_id = f"t{counter}"
            missions.add_task("m1", task_id, "work", seat=seat, clock=clock)
            if status == "pending":
                continue
            missions.transition("m1", task_id, "assigned", seat=seat, clock=clock)
            if status == "assigned":
                continue
            missions.transition("m1", task_id, "running", clock=clock)
            if status == "running":
                continue
            if status == "completed":
                missions.transition(
                    "m1", task_id, "completed", clock=clock,
                    receipt_id=receipt_id or ("r" * 64), verified=True)
            elif status == "failed":
                missions.transition("m1", task_id, "failed", clock=clock)
            elif status == "cancelled":
                missions.transition("m1", task_id, "cancelled", clock=clock)
    with store.transaction() as payload:
        return payload

def test_outcome_sheet_reconciles_and_names_unverified(tmp_path) -> None:
    payload = _seed(tmp_path, {
        "dev": [("completed", "a" * 64), ("completed", "b" * 64),
                ("failed", None), ("running", None), ("pending", None)],
    })
    sheet = evaluate_seat(
        payload, "dev", verified_receipt_ids={"a" * 64})
    assert sheet["state"] == "ok"
    assert sheet["samples"] == 5
    assert sheet["by_status"]["completed"] == 2
    assert sheet["terminal"] == 3 and sheet["live"] == 2
    assert sheet["proven_completions"] == 1
    assert sheet["verified_rate"] == 0.5
    assert len(sheet["unverified_completions"]) == 1
    assert sheet["unverified_completions"][0]["receipt_id"] == "b" * 64

def test_small_samples_insufficient_and_unranked(tmp_path) -> None:
    payload = _seed(tmp_path, {
        "dev": [("completed", "a" * 64)] * 5,
        "qa": [("completed", "c" * 64)],
    })
    board = evaluate_all(payload, ["dev", "qa"],
                         verified_receipt_ids={"a" * 64, "c" * 64})
    assert [s["seat"] for s in board["ranked"]] == ["dev"]
    assert board["insufficient"][0]["seat"] == "qa"
    assert board["insufficient"][0]["samples"] == 1
    assert board["insufficient"][0]["state"] == "insufficient"

def test_unknown_payload_is_unknown() -> None:
    board = evaluate_all(None, ["dev"])
    assert board["state"] == "unknown"
    assert board["ranked"] == []

def test_ledger_totals_carry_unknowns_not_zero_fill(tmp_path) -> None:
    payload = _seed(tmp_path, {"dev": [("completed", "a" * 64)] * 5})
    sheet = evaluate_seat(payload, "dev", ledger={
        "request_count": 9, "prompt_tokens": 100, "completion_tokens": 50,
        "estimated_cost_usd": "0.25", "unknown_cost_count": 2,
        "unknown_token_count": 0,
    }, verified_receipt_ids={"a" * 64})
    assert sheet["ledger"]["estimated_cost_usd"] == "0.25"
    assert sheet["ledger"]["unknown_cost_count"] == 2

# --- API ----------------------------------------------------------------------

def _client(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config

    from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-48")
    config = make_config().model_copy(update={
        "harness_plane": HarnessPlaneSettings(enabled=True),
        "seat_dashboard": SeatDashboardSettings(enabled=True),
    })
    app = create_app(state=build_gateway_state(
        config=config, client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore()))
    app.state.seat_state_dir = tmp_path
    return TestClient(app)

HEADERS = {"Authorization": "Bearer test-admin-key-48"}

def test_api_evaluation_serves_sheets(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    payload = _seed(tmp_path, {
        "dev": [("completed", "a" * 64)] * 5,
        "qa": [("failed", None)],
    })
    payload["rows"] = {
        "dev": {"name": "dev", "seat_id": "seat-dev", "state": "up"},
        "qa": {"name": "qa", "seat_id": "seat-qa", "state": "up"},
    }
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(
        _json.dumps(payload), encoding="utf-8")
    resp = client.get("/dashboard/evaluation", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "ok"
    assert [s["seat"] for s in body["ranked"]] == ["dev"]
    assert body["insufficient"][0]["seat"] == "qa"
    # No receipts dir on disk -> completions unproven, named.
    assert body["ranked"][0]["proven_completions"] == 0
    assert len(body["ranked"][0]["unverified_completions"]) == 5
