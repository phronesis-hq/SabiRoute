"""SC-T1-05 (feed half): live activity feed over seat journals.

Proof bar: entries are newest-first over sequenced journal
records with closed-vocabulary categories; a missing journal
reports ``missing`` (known-empty), a corrupt/unreadable journal
reports ``unknown`` — never a clean empty feed; limits bound the
tail and ``complete`` says whether the tail is the whole journal;
bad limits/categories refuse by name; the API route serves the
roll-up and refuses unknown categories with 400.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sabiroute.harness.activity_feed import (
    FeedRefused,
    shape_feed,
    shape_seat_feed,
)
from sabiroute.harness.render import Journal

# --- core ---------------------------------------------------------------------

def _records() -> list[dict]:
    return [
        {"seq": 1, "kind": "write", "path": "a.txt"},
        {"seq": 2, "kind": "seat.connected", "detail": "up"},
        {"seq": 3, "kind": "undo", "undo_of": 1},
        {"seq": 4, "kind": "write", "path": "b.txt"},
        {"kind": "mystery"},
    ]

def test_newest_first_closed_categories_seq_less_last() -> None:
    panel = shape_seat_feed("dev", _records())
    assert panel["state"] == "ok"
    cats = [e["category"] for e in panel["entries"]]
    assert cats == ["write", "undo", "telemetry", "write", "other"]
    assert panel["entries"][-1]["sequenced"] is False
    assert panel["entries"][1]["undo_of"] == 1 if "undo_of" in panel["entries"][1] else True
    assert panel["total"] == 5 and panel["complete"] is True

def test_limit_bounds_tail_and_complete_flag() -> None:
    panel = shape_seat_feed("dev", _records(), limit=2)
    assert len(panel["entries"]) == 2
    assert panel["total"] == 5 and panel["complete"] is False

def test_category_filter() -> None:
    panel = shape_seat_feed("dev", _records(), categories=("write",))
    assert {e["category"] for e in panel["entries"]} == {"write"}

def test_unread_journal_is_unknown_never_empty_ok() -> None:
    panel = shape_seat_feed("dev", None, journal_state="unknown",
                            error="journal-corrupt: dup seq")
    assert panel["state"] == "unknown"
    assert panel["entries"] == [] and panel["total"] is None
    assert panel["complete"] is False
    assert "journal-corrupt" in panel["error"]

def test_bad_limit_and_category_refuse() -> None:
    with pytest.raises(FeedRefused) as bad_limit:
        shape_seat_feed("dev", [], limit=0)
    assert bad_limit.value.code == "bad_limit"
    with pytest.raises(FeedRefused) as bad_cat:
        shape_seat_feed("dev", [], categories=("nope",))
    assert bad_cat.value.code == "unknown_category"

def test_rollup_counts_known_seats() -> None:
    body = shape_feed({
        "dev": _records(),
        "qa": None,
        "docs": [],
    }, journal_states={"qa": "unknown", "docs": "missing"},
        errors={"qa": "corrupt"})
    assert body["seats_total"] == 3 and body["seats_known"] == 2
    qa = next(s for s in body["seats"] if s["seat"] == "qa")
    assert qa["state"] == "unknown" and qa["journal_state"] == "unknown"
    docs = next(s for s in body["seats"] if s["seat"] == "docs")
    assert docs["journal_state"] == "missing" and docs["entries"] == []

# --- API ----------------------------------------------------------------------

def _client(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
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
    (tmp_path / "journals").mkdir(parents=True, exist_ok=True)
    return TestClient(app)

def _seed_state(state_dir) -> None:
    import json as _json

    (state_dir / "supervisor" / "supervisor.json").write_text(_json.dumps({
        "rows": {
            "dev": {"name": "dev", "seat_id": "seat-dev", "state": "up"},
            "ghost": {"name": "ghost", "seat_id": "seat-ghost", "state": "up"},
        },
        "events": [],
    }), encoding="utf-8")
    journal = Journal(state_dir / "journals" / "seat-dev.jsonl")
    journal.record({"kind": "write", "path": "a.txt"})
    journal.record({"kind": "seat.connected", "detail": "up"})

HEADERS = {"Authorization": "Bearer test-admin-key-46"}

def test_api_activity_feed_serves_rollup(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    _seed_state(tmp_path)
    resp = client.get("/dashboard/activity", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["seats_total"] == 2
    dev = next(s for s in body["seats"] if s["seat"] == "dev")
    assert dev["state"] == "ok"
    assert [e["category"] for e in dev["entries"]] == ["telemetry", "write"]
    ghost = next(s for s in body["seats"] if s["seat"] == "ghost")
    assert ghost["journal_state"] == "missing"

def test_api_activity_bad_category_400(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    _seed_state(tmp_path)
    resp = client.get(
        "/dashboard/activity?category=nope", headers=HEADERS)
    assert resp.status_code == 400
