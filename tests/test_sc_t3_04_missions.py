"""SC-T3-04: mission/task factory — accountable, verifiable work.

Proof bar: objectives become missions with lifecycle-legal tasks;
every transition is a ledger event; completion without a verified
receipt refuses; a verified receipt completes and binds its id.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fs008_support import journal_for, make_harness, up_default

from sabiroute.harness.missions import MissionRefused, MissionStore
from sabiroute.harness.receipts import issue_receipt
from sabiroute.harness.render import SeatContext, render_manifest
from sabiroute.harness.telemetry import UsageSample
from sabiroute.seat_supervisor_cli import SupervisorRefused

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

def _store(tmp_path: Path) -> MissionStore:
    h = make_harness(tmp_path)
    return MissionStore(h.daemon.store), h

def test_mission_lifecycle_with_verified_receipt(tmp_path: Path) -> None:
    store, _h = _store(tmp_path)
    clock = lambda: NOW  # noqa: E731
    mission = store.create_mission("m1", "Ship the thing", clock=clock)
    assert mission.status == "open"
    task = store.add_task("m1", "t1", "Build it", seat="dev", clock=clock)
    assert task.status == "pending"
    store.transition("m1", "t1", "assigned", clock=clock, seat="dev")
    running = store.transition("m1", "t1", "running", clock=clock)
    assert running.status == "running"
    done = store.transition("m1", "t1", "completed", clock=clock,
                            receipt_id="r" * 64, verified=True)
    assert done.status == "completed"
    assert done.receipt_id == "r" * 64
    closed = store.close_mission("m1", clock=clock)
    assert closed.status == "closed"
    kinds = [e["kind"] for e in store.events("m1")]
    assert kinds == ["mission.created", "task.created", "task.transition",
                     "task.transition", "task.transition", "mission.closed"]

def test_completion_without_verified_receipt_refuses(tmp_path: Path) -> None:
    store, _h = _store(tmp_path)
    clock = lambda: NOW  # noqa: E731
    store.create_mission("m1", "Obj", clock=clock)
    store.add_task("m1", "t1", "Work", clock=clock)
    store.transition("m1", "t1", "assigned", clock=clock)
    store.transition("m1", "t1", "running", clock=clock)
    with pytest.raises(MissionRefused) as excinfo:
        store.transition("m1", "t1", "completed", clock=clock)
    assert excinfo.value.code == "receipt_required"
    with pytest.raises(MissionRefused) as excinfo:
        store.transition("m1", "t1", "completed", clock=clock,
                         receipt_id="x" * 64, verified=False)
    assert excinfo.value.code == "receipt_required"

def test_illegal_transition_named(tmp_path: Path) -> None:
    store, _h = _store(tmp_path)
    clock = lambda: NOW  # noqa: E731
    store.create_mission("m1", "Obj", clock=clock)
    store.add_task("m1", "t1", "Work", clock=clock)
    with pytest.raises(MissionRefused) as excinfo:
        store.transition("m1", "t1", "running", clock=clock)
    assert excinfo.value.code == "illegal_transition"
    assert "pending" in excinfo.value.reason

def test_close_refuses_open_tasks(tmp_path: Path) -> None:
    store, _h = _store(tmp_path)
    clock = lambda: NOW  # noqa: E731
    store.create_mission("m1", "Obj", clock=clock)
    store.add_task("m1", "t1", "Work", clock=clock)
    with pytest.raises(MissionRefused) as excinfo:
        store.close_mission("m1", clock=clock)
    assert excinfo.value.code == "mission_open_tasks"

def test_failed_task_can_be_reassigned(tmp_path: Path) -> None:
    store, _h = _store(tmp_path)
    clock = lambda: NOW  # noqa: E731
    store.create_mission("m1", "Obj", clock=clock)
    store.add_task("m1", "t1", "Work", clock=clock)
    store.transition("m1", "t1", "assigned", clock=clock)
    store.transition("m1", "t1", "running", clock=clock)
    store.transition("m1", "t1", "failed", clock=clock)
    again = store.transition("m1", "t1", "assigned", clock=clock, seat="tools")
    assert again.status == "assigned" and again.seat == "tools"

def test_missions_survive_store_reopen(tmp_path: Path) -> None:
    store, h = _store(tmp_path)
    clock = lambda: NOW  # noqa: E731
    store.create_mission("m1", "Obj", clock=clock)
    store.add_task("m1", "t1", "Work", clock=clock)
    reopened = MissionStore(h.daemon.store)
    got = reopened.get_mission("m1")
    assert got is not None
    assert got["mission"]["objective"] == "Obj"
    assert got["tasks"][0]["id"] == "t1"

def test_receipt_completion_end_to_end(tmp_path: Path) -> None:
    """Real journal + real receipt -> verified completion."""
    from fs008_support import opencode_manifest

    h = make_harness(tmp_path)
    row = up_default(h, "dev")
    journal = journal_for(h, row)
    home = Path(row.seat_home)
    home.mkdir(parents=True, exist_ok=True)
    render_manifest(opencode_manifest(), SeatContext(
        id=row.seat_id, name=row.name, home=home, cwd=tmp_path,
        model=row.virtual_model, gateway_base_url="http://127.0.0.1:4000",
        gateway_openai_base_url="http://127.0.0.1:4000/v1"), journal)
    samples = [UsageSample(seat_id=row.seat_id, request_id="r1",
                           at=NOW, prompt_tokens=5, completion_tokens=2,
                           cost_source="estimate", cost_usd=Decimal("0.001"))]
    receipt = issue_receipt(seat_id=row.seat_id, run_id="run-1",
                            journal_records=list(journal.records()),
                            samples=samples, issued_at=NOW)
    store = MissionStore(h.daemon.store)
    clock = lambda: NOW  # noqa: E731
    store.create_mission("m1", "Obj", clock=clock)
    store.add_task("m1", "t1", "Work", seat="dev", clock=clock)
    store.transition("m1", "t1", "assigned", clock=clock, seat="dev")
    store.transition("m1", "t1", "running", clock=clock)
    from sabiroute.harness.receipts import verify_receipt

    verification = verify_receipt(receipt, journal_records=list(journal.records()),
                                  samples=samples)
    assert verification.ok is True
    done = store.transition("m1", "t1", "completed", clock=clock,
                            receipt_id=receipt.receipt_id,
                            verified=verification.ok)
    assert done.receipt_id == receipt.receipt_id

def test_daemon_progress_refusal_sanity() -> None:
    # Mission refusals are typed with stable codes (CLI surfaces them).
    assert issubclass(MissionRefused, Exception)
    # SupervisorRefused import exercised for the CLI mapping contract.
    assert SupervisorRefused("x", "y").code == "x"
