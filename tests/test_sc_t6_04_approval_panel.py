"""SC-T6-04 (UI remainder): the Human Approval and Intervention Centre panel.

Proof bar: pendings shape oldest-first with live panel states;
expired pendings show as expired and refuse answers (typed code,
never a half-grant); deciding through the panel lands the queue
vocabulary's terminal answer; sweeping marks stale rows expired
in the stored queue; unreadable state renders the honest unknown
board; the API serves GET /dashboard/approvals and the existing
POST answer route still records decisions.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from fastapi.testclient import TestClient

from sabiroute.harness.approval_panel import (
    panel_view,
    plan_panel_answer,
    sweep_expired,
)
from sabiroute.harness.approvals import ApprovalRefused, plan_request


def _now():
    from datetime import datetime

    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

NOW = _now()

def _row(*, age_s: float, seat: str = "dev", action: str = "connect.exec") -> dict:
    from datetime import timedelta

    request = plan_request(
        seat=seat, project="proj", action=action,
        now=NOW - timedelta(seconds=age_s), ttl_s=900.0)
    return request.as_dict()

# --- core ---------------------------------------------------------------------

def test_panel_orders_pending_oldest_first_and_annotates() -> None:
    queue = [_row(age_s=10), _row(age_s=300), _row(age_s=100, seat="qa")]
    view = panel_view(queue, now=NOW)
    assert view["state"] == "ok"
    assert [r["panel_state"] for r in view["pending"]] == ["pending"] * 3
    ages = [
        (NOW - _parse(r["requested_at"])).total_seconds()
        for r in view["pending"]
    ]
    assert ages == sorted(ages, reverse=True)
    assert view["counts"] == {"pending": 3, "expired": 0, "total": 3}

def _parse(value: str):
    from datetime import datetime

    return datetime.fromisoformat(value)

def test_expired_pending_shows_expired_and_refuses_answer() -> None:
    queue = [_row(age_s=2000)]
    swept, ids = sweep_expired(queue, now=NOW)
    assert ids and swept[0]["status"] == "expired"
    view = panel_view(swept, now=NOW)
    assert view["counts"]["expired"] == 1
    assert view["pending"] == []
    with pytest.raises(ApprovalRefused) as refused:
        plan_panel_answer(_row(age_s=2000), "allow-once", now=NOW)
    assert refused.value.code == "request_expired"

def test_panel_answer_lands_terminal_vocabulary() -> None:
    decided = plan_panel_answer(_row(age_s=60), "allow-once", now=NOW)
    assert decided["status"] == "allow-once"
    assert decided["answer"] == "allow-once"

def test_unknown_queue_is_unknown_not_all_clear() -> None:
    view = panel_view(None, now=NOW)
    assert view["state"] == "unknown"
    assert view["counts"]["total"] == 0

# --- API ----------------------------------------------------------------------

def _client(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    # Re-anchor the module NOW to real wall-clock time BEFORE the
    # API test builds its rows: the route sweeps against
    # datetime.now(UTC), so an import-time NOW drifts past the
    # 900s TTL and the "pending" row expires (pre-existing
    # time-bomb, defused here).
    global NOW
    from datetime import datetime as _dt

    NOW = _dt.now(_dt.now().astimezone().tzinfo)
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config

    from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-46")
    config = make_config().model_copy(update={
        "harness_plane": HarnessPlaneSettings(enabled=True),
        "seat_dashboard": SeatDashboardSettings(enabled=True),
    })
    app = create_app(state=build_gateway_state(
        config=config, client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore()))
    app.state.seat_state_dir = tmp_path
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    return TestClient(app)

def _seed(state_dir, queue: list[dict]) -> None:
    import json as _json


    (state_dir / "supervisor" / "supervisor.json").write_text(_json.dumps({
        "rows": {
            "dev": {"name": "dev", "seat_id": "seat-dev", "state": "up"},
        },
        "events": [],
        "pending_approvals": queue,
    }), encoding="utf-8")

HEADERS = {"Authorization": "Bearer test-admin-key-46"}

def test_api_panel_lists_and_answers(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    row = _row(age_s=60)
    _seed(tmp_path, [row])
    resp = client.get("/dashboard/approvals", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "ok"
    assert body["counts"]["pending"] == 1
    assert body["pending"][0]["panel_state"] == "pending"

    rid = row["request_id"]
    resp = client.post(
        f"/dashboard/approvals/{rid}/answer",
        headers=HEADERS, json={"answer": "allow-once"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "allow-once"

    resp = client.get("/dashboard/approvals", headers=HEADERS)
    body = resp.json()
    assert body["counts"]["pending"] == 0
    assert body["recent"][0]["panel_state"] == "answered"

def test_api_panel_sweeps_expired_rows(tmp_path, monkeypatch) -> None:
    from datetime import datetime, timedelta

    client = _client(tmp_path, monkeypatch)
    # The route sweeps against wall-clock now; seed a row that is
    # already stale in real time.
    request = plan_request(
        seat="dev", project="proj", action="connect.exec",
        now=datetime.now(UTC) - timedelta(seconds=5000),
        ttl_s=900.0)
    _seed(tmp_path, [request.as_dict()])
    resp = client.get("/dashboard/approvals", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["counts"]["expired"] == 1
    import json as _json

    stored = _json.loads(
        (tmp_path / "supervisor" / "supervisor.json").read_text(encoding="utf-8"))
    assert stored["pending_approvals"][0]["status"] == "expired"
