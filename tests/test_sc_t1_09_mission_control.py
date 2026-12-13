"""SC-T1-09: Mission Control — one owner page over every team.

Proof bar: the aggregate matches `ps` (roster parity clean when
rows agree, per-seat drift named when they don't), shows per-team
counts across projects, carries whole-host mission/lease totals,
and keeps the freshness discipline (as_of/stale; unknown is
unknown, never empty or zero). Read-only: mutating verbs 405/404
like the rest of the seat dashboard.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.harness.mission_control import aggregate, roster_parity, team_rollups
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
        "seat_id": f"seat-{name}",
        "manifest_id": "opencode",
        "virtual_model": "sabiroute-coding",
        "permission_profile": "ask",
        "started_at": "2026-12-10T10:00:00+00:00",
        "restart_count": 0,
        "isolation_declared": "none",
        "budget_usd": "5.00",
        "watchdog_revivals": 0,
    }


def _seed(tmp_path: Path) -> Path:
    sup = tmp_path / "supervisor"
    sup.mkdir(parents=True, exist_ok=True)
    path = sup / "supervisor.json"
    path.write_text(
        json.dumps(
            {
                "rows": {
                    "lead": _row("lead"),
                    "impl": _row("impl"),
                    "qa": _row("qa", project="atlas-team", status="needs_manual_intervention"),
                },
                "events": [],
                "missions": {
                    "m1": {
                        "id": "m1",
                        "tasks": {
                            "t1": {"id": "t1", "status": "completed", "seat": "impl"},
                            "t2": {"id": "t2", "status": "running", "seat": "lead"},
                        },
                    }
                },
                "leases": {
                    "l1": {"lease_id": "l1", "holder": "lead",
                           "expires_at": "2999-01-01T00:00:00+00:00"},
                    "l2": {"lease_id": "l2", "holder": "impl",
                           "expires_at": "2000-01-01T00:00:00+00:00",
                           "released_at": "2026-12-10T11:00:00+00:00"},
                },
            }
        ),
        encoding="utf-8",
    )
    return path


# --- core --------------------------------------------------------------------


def test_team_rollups_group_by_project() -> None:
    views = [
        {"name": "lead", "project": "demo", "state": "running", "attention": False},
        {"name": "impl", "project": "demo", "state": "running", "attention": False},
        {"name": "qa", "project": "atlas-team", "state": "failed", "attention": True},
    ]
    roll = team_rollups(views)
    projects = {t["project"]: t for t in roll["teams"]}
    assert projects["demo"]["count"]["total"] == 2
    assert projects["atlas-team"]["count"]["needs_you"] == 1
    assert roll["totals"]["seats"]["total"] == 3


def test_roster_parity_clean_and_drift_named() -> None:
    views = [
        {"name": "lead", "state": "running"},
        {"name": "impl", "state": "running"},
    ]
    ps = [{"name": "lead", "status": "up"}, {"name": "impl", "status": "up"}]
    assert roster_parity(views, ps) == {"clean": True, "drifts": []}

    drifted = roster_parity(views, [{"name": "lead", "status": "down"},
                                    {"name": "qa", "status": "up"}])
    assert drifted["clean"] is False
    text = "\n".join(drifted["drifts"])
    assert "lead" in text and "state differs" in text
    assert "impl" in text and "not in ps" in text
    assert "qa" in text and "not in dashboard roster" in text


def test_aggregate_mission_and_lease_totals() -> None:
    body = aggregate(
        [{"name": "lead", "project": "demo", "state": "running", "attention": False}],
        ps_rows=[{"name": "lead", "status": "up"}],
        missions={"m1": {"id": "m1", "tasks": {
            "t1": {"id": "t1", "status": "running"},
            "t2": {"id": "t2", "status": "completed"},
        }}},
        leases={
            "l1": {"lease_id": "l1", "expires_at": "2999-01-01T00:00:00+00:00"},
            "l2": {"lease_id": "l2", "expires_at": "2000-01-01T00:00:00+00:00"},
        },
        now_iso="2026-12-12T12:00:00+00:00",
    )
    assert body["totals"]["missions"] == {"total": 2, "active": 1,
                                           "by_status": {"completed": 1, "running": 1}}
    assert body["totals"]["leases"]["live"] == 1
    assert body["credit_ledger"]["state"] == "unknown"
    assert body["ps_parity"]["clean"] is True


# --- route -------------------------------------------------------------------


def test_mission_control_route_aggregates_everything(
    tmp_path: Path, admin_key: str
) -> None:
    _seed(tmp_path)
    client = _app(tmp_path)
    resp = client.get("/dashboard/mission-control", headers=_headers(admin_key))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "known"
    assert "as_of" in body and "stale" in body
    projects = {t["project"]: t for t in body["teams"]}
    assert projects["demo"]["count"]["total"] == 2
    assert projects["atlas-team"]["count"]["total"] == 1
    assert projects["atlas-team"]["count"]["needs_you"] == 1
    assert body["totals"]["seats"]["total"] == 3
    assert body["totals"]["missions"]["active"] == 1
    assert body["totals"]["leases"]["live"] == 1
    assert body["ps_parity"]["clean"] is True
    # no ledger injected: honest unknown, never a fabricated zero
    assert body["credit_ledger"]["state"] == "unknown"
    assert body["credit_ledger"]["spend_micro_usd"] is None


def test_mission_control_empty_state_is_honest(
    tmp_path: Path, admin_key: str
) -> None:
    client = _app(tmp_path)
    resp = client.get("/dashboard/mission-control", headers=_headers(admin_key))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # No state file at all is an empty team (same as /dashboard/seats),
    # not unknown — and parity is trivially clean on an empty roster.
    assert body["state"] == "known"
    assert body["teams"] == []
    assert body["totals"]["seats"]["total"] == 0
    assert body["ps_parity"]["clean"] is True
    assert body["credit_ledger"]["state"] == "unknown"


def test_mission_control_read_only_and_admin_gated(
    tmp_path: Path, admin_key: str
) -> None:
    _seed(tmp_path)
    client = _app(tmp_path)
    assert client.get("/dashboard/mission-control").status_code in (401, 403)
    resp = client.post(
        "/dashboard/mission-control", headers=_headers(admin_key), json={}
    )
    assert resp.status_code in (404, 405)


def test_mission_control_flag_off_absent(tmp_path: Path, admin_key: str) -> None:
    client = _app(tmp_path, enabled=False)
    resp = client.get("/dashboard/mission-control", headers=_headers(admin_key))
    assert resp.status_code == 404


class _FakeLedger:
    def tenants(self) -> list[str]:
        return ["seat:seat-lead", "seat:seat-impl"]

    def entries(self, tenant: str) -> list[object]:
        return [object()] if tenant.endswith("lead") else []

    def balance_micro_usd(self, tenant: str) -> int:
        return -250_000 if tenant.endswith("lead") else 10_000


def test_mission_control_joins_credit_ledger(
    tmp_path: Path, admin_key: str
) -> None:
    _seed(tmp_path)
    client = _app(tmp_path)
    client.app.state.seat_credit_ledger = _FakeLedger()  # type: ignore[attr-defined]
    resp = client.get("/dashboard/mission-control", headers=_headers(admin_key))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["credit_ledger"]["state"] == "known"
    assert body["credit_ledger"]["spend_micro_usd"] == 250_000
    assert body["credit_ledger"]["entry_count"] == 1
