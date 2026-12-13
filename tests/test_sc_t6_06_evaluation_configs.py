"""SC-T6-06 (configurations slice): outcomes by declared model config.

Proof bar: seats pool by declared virtual_model with honest
pooled rates (verified counts only proven completions);
unconfigured seats listed by name, never guessed; small
groups insufficient and unranked; sufficient groups rank by
verified rate; the API serves
GET /dashboard/evaluation/configurations read-only.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sabiroute.harness.evaluation import compare_configurations


def _payload(tasks: dict[str, list[tuple[str, str | None]]]) -> dict:
    """tasks: seat -> [(status, receipt_id)] as mission task rows."""
    by_id: dict[str, dict] = {}
    n = 0
    for seat, entries in tasks.items():
        for status, receipt_id in entries:
            n += 1
            by_id[f"t{n}"] = {
                "id": f"t{n}", "mission_id": "m1", "title": f"t{n}",
                "seat": seat, "status": status, "receipt_id": receipt_id,
                "created_at": "2026-12-10T09:00:00+00:00",
                "updated_at": "2026-12-10T10:00:00+00:00",
            }
    return {"missions": {"m1": {
        "id": "m1", "objective": "o", "status": "open", "tasks": by_id,
    }}}

def test_pooled_rates_and_ranking() -> None:
    payload = _payload({
        # model-a: dev 3 proven + qa 2 proven of 5 completed, 1 failed
        "dev": [("completed", "r" * 64)] * 3,
        "qa": [("completed", "r" * 64)] * 2 + [("failed", None)],
        # model-b: solo 5 completed, none proven
        "solo": [("completed", "x" * 64)] * 5,
    })
    board = compare_configurations(
        payload, {"dev": "model-a", "qa": "model-a", "solo": "model-b"},
        verified_receipt_ids={"r" * 64})
    assert [g["configuration"] for g in board["ranked"]] == ["model-a", "model-b"]
    top = board["ranked"][0]
    assert top["seats"] == ["dev", "qa"]
    assert top["samples"] == 6
    assert top["proven_completions"] == 5
    assert top["verified_rate"] == 1.0
    assert top["failure_rate"] == 1 / 6
    bottom = board["ranked"][1]
    assert bottom["verified_rate"] == 0.0
    assert len(bottom["unverified_completions"]) == 5

def test_small_group_insufficient_unranked() -> None:
    payload = _payload({"dev": [("completed", "r" * 64)] * 2})
    board = compare_configurations(
        payload, {"dev": "tiny-model"}, verified_receipt_ids={"r" * 64})
    assert board["ranked"] == []
    assert board["insufficient"][0]["configuration"] == "tiny-model"
    assert board["insufficient"][0]["samples"] == 2
    assert board["insufficient"][0]["state"] == "insufficient"

def test_unconfigured_seats_listed_not_guessed() -> None:
    payload = _payload({"dev": [("completed", "r" * 64)] * 5})
    board = compare_configurations(
        payload, {"dev": None, "ghost": ""},
        verified_receipt_ids={"r" * 64})
    assert board["unconfigured"] == ["dev", "ghost"]
    assert board["ranked"] == [] and board["insufficient"] == []

def test_unknown_payload_board() -> None:
    board = compare_configurations(None, {"dev": "model-a"})
    assert board["state"] == "unknown"
    assert board["ranked"] == []

# --- API ----------------------------------------------------------------------

def _client(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config

    from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-52")
    config = make_config().model_copy(update={
        "harness_plane": HarnessPlaneSettings(enabled=True),
        "seat_dashboard": SeatDashboardSettings(enabled=True),
    })
    app = create_app(state=build_gateway_state(
        config=config, client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore()))
    app.state.seat_state_dir = tmp_path
    return TestClient(app)

HEADERS = {"Authorization": "Bearer test-admin-key-52"}

def test_api_configurations_groups_by_declared_model(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    payload = _payload({
        "dev": [("completed", "r" * 64)] * 5,
        "legacy": [("failed", None)] * 5,
    })
    payload["rows"] = {
        "dev": {"name": "dev", "seat_id": "seat-dev",
                "virtual_model": "model-a", "state": "up"},
        "legacy": {"name": "legacy", "seat_id": "seat-legacy",
                   "state": "up"},
    }
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(
        _json.dumps(payload), encoding="utf-8")
    resp = client.get("/dashboard/evaluation/configurations", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "ok"
    assert [g["configuration"] for g in body["ranked"]] == ["model-a"]
    assert body["ranked"][0]["seats"] == ["dev"]
    # No receipts dir: completions unproven, seen in pooled group.
    assert body["ranked"][0]["proven_completions"] == 0
    assert body["unconfigured"] == ["legacy"]
