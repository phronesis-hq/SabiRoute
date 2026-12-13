"""SC-T3-05 (auto-restart slice): bounded watchdog auto-restart policy.

Proof bar: automatic restarts are bounded — attempts cap at
``DEFAULT_MAX_AUTO_ATTEMPTS`` and refuse
``attempts_exhausted``; retries inside the exponential
backoff window refuse ``backing_off`` naming the wait;
``needs_owner`` plans are never auto-restarted; manual
``seat.recovered`` restarts never consume the budget; only
the owner reset (``seat.auto_reset`` ledgered) restores it.
Seat-name matching is exact-token (``dev`` ≠ ``dev2``).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fs008_support import make_harness

from sabiroute.harness.missions import MissionRefused, MissionStore
from sabiroute.harness.recovery import (
    auto_restart_history,
    execute_auto_restart,
    plan_auto_restart,
    plan_recovery,
    reset_auto_restart,
)


def _now():
    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

class _FakeRow:
    def __init__(self, name: str) -> None:
        self.name = name
        self.pid = 5151
        self.status = "up"

class _FakeDaemon:
    def __init__(self, store) -> None:
        self.store = store
        self.restart_calls: list[str] = []

    def restart(self, name: str):
        self.restart_calls.append(name)
        return _FakeRow(name)

def _setup(tmp_path):
    harness = make_harness(tmp_path)
    store = harness.daemon.store
    missions = MissionStore(store)
    clock = lambda: _now()  # noqa: E731
    missions.create_mission("m1", "objective", clock=clock)
    missions.add_task("m1", "t1", "do work", seat="dev", clock=clock)
    missions.transition("m1", "t1", "assigned", seat="dev", clock=clock)
    missions.transition("m1", "t1", "running", clock=clock)
    missions.transition("m1", "t1", "paused", clock=clock)
    with store.transaction() as payload:
        rows = payload.get("rows")
        if not isinstance(rows, dict):
            rows = {}
            payload["rows"] = rows
        rows["dev"] = {"name": "dev", "seat_id": "seat-dev",
                       "status": "down", "restart_policy": "always",
                       "watchdog_revivals": 0}
    daemon = _FakeDaemon(store)
    with store.transaction() as payload:
        plan = plan_recovery(
            payload,
            [{"name": "dev", "seat_id": "seat-dev", "status": "down",
              "restart_policy": "always", "watchdog_revivals": 0}],
            journals={"dev": [{"seq": 1, "kind": "write"}]},
            now=_now())
    return store, daemon, plan["plans"][0]

def _pause_again(store) -> None:
    missions = MissionStore(store)
    missions.transition("m1", "t1", "paused", clock=lambda: _now())

def test_auto_restart_succeeds_and_ledgers_attempt(tmp_path) -> None:
    store, daemon, entry = _setup(tmp_path)
    result = execute_auto_restart(
        daemon, entry, clock=lambda: _now(), now=_now())
    assert result["attempt"] == 1
    assert result["max_attempts"] == 3
    assert daemon.restart_calls == ["dev"]
    with store.transaction() as payload:
        history = auto_restart_history(payload["mission_events"], "dev")
    assert history["attempts"] == 1
    assert history["last_at"]

def test_backoff_window_refuses_with_retry_after(tmp_path) -> None:
    store, daemon, entry = _setup(tmp_path)
    execute_auto_restart(daemon, entry, clock=lambda: _now(), now=_now())
    _pause_again(store)
    # 10s later: inside the 30s first backoff window.
    with pytest.raises(MissionRefused) as refused:
        execute_auto_restart(
            daemon, entry, clock=lambda: _now() + timedelta(seconds=10),
            now=_now() + timedelta(seconds=10))
    assert refused.value.code == "backing_off"
    assert "retry after" in refused.value.reason
    assert daemon.restart_calls == ["dev"]  # unchanged

def test_attempts_exhaust_and_owner_reset_restores(tmp_path) -> None:
    store, daemon, entry = _setup(tmp_path)
    moment = _now()
    for _attempt in range(3):
        execute_auto_restart(
            daemon, entry, clock=lambda m=moment: m, now=moment)
        moment = moment + timedelta(seconds=1000)
        _pause_again(store)
    # Cap reached: the 4th automatic restart refuses.
    with pytest.raises(MissionRefused) as refused:
        execute_auto_restart(
            daemon, entry, clock=lambda: moment, now=moment)
    assert refused.value.code == "attempts_exhausted"
    assert len(daemon.restart_calls) == 3
    # Owner reset restores the budget; the next attempt succeeds.
    reset_auto_restart(store, "dev", clock=lambda: moment)
    with store.transaction() as payload:
        history = auto_restart_history(payload["mission_events"], "dev")
    assert history["attempts"] == 0 and history["resets"] == 1
    result = execute_auto_restart(
        daemon, entry, clock=lambda: moment, now=moment)
    assert result["attempt"] == 1
    assert len(daemon.restart_calls) == 4

def test_needs_owner_never_auto_restarted(tmp_path) -> None:
    _store, _daemon, _entry = _setup(tmp_path)
    with pytest.raises(MissionRefused) as refused:
        plan_auto_restart(
            {"seat": "dev", "plan": "needs_owner", "tasks": []},
            {"attempts": 0, "last_at": None}, now=_now())
    assert refused.value.code == "not_resumable"

def test_manual_recovery_does_not_consume_budget() -> None:
    events = [
        {"kind": "seat.recovered", "task_id": "t1",
         "at": "2026-12-13T11:00:00+00:00",
         "detail": "seat=dev restarted pid=1"},
        {"kind": "seat.auto_restart", "task_id": "t1",
         "at": "2026-12-13T11:30:00+00:00",
         "detail": "seat=dev attempt=1/3 pid=2 next_backoff_s=30"},
        {"kind": "seat.auto_restart", "task_id": "t1",
         "at": "2026-12-13T11:35:00+00:00",
         "detail": "seat=dev2 attempt=1/3 pid=3 next_backoff_s=30"},
    ]
    history = auto_restart_history(events, "dev")
    assert history["attempts"] == 1
    assert history["last_at"] == "2026-12-13T11:30:00+00:00"
