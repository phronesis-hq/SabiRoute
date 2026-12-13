"""SC-T6-04 (seat-protocol slice): permission-request queue.

Proof bar: a seat raises a typed pending request; the owner answers
on the row (allow-once/allow-session/deny); every request/answer is
ledgered; TTL is fail-closed (expired rows never grant); the For You
digest reads pending rows live from the same queue.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from fs008_support import Harness, make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.harness.approvals import (
    ApprovalRefused,
    expire_stale,
    plan_answer,
    plan_request,
)
from sabiroute.main import create_app
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

@pytest.fixture()
def admin_key(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-46")
    return "test-admin-key-46"

def _headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}

# --- core ---------------------------------------------------------------------

def test_request_stamps_pending_with_fail_closed_expiry() -> None:
    row = plan_request(seat="dev", project="demo", action="push to main", now=NOW)
    assert row.status == "pending"
    assert row.request_id
    assert row.expires_at > row.requested_at
    with pytest.raises(ApprovalRefused) as missing:
        plan_request(seat="", project="demo", action="x", now=NOW)
    assert missing.value.code == "usage"

def test_answer_vocabulary_and_terminal_rows() -> None:
    row = plan_request(seat="dev", project="demo", action="push", now=NOW)
    decided = plan_answer(row, "allow-once", now=NOW + timedelta(seconds=5))
    assert decided.status == "allow-once"
    assert decided.answer == "allow-once"
    assert decided.answered_by == "owner"
    with pytest.raises(ApprovalRefused) as bad:
        plan_answer(row, "allow-forever", now=NOW)
    assert bad.value.code == "unknown_answer"
    with pytest.raises(ApprovalRefused) as again:
        plan_answer(decided, "deny", now=NOW)
    assert again.value.code == "already_answered"

def test_expired_rows_never_grant_and_sweep_closes() -> None:
    row = plan_request(
        seat="dev", project="demo", action="push", ttl_s=60, now=NOW)
    late = NOW + timedelta(seconds=120)
    with pytest.raises(ApprovalRefused) as expired:
        plan_answer(row, "allow-once", now=late)
    assert expired.value.code == "request_expired"
    rows, expired_ids = expire_stale([row.as_dict()], now=late)
    assert expired_ids == [row.request_id]
    assert rows[0]["status"] == "expired"

# --- CLI ----------------------------------------------------------------------

def _cli(h: Harness, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon)

def _run(h: Harness, tmp_path: Path, argv: list[str]) -> tuple[int, dict, list[str]]:
    lines: list[str] = []
    code = run_supervisor_verb(argv, _cli(h, tmp_path, lines))
    payload = json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {}
    return code, payload, lines

def test_cli_request_answer_list_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    code, row, _lines = _run(h, tmp_path, [
        "approve", "request", "dev", "push to main", "--json"])
    assert code == 0, row
    assert row["status"] == "pending"
    assert row["seat"] == "dev"

    code, payload, _lines = _run(h, tmp_path, ["approve", "list", "--json"])
    assert code == 0
    assert [r["request_id"] for r in payload["pending"]] == [row["request_id"]]

    code, answered, _lines = _run(h, tmp_path, [
        "approve", "answer", row["request_id"], "allow-session", "--json"])
    assert code == 0, answered
    assert answered["status"] == "allow-session"

    code, payload, _lines = _run(h, tmp_path, ["approve", "list", "--json"])
    assert payload["pending"] == []

    with h.daemon.store.transaction() as payload_store:
        kinds = [e["kind"] for e in payload_store.get("mission_events") or []]
    assert "approval.requested" in kinds
    assert "approval.answered" in kinds

def test_cli_answer_refusals_name_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    code, _row, lines = _run(h, tmp_path, [
        "approve", "answer", "nope", "deny"])
    assert code == 2
    assert lines[-1].startswith("request_not_found:")

    code, row, _lines = _run(h, tmp_path, ["approve", "request", "dev", "push", "--json"])
    assert code == 0
    code, _payload, lines = _run(h, tmp_path, [
        "approve", "answer", row["request_id"], "allow-forever"])
    assert code == 2
    assert lines[-1].startswith("unknown_answer:")

# --- API + digest integration -------------------------------------------------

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

def _write_state(tmp_path: Path, rows: dict, queue: list) -> Path:
    path = tmp_path / "supervisor" / "supervisor.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "rows": rows, "pending_approvals": queue, "missions": {},
    }), encoding="utf-8")
    return path

def test_api_answer_and_digest_integration(
    tmp_path: Path, admin_key: str
) -> None:
    pending = plan_request(
        seat="dev", project="demo", action="push to main",
        ttl_s=30 * 86400, now=NOW).as_dict()
    _write_state(tmp_path, {"dev": {
        "name": "dev", "project": "demo", "status": "blocked",
        "seat_id": "s-dev",
    }}, [pending])
    client = _app(tmp_path)
    resp = client.get("/dashboard/for-you", headers=_headers(admin_key))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["categories"]["pending_approval"]["count"] == 1

    resp = client.post(
        f"/dashboard/approvals/{pending['request_id']}/answer",
        headers=_headers(admin_key), json={"answer": "deny"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "deny"

    resp = client.get("/dashboard/for-you", headers=_headers(admin_key))
    body = resp.json()
    assert body["categories"]["pending_approval"]["count"] == 0

    resp = client.post(
        f"/dashboard/approvals/{pending['request_id']}/answer",
        headers=_headers(admin_key), json={"answer": "allow-once"})
    assert resp.status_code == 409  # already_answered, fail-closed

    resp = client.post(
        "/dashboard/approvals/ghost/answer",
        headers=_headers(admin_key), json={"answer": "deny"})
    assert resp.status_code == 404

def test_api_answer_gated_and_flag_off_absent(
    tmp_path: Path, admin_key: str
) -> None:
    pending = plan_request(seat="dev", project="demo", action="x", now=NOW).as_dict()
    _write_state(tmp_path, {}, [pending])
    client = _app(tmp_path)
    assert client.post(
        f"/dashboard/approvals/{pending['request_id']}/answer",
        json={"answer": "deny"}).status_code == 401
    off = _app(tmp_path, enabled=False)
    assert off.post(
        f"/dashboard/approvals/{pending['request_id']}/answer",
        headers=_headers(admin_key), json={"answer": "deny"}).status_code == 404
