"""SC-T4-11: steering / refocus — fencing-token baton handoff.

Proof bar: a running task refocuses atomically (old lease released,
generation advanced, new lease issued, task.refocused ledger event);
the previous holder is fenced out (stale generation refuses) so
double execution after refocus is impossible; the receiver gets a
handoff packet in its durable mailbox carrying the mission, the
evidence-derived progress, and the generation to present.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fs008_support import make_harness, up_default

from sabiroute.config.models import SeatMessagingSettings
from sabiroute.harness.leases import LeaseStore
from sabiroute.harness.messaging import FileTransport
from sabiroute.harness.missions import MissionRefused, MissionStore
from sabiroute.harness.refocus import (
    RefocusRefused,
    assert_fencing_current,
    fencing_generation,
    refocus_task,
)
from sabiroute.harness.supervisor import SupervisorRefused
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, _refocus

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
    missions.create_mission("m1", "Ship the thing", clock=clock)
    missions.add_task("m1", "t1", "Build it", clock=clock)
    missions.transition("m1", "t1", "assigned", clock=clock, seat="dev")
    missions.transition("m1", "t1", "running", clock=clock)
    leases = LeaseStore(h.daemon.store)
    lease = leases.acquire("m1", "t1", "dev", ttl_s=3600, clock=clock)
    return h, missions, leases, clock, lease

def test_refocus_hands_baton_and_fences_old_holder(tmp_path: Path) -> None:
    _h, missions, leases, clock, old = _setup(tmp_path)
    result = refocus_task(
        _h.daemon.store, "m1", "t1", to_seat="qa",
        progress={"phase": "working", "slices": [], "slice_count": 0},
        ttl_s=3600, clock=clock)
    assert result.from_seat == "dev"
    assert result.to_seat == "qa"
    assert result.fencing_generation == 1
    # Exactly one live lease: the receiver's.
    live = leases.live_for_task("m1", "t1", clock=clock)
    assert live is not None and live.holder == "qa"
    assert live.lease_id == result.lease_id
    # Old holder's lease is released; renew by it refuses.
    with pytest.raises(MissionRefused) as excinfo:
        leases.renew(old.lease_id, "dev", ttl_s=600, clock=clock)
    assert excinfo.value.code == "lease_released"
    # Ledger sequence: released -> acquired -> refocused.
    kinds = [e["kind"] for e in missions.events("m1")]
    assert kinds[-3:] == ["lease.released", "lease.acquired", "task.refocused"]
    detail = missions.events("m1")[-1]["detail"]
    assert "from=dev" in detail and "to=qa" in detail and "generation=1" in detail
    # Task record re-seated.
    got = missions.get_mission("m1")
    assert got is not None
    assert got["tasks"][0]["seat"] == "qa"

def test_stale_generation_write_refused_fenced_out(tmp_path: Path) -> None:
    h, _missions, _leases, clock, _old = _setup(tmp_path)
    refocus_task(h.daemon.store, "m1", "t1", to_seat="qa", ttl_s=3600, clock=clock)
    with h.daemon.store.transaction() as payload:
        with pytest.raises(RefocusRefused) as excinfo:
            assert_fencing_current(payload, "m1", "t1", 0, "dev")
        assert excinfo.value.code == "fenced_out"
        assert "generation 1" in excinfo.value.reason
        # Current generation passes.
        assert_fencing_current(payload, "m1", "t1", 1, "qa")
        assert fencing_generation(payload, "m1", "t1") == 1

def test_double_refocus_advances_generation_again(tmp_path: Path) -> None:
    h, _missions, leases, clock, _old = _setup(tmp_path)
    first = refocus_task(h.daemon.store, "m1", "t1", to_seat="qa", ttl_s=3600, clock=clock)
    clock.advance(10)
    second = refocus_task(h.daemon.store, "m1", "t1", to_seat="tools", ttl_s=3600, clock=clock)
    assert second.fencing_generation == 2
    assert second.from_seat == "qa"
    with h.daemon.store.transaction() as payload:
        with pytest.raises(RefocusRefused) as excinfo:
            assert_fencing_current(payload, "m1", "t1", first.fencing_generation, "qa")
        assert excinfo.value.code == "fenced_out"
    live = leases.live_for_task("m1", "t1", clock=clock)
    assert live is not None and live.holder == "tools"

def test_refocus_non_running_refused(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    clock = _Clock()
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Obj", clock=clock)
    missions.add_task("m1", "t1", "Work", clock=clock)
    with pytest.raises(RefocusRefused) as excinfo:
        refocus_task(h.daemon.store, "m1", "t1", to_seat="qa", clock=clock)
    assert excinfo.value.code == "task_not_running"
    assert "pending" in excinfo.value.reason

def test_refocus_without_live_lease_refused(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    clock = _Clock()
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Obj", clock=clock)
    missions.add_task("m1", "t1", "Work", clock=clock)
    missions.transition("m1", "t1", "assigned", clock=clock, seat="dev")
    missions.transition("m1", "t1", "running", clock=clock)
    with pytest.raises(RefocusRefused) as excinfo:
        refocus_task(h.daemon.store, "m1", "t1", to_seat="qa", clock=clock)
    assert excinfo.value.code == "lease_required"

def test_refocus_to_same_holder_refused(tmp_path: Path) -> None:
    h, _missions, _leases, clock, _old = _setup(tmp_path)
    with pytest.raises(RefocusRefused) as excinfo:
        refocus_task(h.daemon.store, "m1", "t1", to_seat="dev", clock=clock)
    assert excinfo.value.code == "already_holder"

def test_refocus_expired_lease_refused(tmp_path: Path) -> None:
    h, _missions, _leases, clock, _old = _setup(tmp_path)
    clock.advance(7200)  # past 3600s TTL
    with pytest.raises(RefocusRefused) as excinfo:
        refocus_task(h.daemon.store, "m1", "t1", to_seat="qa", clock=clock)
    assert excinfo.value.code == "lease_expired"

def _cli(h, stdout) -> SupervisorCliDependencies:
    opts = h.daemon.options
    deps = SeatCliDependencies(
        settings=h.service.settings,
        registry=None,  # type: ignore[arg-type]
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=opts.state_dir,
        project_dir=opts.project_dir,
        gateway_url="http://127.0.0.1:8000",
        seat_messaging=SeatMessagingSettings(enabled=True, transport="file"),
    )
    return SupervisorCliDependencies(deps=deps, stdout=stdout)

def test_refocus_cli_delivers_handoff_packet(tmp_path: Path) -> None:
    h, missions, leases, clock, _old = _setup(tmp_path)
    dev = up_default(h, "dev2")
    qa = up_default(h, "qa")
    # Holders are seat *names* (lease --seat dev); rows exist for both.
    assert dev.name == "dev2" and qa.name == "qa"
    # Re-lease under the real row name for holder resolution.
    live = leases.live_for_task("m1", "t1", clock=clock)
    assert live is not None and live.holder == "dev"
    out: list[str] = []
    code = _refocus(
        h.daemon, ["--to", "qa"], ["m1", "t1"], _cli(h, out.append),
        as_json=True)
    assert code == 0
    payload = out[0]
    assert '"fencing_generation": 1' in payload
    assert '"to_seat": "qa"' in payload
    # Packet landed in the receiver's durable mailbox (keyed by seat id).
    transport = FileTransport(h.daemon.options.state_dir / h.daemon.options.project / "mailbox")
    inbox = transport.inbox(qa.seat_id)
    assert len(inbox) == 1
    body = inbox[0].body
    assert "REFOCUS handoff" in body
    assert "Ship the thing" in body
    assert "generation 1" in body
    live_after = leases.live_for_task("m1", "t1", clock=h.clock.now)
    assert live_after is not None and live_after.holder == "qa"
    kinds = [e["kind"] for e in missions.events("m1")]
    assert kinds[-3:] == ["lease.released", "lease.acquired", "task.refocused"]

def test_refocus_cli_unknown_receiver_refuses_before_move(tmp_path: Path) -> None:
    h, _missions, leases, clock, _old = _setup(tmp_path)
    with pytest.raises(SupervisorRefused) as excinfo:
        _refocus(
            h.daemon, ["--to", "ghost"], ["m1", "t1"], _cli(h, lambda s: None),
            as_json=False)
    assert excinfo.value.code == "unknown_recipient"
    live = leases.live_for_task("m1", "t1", clock=clock)
    assert live is not None and live.holder == "dev"

def test_refocus_cli_usage_refuses_missing_to(tmp_path: Path) -> None:
    h, _missions, _leases, _clock, _old = _setup(tmp_path)
    with pytest.raises(SupervisorRefused) as excinfo:
        _refocus(h.daemon, [], ["m1", "t1"], _cli(h, lambda s: None), as_json=False)
    assert excinfo.value.code == "usage"
