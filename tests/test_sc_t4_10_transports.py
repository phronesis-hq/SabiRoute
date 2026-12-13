"""SC-T4-10 (transports slice): real-transport workflow execution.

Proof bar: stages dispatch to their seats over the messaging
``Transport`` protocol — delivered receipts complete stages,
undelivered ones fail them (never fabricated passes), a
duplicate dispatch refuses by name, and a down transport
refuses before anything ledgers. Tick execution dispatches
only eligible stages; replay agrees with live verdicts.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from fs008_support import make_harness

from sabiroute.harness.messaging import MessageReceipt
from sabiroute.harness.workflow import (
    WorkflowRefused,
    execute_next_transport,
    execute_run_transport,
    plan_run,
    replay_run,
)

SPEC = {
    "workflow_id": "ship",
    "stages": [
        {"id": "build", "seat": "dev"},
        {"id": "test", "seat": "qa"},
        {"id": "verify", "seat": "verifier"},
    ],
    "edges": [["build", "test"], ["test", "verify"]],
    "gates": ["verify"],
}

def _now():
    from datetime import datetime

    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

class _FakeTransport:
    """Transport double: per-seat delivery outcomes, receipt shape."""

    def __init__(self, *, down_seats=(), available: bool = True,
                 duplicate_seats=()) -> None:
        self._down = set(down_seats)
        self._dup = set(duplicate_seats)
        self._available = available
        self.sent: list = []

    def available(self) -> bool:
        return self._available

    def send(self, envelope) -> MessageReceipt:
        self.sent.append(envelope)
        return MessageReceipt(
            correlation_id=envelope.correlation_id,
            to_seat=envelope.to_seat,
            delivered=envelope.to_seat not in self._down,
            duplicate=envelope.to_seat in self._dup,
            charged_to=envelope.from_seat,
        )

    def inbox(self, seat_id: str) -> list:
        return [e for e in self.sent if e.to_seat == seat_id]

def _ledger(store, run_id: str) -> list[dict]:
    with store.transaction() as payload:
        return [e for e in payload.get("mission_events") or []
                if isinstance(e, dict)
                and str(e.get("mission_id") or "") == run_id]

def test_transport_run_completes_and_dispatches_per_seat(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-t1")
    transport = _FakeTransport()
    result = execute_run_transport(store, run, clock=lambda: _now(),
                                   transport=transport)
    assert result["status"] == "completed"
    # Each stage dispatched exactly once to its declared seat.
    assert [e.to_seat for e in transport.sent] == ["dev", "qa", "verifier"]
    assert [e.correlation_id for e in transport.sent] == [
        "workflow:run-t1:build", "workflow:run-t1:test",
        "workflow:run-t1:verify"]
    replayed = replay_run(run, _ledger(store, "run-t1"))
    assert replayed["status"] == "completed"

def test_undelivered_stage_fails_never_fabricated(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-t2")
    transport = _FakeTransport(down_seats={"qa"})
    result = execute_run_transport(store, run, clock=lambda: _now(),
                                   transport=transport)
    # qa stage failed; verify (gate) still dispatched? No: topo
    # order runs test before verify; test failed non-gate, run
    # continues to verify dispatch — verdict is not completed.
    assert result["status"] != "completed"
    kinds = [(e["kind"], e["task_id"]) for e in result["events"]]
    assert ("workflow.stage_failed", "test") in kinds

def test_duplicate_dispatch_refuses(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-t3")
    transport = _FakeTransport(duplicate_seats={"dev"})
    with pytest.raises(WorkflowRefused) as refused:
        execute_run_transport(store, run, clock=lambda: _now(),
                              transport=transport)
    assert refused.value.code == "duplicate_dispatch"

def test_down_transport_refuses_before_ledgering(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-t4")
    transport = _FakeTransport(available=False)
    with pytest.raises(WorkflowRefused) as refused:
        execute_run_transport(store, run, clock=lambda: _now(),
                              transport=transport)
    assert refused.value.code == "transport_down"
    assert _ledger(store, "run-t4") == []

def test_tick_dispatches_only_eligible(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-t5")
    transport = _FakeTransport()
    execute_run_transport(store, run, clock=lambda: _now(),
                          transport=transport)
    assert len(transport.sent) == 3
    # Run is completed; a further tick dispatches nothing.
    result = execute_next_transport(store, run, clock=lambda: _now(),
                                    transport=transport)
    assert result["executed"] == []
    assert len(transport.sent) == 3
