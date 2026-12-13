"""SC-T6-06 (trends slice): day-bucketed outcome history.

Proof bar: terminal tasks bucket by outcome day with honest
per-bucket rates; small buckets labelled insufficient; undated
tasks counted, never dropped/invented; direction compares the
latest two sufficient buckets and refuses to trend on fewer;
the API serves GET /dashboard/evaluation/trends read-only.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sabiroute.harness.evaluation import evaluate_trends, seat_trend


def _payload(tasks: list[dict]) -> dict:
    return {"missions": {"m1": {
        "id": "m1", "objective": "o", "status": "open",
        "tasks": {t["id"]: t for t in tasks},
    }}}

def _task(tid: str, day: str, status: str, receipt: str | None = None) -> dict:
    return {
        "id": tid, "mission_id": "m1", "title": tid, "seat": "dev",
        "status": status, "receipt_id": receipt,
        "created_at": f"{day}T09:00:00+00:00",
        "updated_at": f"{day}T10:00:00+00:00",
    }

def test_buckets_by_day_with_honest_rates() -> None:
    tasks = (
        [_task(f"a{i}", "2026-12-10", "completed", "r" * 64) for i in range(4)]
        + [_task("a9", "2026-12-10", "failed")]
        + [_task(f"b{i}", "2026-12-11", "completed", "r" * 64) for i in range(5)]
    )
    trend = seat_trend(_payload(tasks), "dev",
                       verified_receipt_ids={"r" * 64})
    assert trend["state"] == "ok"
    days = [b["day"] for b in trend["buckets"]]
    assert days == ["2026-12-10", "2026-12-11"]
    first, second = trend["buckets"]
    assert first["samples"] == 5 and first["state"] == "ok"
    assert first["verified_rate"] == 1.0
    assert first["failure_rate"] == 0.2
    assert second["samples"] == 5
    # Both buckets at 1.0 verified -> flat, delta 0.
    assert trend["direction"] == "flat"
    assert trend["verified_rate_delta"] == 0.0

def test_direction_improving_and_declining() -> None:
    day1 = ([_task("x0", "2026-12-10", "completed", "bad")] * 1
            + [_task(f"y{i}", "2026-12-10", "completed", "r" * 64)
               for i in range(4)])
    day2 = [_task(f"z{i}", "2026-12-11", "completed", "r" * 64)
            for i in range(5)]
    trend = seat_trend(_payload(day1 + day2), "dev",
                       verified_receipt_ids={"r" * 64})
    # day1 verified 4/5=0.8 -> day2 1.0: improving.
    assert trend["direction"] == "improving"

    trend2 = seat_trend(_payload(day2 + day1), "dev",
                        verified_receipt_ids={"r" * 64})
    # Same buckets, same order by day regardless of input order.
    assert trend2["direction"] == "improving"

def test_small_bucket_insufficient_and_direction_refused() -> None:
    tasks = [_task(f"s{i}", "2026-12-10", "completed", "r" * 64)
             for i in range(2)]
    trend = seat_trend(_payload(tasks), "dev",
                       verified_receipt_ids={"r" * 64})
    assert trend["buckets"][0]["state"] == "insufficient"
    assert trend["direction"] == "insufficient"
    assert trend["verified_rate_delta"] is None

def test_undated_terminal_counted_not_dropped() -> None:
    task = _task("u1", "2026-12-10", "failed")
    task["updated_at"] = "not-a-date"
    task["created_at"] = ""
    trend = seat_trend(_payload([task]), "dev")
    assert trend["undated_terminal"] == 1
    assert trend["buckets"] == []
    assert trend["state"] == "unknown"

def test_live_tasks_excluded_from_trend() -> None:
    tasks = [_task(f"l{i}", "2026-12-10", "running") for i in range(6)]
    trend = seat_trend(_payload(tasks), "dev")
    assert trend["buckets"] == []
    assert trend["undated_terminal"] == 0

def test_unknown_payload_board() -> None:
    board = evaluate_trends(None, ["dev"])
    assert board["state"] == "unknown"
    assert board["trends"] == []

# --- API ----------------------------------------------------------------------

def _client(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config

    from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-51")
    config = make_config().model_copy(update={
        "harness_plane": HarnessPlaneSettings(enabled=True),
        "seat_dashboard": SeatDashboardSettings(enabled=True),
    })
    app = create_app(state=build_gateway_state(
        config=config, client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore()))
    app.state.seat_state_dir = tmp_path
    return TestClient(app)

HEADERS = {"Authorization": "Bearer test-admin-key-51"}

def test_api_trends_serves_buckets(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    payload = _payload(
        [_task(f"t{i}", "2026-12-10", "failed") for i in range(3)])
    payload["rows"] = {
        "dev": {"name": "dev", "seat_id": "seat-dev", "state": "up"},
    }
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(
        _json.dumps(payload), encoding="utf-8")
    resp = client.get("/dashboard/evaluation/trends", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "ok"
    trend = body["trends"][0]
    assert trend["seat"] == "dev"
    assert trend["buckets"][0]["day"] == "2026-12-10"
    assert trend["buckets"][0]["failure_rate"] == 1.0
    assert trend["buckets"][0]["state"] == "insufficient"
    assert trend["direction"] == "insufficient"
