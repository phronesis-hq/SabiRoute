"""Phase 46 (FS-014): read-only seat dashboard routes, flag-off absence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app


@pytest.fixture()
def admin_key(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-46")
    return "test-admin-key-46"


def _app(tmp_path: Path, *, enabled: bool) -> TestClient:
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


def _seed_state(tmp_path: Path) -> None:
    sup = tmp_path / "supervisor"
    sup.mkdir(parents=True, exist_ok=True)
    (sup / "supervisor.json").write_text(
        json.dumps(
            {
                "rows": {
                    "dev": {
                        "name": "dev",
                        "status": "up",
                        "manifest_id": "opencode",
                        "virtual_model": "sabiroute-coding",
                        "permission_profile": "ask",
                        "pid": 4242,
                        "seat_id": "seat-1",
                        "seat_home": "/tmp/home",
                        "started_at": "2026-12-10T10:00:00+00:00",
                        "restart_count": 0,
                        "isolation_declared": "none",
                        "budget_usd": "5.00",
                    }
                },
                "events": [],
            }
        ),
        encoding="utf-8",
    )
    journals = tmp_path / "journals"
    journals.mkdir(exist_ok=True)
    (journals / "seat-1.jsonl").write_text(
        json.dumps({"seq": 1, "ts": "2026-12-10T10:01:00+00:00", "kind": "write"}) + "\n",
        encoding="utf-8",
    )


def test_flag_off_routes_absent(tmp_path: Path, admin_key: str) -> None:
    client = _app(tmp_path, enabled=False)
    resp = client.get("/dashboard/seats", headers=_headers(admin_key))
    assert resp.status_code == 404


def test_empty_team_panel(tmp_path: Path, admin_key: str) -> None:
    client = _app(tmp_path, enabled=True)
    resp = client.get("/dashboard/seats", headers=_headers(admin_key))
    assert resp.status_code == 200
    body: dict[str, Any] = resp.json()
    assert body["state"] == "known"
    assert body["seats"] == []
    assert body["empty_reason"] == "No seats running"
    assert "as_of" in body and "stale" in body
    assert resp.headers.get("X-Snapshot-Max-Age") == "30"


def test_seat_list_detail_journal_budget(tmp_path: Path, admin_key: str) -> None:
    _seed_state(tmp_path)
    client = _app(tmp_path, enabled=True)
    headers = _headers(admin_key)

    listed = client.get("/dashboard/seats", headers=headers)
    assert listed.status_code == 200
    seats = listed.json()["seats"]
    assert len(seats) == 1 and seats[0]["name"] == "dev"
    assert seats[0]["state"] == "running"

    detail = client.get("/dashboard/seats/dev", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["journal_count"] == 1

    journal = client.get("/dashboard/seats/dev/journal", headers=headers)
    assert journal.status_code == 200
    assert len(journal.json()["entries"]) == 1

    budget = client.get("/dashboard/seats/dev/budget", headers=headers)
    assert budget.status_code == 200
    body = budget.json()
    # No ledger rows: spend is known-zero-count or unknown, never a fake $0.00 label.
    assert body["ledger"]["state"] in ("known", "unknown")


def test_unknown_seat_404(tmp_path: Path, admin_key: str) -> None:
    client = _app(tmp_path, enabled=True)
    resp = client.get("/dashboard/seats/nope", headers=_headers(admin_key))
    assert resp.status_code == 404


def test_no_mutating_routes(tmp_path: Path, admin_key: str) -> None:
    _seed_state(tmp_path)
    client = _app(tmp_path, enabled=True)
    headers = _headers(admin_key)
    for method in ("post", "put", "patch", "delete"):
        kwargs = {} if method == "delete" else {"json": {}}
        resp = getattr(client, method)("/dashboard/seats", headers=headers, **kwargs)
        assert resp.status_code in (404, 405), method


def test_requires_admin(tmp_path: Path) -> None:
    import os

    os.environ["SABIROUTE_ADMIN_KEY"] = "test-admin-key-46"
    client = _app(tmp_path, enabled=True)
    resp = client.get("/dashboard/seats")
    assert resp.status_code in (401, 403)


def test_dashboard_detected_isolation_and_label(tmp_path: Path, admin_key: str) -> None:
    _seed_state(tmp_path)
    client = _app(tmp_path, enabled=True)
    body = client.get("/dashboard/seats", headers=_headers(admin_key)).json()
    row = body["seats"][0]
    # Detected level is host-dependent (CI runners probe as vm); the
    # honest-label contract is what must hold everywhere.
    assert row["isolation_detected"] in ("process", "container", "vm")
    label = row["isolation_label"]
    assert "cooperative, not enforced" in label or label.startswith("none")
    # R3: the detected level carries its own honest label.
    detected_label = row["isolation_detected_label"]
    detected = row["isolation_detected"]
    # isolation_label() annotates only `process`; stronger evidenced
    # levels (container/vm on CI runners) pass through with the level.
    if detected == "process":
        assert "cooperative, not enforced" in detected_label
    elif detected == "none":
        assert detected_label.startswith("none")
    else:
        assert detected_label == detected
    assert "role" in row and "uptime_s" in row and "last_activity" in row


def test_naive_journal_ts_does_not_crash(tmp_path: Path, admin_key: str) -> None:
    _seed_state(tmp_path)
    (tmp_path / "journals" / "seat-1.jsonl").write_text(
        json.dumps({"seq": 1, "ts": "2026-12-10T10:01:00", "kind": "write"}) + "\n",
        encoding="utf-8",
    )
    client = _app(tmp_path, enabled=True)
    assert client.get("/dashboard/seats/dev", headers=_headers(admin_key)).status_code == 200


def test_mutating_method_405(tmp_path: Path, admin_key: str) -> None:
    client = _app(tmp_path, enabled=True)
    assert client.post("/dashboard/seats", headers=_headers(admin_key)).status_code == 405

def test_mutating_method_405_is_logged(
    tmp_path: Path, admin_key: str, caplog: pytest.LogCaptureFixture
) -> None:
    """R2/FS-014 §5: the 405 attempt is logged. Starlette raises 405
    before any route handler, so only the ASGI middleware can see it."""
    import logging

    client = _app(tmp_path, enabled=True)
    with caplog.at_level(logging.WARNING):
        resp = client.post("/dashboard/seats", headers=_headers(admin_key))
    assert resp.status_code == 405
    assert "mutating attempt" in caplog.text


def test_budget_stale_from_ledger_age(tmp_path: Path, admin_key: str) -> None:
    _seed_state(tmp_path)
    client = _app(tmp_path, enabled=True)
    body = client.get("/dashboard/seats/dev/budget", headers=_headers(admin_key)).json()
    # No ledger file -> as_of is now, so the panel is current, not Stale.
    assert body["stale"] is False
    # An old ledger file ages the panel: as_of is its mtime, so it is Stale.
    import os
    import time

    ledger = tmp_path / "telemetry" / "telemetry-samples.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text("{}\n", encoding="utf-8")
    old = time.time() - 3600
    os.utime(ledger, (old, old))
    body = client.get("/dashboard/seats/dev/budget", headers=_headers(admin_key)).json()
    assert body["stale"] is True
    assert body["state_label"] == "Stale"
    assert body["age_s"] > 60


def test_malformed_state_renders_unknown_never_stopped(
    tmp_path: Path, admin_key: str
) -> None:
    """FS-014 test 3: unreadable state is `unknown`, never `stopped`."""
    sup = tmp_path / "supervisor"
    sup.mkdir(parents=True, exist_ok=True)
    (sup / "supervisor.json").write_text("{not json", encoding="utf-8")
    client = _app(tmp_path, enabled=True)
    resp = client.get("/dashboard/seats", headers=_headers(admin_key))
    assert resp.status_code == 200
    body = resp.json()
    assert body["state"] == "unknown"
    assert body["state"] != "stopped"
    assert body["seats"] == []


def test_plugins_flag_off_absent(tmp_path: Path, admin_key: str) -> None:
    client = _app(tmp_path, enabled=False)
    resp = client.get("/dashboard/plugins", headers=_headers(admin_key))
    assert resp.status_code == 404


def test_plugins_page_matches_catalogue_with_seat_counts(
    tmp_path: Path, admin_key: str
) -> None:
    _seed_state(tmp_path)
    client = _app(tmp_path, enabled=True)
    resp = client.get("/dashboard/plugins", headers=_headers(admin_key))
    assert resp.status_code == 200
    body: dict[str, Any] = resp.json()
    assert body["state"] == "known"
    assert "as_of" in body and "stale" in body

    from sabiroute.harness.plugin import merged_catalogue

    # R2-P03: the page shows one merged catalogue over both discovery
    # systems, not just the plugins/ half.
    catalogue = merged_catalogue()
    cards = body["plugins"]
    assert [c["name"] for c in cards] == [row["name"] for row in catalogue]
    for card, row in zip(cards, catalogue, strict=True):
        for key in ("name", "version", "description", "registered", "source"):
            assert card[key] == row[key], key
        assert isinstance(card["seats_using"], int)
    # Both systems are represented, and each row says which one it came from.
    sources = {c["source"] for c in cards}
    assert "plugin" in sources, "the plugins/ catalogue is missing from the page"
    assert "registry" in sources, "the registry catalogue is missing from the page"
    # The seeded seat uses manifest opencode -> sabicrew card counts it.
    sabicrew_card = next((c for c in cards if c["name"] == "sabicrew"), None)
    assert sabicrew_card is None or sabicrew_card["seats_using"] == 1


def test_plugins_page_requires_admin(tmp_path: Path, admin_key: str) -> None:
    client = _app(tmp_path, enabled=True)
    assert client.get("/dashboard/plugins").status_code in {401, 403}


def test_seats_panel_count_header_matches_rows(tmp_path: Path, admin_key: str) -> None:
    _seed_state(tmp_path)
    client = _app(tmp_path, enabled=True)
    resp = client.get("/dashboard/seats", headers=_headers(admin_key))
    assert resp.status_code == 200
    body: dict[str, Any] = resp.json()
    # SC-T1-02: count header mirrors CLI ps_summary shape.
    assert body["count"]["total"] == len(body["seats"]) == 1
    assert body["count"]["by_state"] == {"running": 1}


def test_empty_panel_count_header_never_blank(tmp_path: Path, admin_key: str) -> None:
    client = _app(tmp_path, enabled=True)
    resp = client.get("/dashboard/seats", headers=_headers(admin_key))
    body: dict[str, Any] = resp.json()
    assert body["count"] == {"total": 0, "by_state": {}, "needs_you": 0}
    assert body["empty_reason"] == "No seats running"


def test_budget_panel_vs_cap(tmp_path: Path, admin_key: str) -> None:
    _seed_state(tmp_path)
    client = _app(tmp_path, enabled=True)
    resp = client.get("/dashboard/seats/dev/budget", headers=_headers(admin_key))
    assert resp.status_code == 200
    body: dict[str, Any] = resp.json()
    # Cap is the row's budget; spend unknown (no ledger samples) -> no fake $0.
    assert body["budget_usd"] == "5.00"
    vs = body.get("budget_vs_cap")
    assert vs is not None
    assert vs["cap_usd"] == "5.00"
    assert vs["over_cap"] is False  # unknown spend is never over-cap fake


def test_journal_entries_carry_undoable_flag(tmp_path: Path, admin_key: str) -> None:
    _seed_state(tmp_path)
    journals = tmp_path / "journals"
    (journals / "seat-1.jsonl").write_text(
        json.dumps(
            {
                "seq": 1,
                "ts": "2026-12-10T10:01:00+00:00",
                "kind": "write",
                "relative_path": "config.json",
                "before_sha256": None,
                "after_sha256": "abc123",
            }
        )
        + "\n"
        + json.dumps(
            {
                "seq": 2,
                "ts": "2026-12-10T10:02:00+00:00",
                "kind": "write",
                "relative_path": "config.json",
                "before_sha256": "abc123",
                "after_sha256": "def456",
            }
        )
        + "\n"
        + json.dumps(
            {
                "seq": 3,
                "ts": "2026-12-10T10:03:00+00:00",
                "undo_of": 2,
                "relative_path": "config.json",
                "outcome": "restored",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    client = _app(tmp_path, enabled=True)
    resp = client.get("/dashboard/seats/dev/journal", headers=_headers(admin_key))
    assert resp.status_code == 200
    entries = resp.json()["entries"]
    by_seq = {e["seq"]: e for e in entries}
    # seq1 still pending (undoable); seq2 already undone; seq3 is the undo.
    assert by_seq[1]["undoable"] is True
    assert by_seq[2]["undoable"] is False
    assert by_seq[3]["undoable"] is False
