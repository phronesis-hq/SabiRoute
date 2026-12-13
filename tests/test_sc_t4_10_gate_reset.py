"""SC-T4-10 (gate-reset slice): owner-reset of a failed gate.

Proof bar: a failed verification gate halts in
``needs_owner`` for every automatic path; the explicit owner
reset (``ack_owner=True``) ledgers ``workflow.gate_reset``
and returns the run to schedulable ``running`` — the gate
stage itself still needs explicit re-dispatch. Without the
owner ack the reset refuses ``owner_ack_required`` before
anything ledgers; unknown stages, non-gates, unfailed gates,
and double-resets refuse typed and pre-ledger. Live verdict,
``plan_next_stages``, ticks, transport retries, and replay
all read the same ledger and agree.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from fs008_support import make_harness

from sabiroute.harness.messaging import MessageReceipt
from sabiroute.harness.workflow import (
    WorkflowRefused,
    execute_next,
    execute_run,
    owner_reset_gate,
    plan_next_stages,
    plan_run,
    replay_run,
    retry_stage_transport,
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
    def __init__(self, *, down_seats=(), available: bool = True) -> None:
        self._down = set(down_seats)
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
            charged_to=envelope.from_seat,
        )

    def inbox(self, seat_id: str) -> list:
        return [e for e in self.sent if e.to_seat == seat_id]

def _ledger(store, run_id: str) -> list[dict]:
    with store.transaction() as payload:
        return [e for e in payload.get("mission_events") or []
                if isinstance(e, dict)
                and str(e.get("mission_id") or "") == run_id]

def _halted_run(tmp_path, run_id: str = "run-g1"):
    """Run halted: build+test pass, verify gate fails."""
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id=run_id)
    result = execute_run(store, run, clock=lambda: _now(),
                         stub_results={"build": "pass", "test": "pass",
                                       "verify": "fail"})
    assert result["status"] == "needs_owner"
    return store, run

def test_reset_requires_owner_ack_before_ledgering(tmp_path) -> None:
    store, run = _halted_run(tmp_path)
    before = len(_ledger(store, "run-g1"))
    with pytest.raises(WorkflowRefused) as refused:
        owner_reset_gate(store, run, "verify", clock=lambda: _now(),
                         ack_owner=False)
    assert refused.value.code == "owner_ack_required"
    assert len(_ledger(store, "run-g1")) == before

def test_owner_reset_unhalts_run_and_replays(tmp_path) -> None:
    store, run = _halted_run(tmp_path)
    result = owner_reset_gate(store, run, "verify",
                              clock=lambda: _now(), ack_owner=True)
    assert result["status"] == "running"
    assert result["stage_statuses"]["verify"] == "reset"
    assert result["events"][0]["kind"] == "workflow.gate_reset"
    assert result["events"][0]["detail"] == "owner reset"
    replayed = replay_run(run, _ledger(store, "run-g1"))
    assert replayed["status"] == "running"
    assert replayed["stage_statuses"]["verify"] == "reset"
    # Scheduler sees the gate eligible again (pending, not halted).
    schedule = plan_next_stages(run, _ledger(store, "run-g1"))
    assert schedule["status"] == "running"
    assert "verify" in schedule["eligible"]

def test_reset_then_tick_completes_run(tmp_path) -> None:
    store, run = _halted_run(tmp_path)
    owner_reset_gate(store, run, "verify", clock=lambda: _now(),
                     ack_owner=True)
    ticked = execute_next(store, run, clock=lambda: _now(),
                          stub_results={"verify": "pass"})
    assert ticked["status"] == "completed"
    replayed = replay_run(run, _ledger(store, "run-g1"))
    assert replayed["status"] == "completed"

def test_reset_then_transport_retry_completes(tmp_path) -> None:
    store, run = _halted_run(tmp_path)
    owner_reset_gate(store, run, "verify", clock=lambda: _now(),
                     ack_owner=True)
    # After reset the gate reads pending; transport retry of a
    # gate still refuses gate_terminal pre-dispatch (gates are
    # re-dispatched via tick, not retry) — assert that honesty.
    transport = _FakeTransport()
    with pytest.raises(WorkflowRefused) as refused:
        retry_stage_transport(store, run, "verify",
                              clock=lambda: _now(), transport=transport)
    assert refused.value.code == "gate_terminal"
    assert transport.sent == []

def test_double_reset_refused(tmp_path) -> None:
    store, run = _halted_run(tmp_path)
    owner_reset_gate(store, run, "verify", clock=lambda: _now(),
                     ack_owner=True)
    before = len(_ledger(store, "run-g1"))
    with pytest.raises(WorkflowRefused) as refused:
        owner_reset_gate(store, run, "verify", clock=lambda: _now(),
                         ack_owner=True)
    assert refused.value.code == "already_reset"
    assert len(_ledger(store, "run-g1")) == before

def test_non_gate_unknown_and_unfailed_refusals(tmp_path) -> None:
    store, run = _halted_run(tmp_path)
    before = len(_ledger(store, "run-g1"))
    with pytest.raises(WorkflowRefused) as refused:
        owner_reset_gate(store, run, "test", clock=lambda: _now(),
                         ack_owner=True)
    assert refused.value.code == "not_a_gate"
    with pytest.raises(WorkflowRefused) as refused:
        owner_reset_gate(store, run, "nope", clock=lambda: _now(),
                         ack_owner=True)
    assert refused.value.code == "unknown_stage"
    assert len(_ledger(store, "run-g1")) == before

def test_unfailed_gate_and_unstarted_refusals(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-g2")
    execute_run(store, run, clock=lambda: _now(),
                stub_results={"build": "pass", "test": "pass",
                              "verify": "pass"})
    with pytest.raises(WorkflowRefused) as refused:
        owner_reset_gate(store, run, "verify", clock=lambda: _now(),
                         ack_owner=True)
    assert refused.value.code == "gate_not_failed"
    fresh = plan_run(SPEC, run_id="run-g3")
    with pytest.raises(WorkflowRefused) as refused:
        owner_reset_gate(store, fresh, "verify", clock=lambda: _now(),
                         ack_owner=True)
    assert refused.value.code == "run_not_started"
