"""SC-T3-05 (restart slice): supervisor restart wiring for recovery.

Proof bar: a ``resume`` plan restarts the seat through the
supervisor daemon, lands the mission resume transitions, and
ledgers ``seat.recovered`` per task naming pid/from/to — the
mission ledger alone proves the continuity arc. Non-resume
plans refuse ``not_resumable`` before the daemon is touched;
unknown seats refuse ``seat_unknown``; a failing restart
refuses ``restart_failed`` and ledgers no resume transition.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from fs008_support import make_harness

from sabiroute.harness.missions import MissionRefused, MissionStore
from sabiroute.harness.recovery import (
    plan_recovery,
    restart_recovered_seat,
)


def _now():
    from datetime import datetime

    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

class _FakeRow:
    def __init__(self, name: str) -> None:
        self.name = name
        self.pid = 4242
        self.status = "up"

class _FakeDaemon:
    """Daemon double over the real harness store (no processes)."""

    def __init__(self, store, *, fail: bool = False,
                 known: bool = True) -> None:
        self.store = store
        self._fail = fail
        self._known = known
        self.restart_calls: list[str] = []

    def restart(self, name: str):
        self.restart_calls.append(name)
        if self._fail:
            raise RuntimeError("spawn exploded")
        return _FakeRow(name)

    def get_row(self, name: str):
        return _FakeRow(name) if self._known else None

def _setup(tmp_path, *, daemon_known: bool = True):
    harness = make_harness(tmp_path)
    store = harness.daemon.store
    missions = MissionStore(store)
    clock = lambda: _now()  # noqa: E731
    missions.create_mission("m1", "objective", clock=clock)
    missions.add_task("m1", "t1", "do work", seat="dev", clock=clock)
    missions.transition("m1", "t1", "assigned", seat="dev", clock=clock)
    missions.transition("m1", "t1", "running", clock=clock)
    missions.transition("m1", "t1", "paused", clock=clock)
    # Register the seat row so get_row-style lookups find it.
    with store.transaction() as payload:
        rows = payload.get("rows")
        if not isinstance(rows, dict):
            rows = {}
            payload["rows"] = rows
        rows["dev"] = {"name": "dev", "seat_id": "seat-dev",
                       "status": "down", "restart_policy": "always",
                       "watchdog_revivals": 0}
    daemon = _FakeDaemon(store, known=daemon_known)
    # restart_recovered_seat reads daemon.store.get_row — bridge
    # the fake onto the real store object for that one call.
    store_get_row = store.get_row  # type: ignore[attr-defined]

    def _get_row(name: str):
        row = store_get_row(name)
        return row if row is not None else daemon.get_row(name)

    store.get_row = _get_row  # type: ignore[attr-defined]
    with store.transaction() as payload:
        plan = plan_recovery(
            payload,
            [{"name": "dev", "seat_id": "seat-dev", "status": "down",
              "restart_policy": "always", "watchdog_revivals": 0}],
            journals={"dev": [{"seq": 1, "kind": "write"}]},
            now=_now())
    return store, daemon, plan["plans"][0]

def test_resume_plan_restarts_and_ledgers(tmp_path) -> None:
    store, daemon, entry = _setup(tmp_path)
    assert entry["plan"] == "resume"
    result = restart_recovered_seat(daemon, entry, clock=lambda: _now())
    assert result["restarted"] is True
    assert result["pid"] == 4242
    assert daemon.restart_calls == ["dev"]
    mission = MissionStore(store).get_mission("m1")
    tasks = mission["tasks"]
    by_id = tasks if isinstance(tasks, dict) else {t["id"]: t for t in tasks}
    assert by_id["t1"]["status"] == "running"
    events = MissionStore(store).events("m1")
    recovered = [e for e in events if e["kind"] == "seat.recovered"]
    assert len(recovered) == 1
    assert "pid=4242" in recovered[0]["detail"]
    assert "to_status=running" in recovered[0]["detail"]

def test_non_resume_plan_refused_before_daemon(tmp_path) -> None:
    store, daemon, _entry = _setup(tmp_path)
    with pytest.raises(MissionRefused) as refused:
        restart_recovered_seat(
            daemon, {"seat": "dev", "plan": "needs_owner", "tasks": []},
            clock=lambda: _now())
    assert refused.value.code == "not_resumable"
    assert daemon.restart_calls == []

def test_unknown_seat_refused(tmp_path) -> None:
    store, daemon, entry = _setup(tmp_path, daemon_known=False)
    # Remove the row so the real store also misses it.
    with store.transaction() as payload:
        payload.get("rows", {}).pop("dev", None)
    with pytest.raises(MissionRefused) as refused:
        restart_recovered_seat(daemon, entry, clock=lambda: _now())
    assert refused.value.code == "seat_unknown"
    assert daemon.restart_calls == []

def test_restart_failure_ledgers_no_resume(tmp_path) -> None:
    store, daemon, entry = _setup(tmp_path)
    daemon._fail = True
    with pytest.raises(MissionRefused) as refused:
        restart_recovered_seat(daemon, entry, clock=lambda: _now())
    assert refused.value.code == "restart_failed"
    assert "spawn exploded" in refused.value.reason
    mission = MissionStore(store).get_mission("m1")
    tasks = mission["tasks"]
    by_id = tasks if isinstance(tasks, dict) else {t["id"]: t for t in tasks}
    assert by_id["t1"]["status"] == "paused"
    events = MissionStore(store).events("m1")
    assert not [e for e in events if e["kind"] == "seat.recovered"]
