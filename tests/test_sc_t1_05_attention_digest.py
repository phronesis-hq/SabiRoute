"""SC-T1-05 (slice): the For You attention digest.

Proof bar: blocked seats, pending approvals, failed/quarantined
seats, and completed-but-unverified tasks roll up into one digest;
dismissal is a recorded action filtered out of the roll-up;
"all clear" is explicit only with evidence slices present — no
evidence at all is ``unknown``, never a fake empty.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.harness.attention_digest import apply_dismissals, attention_digest
from sabiroute.main import create_app


@pytest.fixture()
def admin_key(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-46")
    return "test-admin-key-46"

def _app(tmp_path: Path, *, enabled: bool = True) -> TestClient:
    config = make_config().model_copy(
        update={
            "harness_plane": HarnessPlaneSettings(enabled=True),
            "seat_dashboard": SeatDashboardSettings(enabled=enabled),
        }
    )
    app = create_app(
        state=build_gateway_state(
            config=config,
            client=StubLiteLLMClient(),
            key_store=InMemoryApiKeyStore(),
        )
    )
    app.state.seat_state_dir = tmp_path
    return TestClient(app)

def _headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}

def _row(name: str, *, project: str = "demo", status: str = "up") -> dict:
    return {
        "name": name,
        "project": project,
        "status": status,
        "seat_id": f"s-{name}",
    }

def _write_state(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "supervisor" / "supervisor.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path

def _missions() -> dict:
    return {
        "m1": {
            "id": "m1",
            "tasks": {
                "t1": {"id": "t1", "status": "completed", "seat": "dev"},
                "t2": {
                    "id": "t2",
                    "status": "completed",
                    "seat": "qa",
                    "receipt_id": "f" * 64,
                },
                "t3": {"id": "t3", "status": "running", "seat": "dev"},
            },
        }
    }

# --- core ---------------------------------------------------------------------

def test_digest_rolls_up_every_category() -> None:
    views = [
        {"name": "dev", "project": "demo", "status": "blocked",
         "state": "running", "attention": False},
        {"name": "qa", "project": "demo", "status": "needs_manual_intervention",
         "state": "failed", "attention": True},
        {"name": "lead", "project": "demo", "status": "up",
         "state": "running", "attention": False},
    ]
    payload = {"pending_approvals": [
        {"seat": "dev", "project": "demo", "detail": "run rm -rf build/"}]}
    digest = attention_digest(views, missions=_missions(), payload=payload)
    assert digest["state"] == "needs_you"
    assert digest["count"] == 4  # blocked + approval + failed + unverified t1
    assert digest["categories"]["blocked"]["items"][0]["name"] == "dev"
    assert digest["categories"]["pending_approval"]["count"] == 1
    assert digest["categories"]["failed_or_quarantined"]["count"] == 1
    unverified = digest["categories"]["completed_awaiting_verification"]["items"]
    assert [i["task_id"] for i in unverified] == ["t1"]  # t2 receipted, t3 running

def test_digest_unknown_without_evidence_and_missing_queue_slice() -> None:
    empty = attention_digest([], missions=None, payload={})
    assert empty["state"] == "unknown"
    assert empty["categories"]["pending_approval"]["state"] == "unknown"
    assert empty["categories"]["pending_approval"]["count"] is None

def test_digest_all_clear_requires_evidence_slices() -> None:
    views = [{"name": "dev", "project": "demo", "status": "up",
              "state": "running", "attention": False}]
    digest = attention_digest(
        views, missions={}, payload={"pending_approvals": []})
    assert digest["state"] == "all_clear"
    assert digest["count"] == 0

def test_dismissals_filter_and_record() -> None:
    views = [{"name": "qa", "project": "demo", "status": "needs_manual_intervention",
              "state": "failed", "attention": True}]
    item_id = "failed_or_quarantined:demo/qa"
    payload: dict = {}
    apply_dismissals(payload, dismiss=[item_id])
    assert payload["digest_dismissed"] == [item_id]
    digest = attention_digest(
        views, missions={}, payload={**payload, "pending_approvals": []},
        dismissed_ids=payload["digest_dismissed"])
    assert digest["state"] == "all_clear"
    assert digest["dismissed_count"] == 1
    apply_dismissals(payload, undismiss=[item_id])
    assert payload["digest_dismissed"] == []

# --- routes -------------------------------------------------------------------

def test_for_you_route_aggregates_and_dismiss_records(
    tmp_path: Path, admin_key: str
) -> None:
    _write_state(tmp_path, {
        "rows": {
            "dev": _row("dev", status="blocked"),
            "qa": _row("qa", status="needs_manual_intervention"),
        },
        "missions": _missions(),
        "pending_approvals": [
            {"seat": "dev", "project": "demo", "detail": "push to main"}],
    })
    client = _app(tmp_path)
    resp = client.get("/dashboard/for-you", headers=_headers(admin_key))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "needs_you"
    assert body["count"] == 4
    blocked_id = body["categories"]["blocked"]["items"][0]["id"]

    resp = client.post(
        "/dashboard/for-you/dismiss",
        headers=_headers(admin_key),
        json={"dismiss": [blocked_id]})
    assert resp.status_code == 200, resp.text
    dismissed = resp.json()
    assert dismissed["dismissed_ids"] == [blocked_id]
    assert dismissed["count"] == 3
    # persisted in the state payload — dismissal is a recorded action
    stored = json.loads(
        (tmp_path / "supervisor" / "supervisor.json").read_text(encoding="utf-8"))
    assert stored["digest_dismissed"] == [blocked_id]
    assert stored["rows"].keys() == {"dev", "qa"}  # seats untouched

    resp = client.get("/dashboard/for-you", headers=_headers(admin_key))
    assert resp.json()["count"] == 3

def test_for_you_empty_state_is_unknown_not_all_clear(
    tmp_path: Path, admin_key: str
) -> None:
    client = _app(tmp_path)
    resp = client.get("/dashboard/for-you", headers=_headers(admin_key))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # No state file: empty team, but no missions/approvals evidence
    # slices either — honest unknown, never a fake empty.
    assert body["state"] == "unknown"
    assert body["categories"]["pending_approval"]["state"] == "unknown"

def test_for_you_all_clear_with_evidence_slices(
    tmp_path: Path, admin_key: str
) -> None:
    _write_state(tmp_path, {
        "rows": {"dev": _row("dev")},
        "missions": {},
        "pending_approvals": [],
    })
    client = _app(tmp_path)
    resp = client.get("/dashboard/for-you", headers=_headers(admin_key))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "all_clear"
    assert body["count"] == 0

def test_for_you_admin_gated_and_flag_off_absent(
    tmp_path: Path, admin_key: str
) -> None:
    client = _app(tmp_path)
    assert client.get("/dashboard/for-you").status_code == 401
    assert client.post(
        "/dashboard/for-you/dismiss", json={"dismiss": []}).status_code == 401
    off = _app(tmp_path, enabled=False)
    assert off.get(
        "/dashboard/for-you", headers=_headers(admin_key)).status_code == 404
