"""SC-T4-05: leases — time-boxed claims with expiry and reclaim.

Proof bar: one holder at a time (a second acquire refuses naming the
holder); renew extends only the holder's lease; expired leases are
reclaimable; every transition is a mission ledger event.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fs008_support import make_harness

from sabiroute.harness.leases import LeaseStore
from sabiroute.harness.missions import MissionRefused, MissionStore

T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

class _Clock:
    def __init__(self) -> None:
        self.moment = T0

    def __call__(self) -> datetime:
        return self.moment

    def advance(self, seconds: float) -> None:
        self.moment += timedelta(seconds=seconds)

def _setup(tmp_path: Path):
    h = make_harness(tmp_path)
    clock = _Clock()
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Obj", clock=clock)
    missions.add_task("m1", "t1", "Work", clock=clock)
    return LeaseStore(h.daemon.store), missions, clock

def test_acquire_and_conflict_names_holder(tmp_path: Path) -> None:
    leases, _missions, clock = _setup(tmp_path)
    lease = leases.acquire("m1", "t1", "dev", ttl_s=600, clock=clock)
    assert lease.holder == "dev"
    with pytest.raises(MissionRefused) as excinfo:
        leases.acquire("m1", "t1", "tools", ttl_s=600, clock=clock)
    assert excinfo.value.code == "lease_held"
    assert "dev" in excinfo.value.reason
    assert lease.expires_at in excinfo.value.reason

def test_renew_only_by_holder_extends_expiry(tmp_path: Path) -> None:
    leases, _missions, clock = _setup(tmp_path)
    lease = leases.acquire("m1", "t1", "dev", ttl_s=600, clock=clock)
    clock.advance(300)
    renewed = leases.renew(lease.lease_id, "dev", ttl_s=600, clock=clock)
    assert renewed.renewed_count == 1
    assert renewed.expires_at > lease.expires_at
    with pytest.raises(MissionRefused) as excinfo:
        leases.renew(lease.lease_id, "tools", ttl_s=600, clock=clock)
    assert excinfo.value.code == "lease_not_holder"

def test_expired_lease_reclaimed_by_another(tmp_path: Path) -> None:
    leases, missions, clock = _setup(tmp_path)
    first = leases.acquire("m1", "t1", "dev", ttl_s=60, clock=clock)
    clock.advance(120)  # past expiry
    second = leases.acquire("m1", "t1", "tools", ttl_s=60, clock=clock)
    assert second.holder == "tools"
    assert second.lease_id != first.lease_id
    kinds = [e["kind"] for e in missions.events("m1")]
    assert "lease.reclaimed" in kinds
    assert "lease.acquired" in kinds

def test_release_frees_task_early(tmp_path: Path) -> None:
    leases, _missions, clock = _setup(tmp_path)
    lease = leases.acquire("m1", "t1", "dev", ttl_s=600, clock=clock)
    released = leases.release(lease.lease_id, "dev", clock=clock)
    assert released.released_at is not None
    again = leases.acquire("m1", "t1", "tools", ttl_s=600, clock=clock)
    assert again.holder == "tools"

def test_release_by_non_holder_refused(tmp_path: Path) -> None:
    leases, _missions, clock = _setup(tmp_path)
    lease = leases.acquire("m1", "t1", "dev", ttl_s=600, clock=clock)
    with pytest.raises(MissionRefused) as excinfo:
        leases.release(lease.lease_id, "tools", clock=clock)
    assert excinfo.value.code == "lease_not_holder"

def test_renew_expired_lease_refused(tmp_path: Path) -> None:
    leases, _missions, clock = _setup(tmp_path)
    lease = leases.acquire("m1", "t1", "dev", ttl_s=60, clock=clock)
    clock.advance(120)
    with pytest.raises(MissionRefused) as excinfo:
        leases.renew(lease.lease_id, "dev", ttl_s=60, clock=clock)
    assert excinfo.value.code == "lease_expired"

def test_acquire_unknown_task_refused(tmp_path: Path) -> None:
    leases, _missions, clock = _setup(tmp_path)
    with pytest.raises(MissionRefused) as excinfo:
        leases.acquire("m1", "ghost", "dev", clock=clock)
    assert excinfo.value.code == "task_not_found"

def test_live_for_task_hides_expired(tmp_path: Path) -> None:
    leases, _missions, clock = _setup(tmp_path)
    leases.acquire("m1", "t1", "dev", ttl_s=60, clock=clock)
    assert leases.live_for_task("m1", "t1", clock=clock) is not None
    clock.advance(120)
    assert leases.live_for_task("m1", "t1", clock=clock) is None
    rows = leases.list_leases(clock=clock)
    assert rows[0]["state"] == "expired"

def test_lease_events_are_ledger_events(tmp_path: Path) -> None:
    leases, missions, clock = _setup(tmp_path)
    lease = leases.acquire("m1", "t1", "dev", ttl_s=600, clock=clock)
    leases.renew(lease.lease_id, "dev", ttl_s=600, clock=clock)
    leases.release(lease.lease_id, "dev", clock=clock)
    kinds = [e["kind"] for e in missions.events("m1")]
    assert kinds[-3:] == ["lease.acquired", "lease.renewed", "lease.released"]
