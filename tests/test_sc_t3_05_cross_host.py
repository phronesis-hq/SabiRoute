"""SC-T3-05 (cross-host slice): continuity bundle export/import.

Proof bar: one interrupted seat's continuity (missions, tasks,
live leases, ledger tail, journal tail, checkpoint index)
exports as a checksummed bundle and imports onto a fresh host
replaying missions/tasks verbatim, issuing fresh leases to the
destination holder, and ledgering ``bundle.imported`` +
``task.recovered`` naming the digest. Fencing is fail-closed:
tampered bundles refuse ``bundle_corrupt``, malformed refuse
``bundle_malformed``, mission collisions refuse
``bundle_conflict``, live foreign leases refuse
``lease_held`` — all before any write. Terminal task statuses
are preserved, never resurrected; tasks are never auto-started.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime

import pytest
from fs008_support import make_harness

from sabiroute.harness.leases import LeaseStore
from sabiroute.harness.missions import MissionRefused, MissionStore
from sabiroute.harness.recovery import (
    export_continuity_bundle,
    import_continuity_bundle,
    verify_bundle,
)


def _now():
    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

def _clock():
    return lambda: _now()

def _source(tmp_path):
    harness = make_harness(tmp_path / "src")
    store = harness.daemon.store
    clock = _clock()
    missions = MissionStore(store)
    missions.create_mission("m1", "objective", clock=clock)
    missions.add_task("m1", "t1", "do work", seat="dev", clock=clock)
    missions.transition("m1", "t1", "assigned", seat="dev", clock=clock)
    missions.transition("m1", "t1", "running", clock=clock)
    missions.transition("m1", "t1", "paused", clock=clock)
    missions.add_task("m1", "t2", "done bit", seat="dev", clock=clock)
    missions.transition("m1", "t2", "assigned", seat="dev", clock=clock)
    missions.transition("m1", "t2", "running", clock=clock)
    LeaseStore(store).acquire("m1", "t1", "dev", clock=clock)
    return store

def _export(store, journal=None):
    with store.transaction() as payload:
        return export_continuity_bundle(
            payload, "dev",
            journal_records=journal
            or [{"seq": 1, "op_id": "op-1", "kind": "write"},
                {"seq": 2, "op_id": "op-1", "kind": "write"}],
            exported_at=_now().isoformat())

def _dest(tmp_path):
    harness = make_harness(tmp_path / "dst")
    return harness.daemon.store

def test_roundtrip_replays_and_issues_fresh_lease(tmp_path) -> None:
    bundle = _export(_source(tmp_path))
    assert verify_bundle(bundle)["seat"] == "dev"
    dest = _dest(tmp_path)
    result = import_continuity_bundle(
        dest, bundle, holder="qa", clock=_clock())
    assert result["missions"] == ["m1"]
    assert result["leases_issued"] == ["t1"]
    mission = MissionStore(dest).get_mission("m1")
    tasks = {t["id"]: t for t in mission["tasks"]}
    assert tasks["t1"]["status"] == "paused"  # preserved, not resumed
    assert tasks["t1"]["seat"] == "dev"
    assert tasks["t2"]["status"] == "running"
    lease = LeaseStore(dest).live_for_task("m1", "t1", clock=_clock())
    assert lease is not None and lease.holder == "qa"
    events = MissionStore(dest).events("m1")
    assert any(e["kind"] == "bundle.imported" for e in events)
    recovered = [e for e in events if e["kind"] == "task.recovered"]
    assert recovered and bundle["bundle_digest"] in recovered[0]["detail"]
    # Checkpoint index replays: op-1 applied once, seen twice.
    assert bundle["operations"]["applied"] == {"op-1": 2}
    assert bundle["operations"]["duplicates"] == {"op-1": [1, 2]}

def test_tampered_bundle_refused_corrupt(tmp_path) -> None:
    bundle = _export(_source(tmp_path))
    bundle["missions"]["m1"]["tasks"]["t1"]["status"] = "completed"
    with pytest.raises(MissionRefused) as refused:
        import_continuity_bundle(
            _dest(tmp_path), bundle, holder="qa", clock=_clock())
    assert refused.value.code == "bundle_corrupt"

def test_malformed_bundle_refused(tmp_path) -> None:
    bundle = _export(_source(tmp_path))
    broken = copy.deepcopy(bundle)
    broken.pop("journal")
    with pytest.raises(MissionRefused) as refused:
        verify_bundle(broken)
    assert refused.value.code == "bundle_malformed"

def test_mission_collision_refused_before_write(tmp_path) -> None:
    bundle = _export(_source(tmp_path))
    dest = _dest(tmp_path)
    MissionStore(dest).create_mission("m1", "local objective",
                                      clock=_clock())
    with pytest.raises(MissionRefused) as refused:
        import_continuity_bundle(
            dest, bundle, holder="qa", clock=_clock())
    assert refused.value.code == "bundle_conflict"
    # Nothing landed: the local mission still has zero tasks.
    mission = MissionStore(dest).get_mission("m1")
    assert mission["tasks"] == []

def test_live_foreign_lease_refused_before_write(tmp_path) -> None:
    bundle = _export(_source(tmp_path))
    dest = _dest(tmp_path)
    # Plant a live lease for the bundled (m1,t1) under another holder.
    with dest.transaction() as payload:
        leases = payload.get("leases")
        if not isinstance(leases, dict):
            leases = {}
            payload["leases"] = leases
        leases["planted"] = {
            "lease_id": "planted", "mission_id": "m1", "task_id": "t1",
            "holder": "other", "acquired_at": _now().isoformat(),
            "expires_at": "2099-01-01T00:00:00+00:00",
            "renewed_count": 0, "released_at": None,
        }
    with pytest.raises(MissionRefused) as refused:
        import_continuity_bundle(
            dest, bundle, holder="qa", clock=_clock())
    assert refused.value.code == "lease_held"
    assert MissionStore(dest).get_mission("m1") is None

def test_export_without_live_work_refused(tmp_path) -> None:
    store = _source(tmp_path)
    with store.transaction() as payload:
        with pytest.raises(MissionRefused) as refused:
            export_continuity_bundle(payload, "ghost")
    assert refused.value.code == "no_live_work"
