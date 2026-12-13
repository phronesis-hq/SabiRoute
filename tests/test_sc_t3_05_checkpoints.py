"""SC-T3-05 (checkpoints slice): execution checkpoints + idempotent ops.

Proof bar: an operation recorded in the journal is provably
applied (op_id -> seq); a resumed seat refuses to double-apply
it (``already_applied`` naming the seq); duplicates are named
with all their seqs; unsequenced op records count as unknown
position, never invented; recording the same checkpoint twice
refuses instead of appending a copy. The API serves per-seat
indexes read-only with unknown journals rendered honestly.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from fastapi.testclient import TestClient
from fs008_support import make_harness

from sabiroute.harness.checkpoints import (
    CheckpointRefused,
    plan_apply,
    plan_checkpoint,
    record_checkpoint,
    scan_operations,
)


def _now():
    from datetime import datetime

    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

def _journal() -> list[dict]:
    return [
        {"seq": 1, "kind": "write", "op_id": "op-build"},
        {"seq": 2, "kind": "write", "op_id": "op-test"},
        {"seq": 3, "kind": "write", "op_id": "op-build"},
        {"kind": "write", "op_id": "op-mystery"},
        {"seq": 4, "kind": "read"},
    ]

def test_scan_indexes_applied_duplicates_and_unsequenced() -> None:
    index = scan_operations(_journal())
    assert index["applied"] == {"op-build": 3, "op-test": 2}
    assert index["duplicates"] == {"op-build": [1, 3]}
    assert index["unsequenced"] == 1
    assert index["operations"] == 2

def test_plan_apply_skips_applied_and_applies_fresh() -> None:
    index = scan_operations(_journal())
    skip = plan_apply("op-build", index)
    assert skip["action"] == "skip"
    assert skip["seq"] == 3
    fresh = plan_apply("op-deploy", index)
    assert fresh["action"] == "apply"
    assert fresh["seq"] is None

def test_bad_op_id_and_bad_seq_refused() -> None:
    with pytest.raises(CheckpointRefused) as bad_op:
        plan_apply("has space", scan_operations([]))
    assert bad_op.value.code == "bad_op_id"
    with pytest.raises(CheckpointRefused) as bad_seq:
        plan_checkpoint(seat="dev", mission_id="m1", task_id="t1",
                        op_id="op-1", seq=0)
    assert bad_seq.value.code == "bad_seq"

def test_checkpoint_binds_digest_and_seq() -> None:
    checkpoint = plan_checkpoint(
        seat="dev", mission_id="m1", task_id="t1", op_id="op-build",
        seq=3, payload={"files": 2})
    assert checkpoint["seq"] == 3
    assert checkpoint["payload_digest"]
    assert checkpoint["checkpoint_id"]

def test_record_checkpoint_idempotent(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    checkpoint = plan_checkpoint(
        seat="dev", mission_id="m1", task_id="t1", op_id="op-build", seq=3)
    recorded = record_checkpoint(store, checkpoint, clock=lambda: _now())
    assert recorded["recorded_at"]
    with pytest.raises(CheckpointRefused) as refused:
        record_checkpoint(store, checkpoint, clock=lambda: _now())
    assert refused.value.code == "already_applied"

# --- API ----------------------------------------------------------------------

def _client(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config

    from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-53")
    config = make_config().model_copy(update={
        "harness_plane": HarnessPlaneSettings(enabled=True),
        "seat_dashboard": SeatDashboardSettings(enabled=True),
    })
    app = create_app(state=build_gateway_state(
        config=config, client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore()))
    app.state.seat_state_dir = tmp_path
    return TestClient(app)

HEADERS = {"Authorization": "Bearer test-admin-key-53"}

def test_api_checkpoints_indexes_and_unknown(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(_json.dumps({
        "rows": {
            "dev": {"name": "dev", "seat_id": "seat-dev", "state": "up"},
            "qa": {"name": "qa", "seat_id": "seat-qa", "state": "up"},
        },
        "events": [],
    }), encoding="utf-8")
    (tmp_path / "journals").mkdir(parents=True, exist_ok=True)
    (tmp_path / "journals" / "seat-dev.jsonl").write_text(
        "\n".join(_json.dumps(r) for r in _journal()) + "\n", encoding="utf-8")
    # qa has no journal file -> unknown, never an empty index claim.
    resp = client.get("/dashboard/checkpoints", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "ok"
    by_seat = {s["seat"]: s for s in body["seats"]}
    assert by_seat["dev"]["state"] == "ok"
    assert by_seat["dev"]["applied"] == {"op-build": 3, "op-test": 2}
    assert by_seat["dev"]["duplicates"] == {"op-build": [1, 3]}
    assert by_seat["qa"]["state"] == "unknown"
