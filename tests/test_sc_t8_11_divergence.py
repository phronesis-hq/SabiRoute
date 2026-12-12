"""SC-T8-11: model-divergence detection (claimed vs gateway-observed).

Proof bar: a seat *claims* model X (row virtual_model); gateway logs
prove what actually ran (requested_model/deployment per request,
joined to the seat's samples by request id). Deliberate mismatch is
flagged divergent with both values; matching seats stay silent-ish
(state matching); no evidence is honest unknown, never matching.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.harness.seat_dashboard_view import (
    model_divergence,
    observed_models_for_seat,
)
from sabiroute.main import create_app


def test_matching_models_are_matching() -> None:
    result = model_divergence("sabiroute-coding", ["sabiroute-coding"])
    assert result["state"] == "matching"
    assert result["divergent"] is False  # type: ignore[comparison-overlap]

def test_mismatched_model_is_divergent_with_both_values() -> None:
    result = model_divergence("sabiroute-coding", ["gpt-4o-mini"])
    assert result["state"] == "divergent"
    assert result["divergent"] is True
    assert result["claimed_model"] == "sabiroute-coding"
    assert result["observed_models"] == ["gpt-4o-mini"]

def test_any_foreign_model_among_many_is_divergent() -> None:
    result = model_divergence(
        "sabiroute-coding", ["sabiroute-coding", "sabiroute-coding", "claude-x"]
    )
    assert result["divergent"] is True

def test_missing_evidence_is_unknown_never_matching() -> None:
    assert model_divergence("sabiroute-coding", None)["state"] == "unknown"
    assert model_divergence("sabiroute-coding", None)["divergent"] is None
    assert model_divergence(None, ["x"])["state"] == "unknown"
    assert model_divergence("", ["x"])["state"] == "unknown"

class _Sample:
    def __init__(self, request_id: str) -> None:
        self.request_id = request_id

def test_join_observed_models_by_request_id() -> None:
    samples = [_Sample("r1"), _Sample("r2"), _Sample("r-missing")]
    entries = [
        {"request_id": "r1", "requested_model": "sabiroute-coding", "deployment": "d1"},
        {"request_id": "r2", "requested_model": None, "deployment": "dep-x"},
    ]
    observed = observed_models_for_seat(samples, entries)
    assert observed == ["sabiroute-coding", "dep-x"]

def test_join_missing_side_is_none() -> None:
    assert observed_models_for_seat([_Sample("r1")], None) is None
    assert observed_models_for_seat([], [{"request_id": "r1"}]) is None
    miss = observed_models_for_seat(
        [_Sample("r9")], [{"request_id": "r1", "requested_model": "m"}]
    )
    assert miss is None

@pytest.fixture()
def admin_key(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-t811")
    return "test-admin-key-t811"

class _FakeLog:
    def snapshot(self) -> list[dict[str, Any]]:
        return [
            {"request_id": "r1", "requested_model": "gpt-actual", "deployment": "d"},
        ]

def _app_with_state(tmp_path: Path) -> TestClient:
    config = make_config().model_copy(
        update={
            "harness_plane": HarnessPlaneSettings(enabled=True),
            "seat_dashboard": SeatDashboardSettings(enabled=True),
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

def _seed(tmp_path: Path) -> None:
    sup = tmp_path / "supervisor"
    sup.mkdir(parents=True, exist_ok=True)
    (sup / "supervisor.json").write_text(
        json.dumps({"rows": {"dev": {
            "name": "dev", "status": "up", "manifest_id": "opencode",
            "virtual_model": "sabiroute-coding", "permission_profile": "ask",
            "pid": 4242, "seat_id": "seat-1", "seat_home": "/tmp/home",
            "started_at": "2026-12-10T10:00:00+00:00", "restart_count": 0,
            "isolation_declared": "none", "budget_usd": "5.00",
        }}, "events": []}),
        encoding="utf-8",
    )
    tele = tmp_path / "telemetry"
    tele.mkdir(parents=True, exist_ok=True)
    (tele / "telemetry-samples.jsonl").write_text(
        json.dumps({"kind": "sample", "value": {
            "seat_id": "seat-1", "request_id": "r1",
            "at": datetime(2026, 12, 10, 10, 5, tzinfo=UTC).isoformat(),
            "prompt_tokens": 10, "completion_tokens": 5,
        }}) + "\n",
        encoding="utf-8",
    )

def test_dashboard_detail_flags_divergence(tmp_path: Path, admin_key: str) -> None:
    _seed(tmp_path)
    client = _app_with_state(tmp_path)
    client.app.state.seat_request_log = _FakeLog()  # type: ignore[attr-defined]
    resp = client.get(
        "/dashboard/seats/dev", headers={"Authorization": f"Bearer {admin_key}"}
    )
    assert resp.status_code == 200
    div = resp.json()["model_divergence"]
    assert div["state"] == "divergent"
    assert div["claimed_model"] == "sabiroute-coding"
    assert div["observed_models"] == ["gpt-actual"]

def test_dashboard_detail_unknown_without_log(tmp_path: Path, admin_key: str) -> None:
    _seed(tmp_path)
    client = _app_with_state(tmp_path)
    resp = client.get(
        "/dashboard/seats/dev", headers={"Authorization": f"Bearer {admin_key}"}
    )
    assert resp.status_code == 200
    assert resp.json()["model_divergence"]["state"] == "unknown"

def test_list_row_carries_unknown_divergence(tmp_path: Path, admin_key: str) -> None:
    _seed(tmp_path)
    client = _app_with_state(tmp_path)
    resp = client.get(
        "/dashboard/seats", headers={"Authorization": f"Bearer {admin_key}"}
    )
    assert resp.status_code == 200
    seat = resp.json()["seats"][0]
    assert seat["model_divergence"]["state"] == "unknown"
    assert seat["model_divergence"]["claimed_model"] == "sabiroute-coding"
