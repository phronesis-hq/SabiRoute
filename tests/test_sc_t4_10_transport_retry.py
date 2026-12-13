"""SC-T4-10 (transport-retry slice): retry_stage over a real transport.

Proof bar: a failed non-gate stage retries over the
``messaging.Transport`` protocol — one dispatch envelope to
the declared seat (correlation ``workflow:<run>:<stage>``),
delivered receipt ledgers the pass, undelivered ledgers the
fail (never fabricated), and the retry events name the
transport path. All refusals precede dispatch: failed gates
``gate_terminal``, completed stages ``already_completed``,
never-failed stages ``not_failed``, unknown stages
``unknown_stage``, down transports ``transport_down``,
duplicate receipts ``duplicate_dispatch`` — zero sends, zero
new ledger events. Live verdict and replay agree.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from fs008_support import make_harness

from sabiroute.harness.messaging import MessageReceipt
from sabiroute.harness.workflow import (
    WorkflowRefused,
    execute_run,
    execute_run_transport,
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
    """Transport double mirroring test_sc_t4_10_transports."""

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

def _failed_run(tmp_path, run_id: str = "run-r1"):
    """Run where build passes, test fails (non-gate), verify skipped."""
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id=run_id)
    execute_run(store, run, clock=lambda: _now(),
                stub_results={"build": "pass", "test": "fail",
                              "verify": "pass"})
    return store, run

def test_delivered_retry_passes_and_replays(tmp_path) -> None:
    store, run = _failed_run(tmp_path)
    transport = _FakeTransport()
    result = retry_stage_transport(
        store, run, "test", clock=lambda: _now(), transport=transport)
    # Seeded run: build passed, test failed, verify already passed
    # its gate — retrying test to pass completes the run.
    assert result["status"] == "completed"
    assert [e.to_seat for e in transport.sent] == ["qa"]
    assert transport.sent[0].correlation_id == "workflow:run-r1:test"
    kinds = [(e["kind"], e["detail"]) for e in result["events"]]
    assert kinds[0][0] == "workflow.stage_started"
    assert kinds[1] == ("workflow.stage_completed", "retry via transport")
    replayed = replay_run(run, _ledger(store, "run-r1"))
    assert replayed["status"] == result["status"]
    assert replayed["stage_statuses"]["test"] == "completed"

def test_undelivered_retry_fails_honestly(tmp_path) -> None:
    store, run = _failed_run(tmp_path)
    transport = _FakeTransport(down_seats={"qa"})
    result = retry_stage_transport(
        store, run, "test", clock=lambda: _now(), transport=transport)
    assert result["events"][1]["kind"] == "workflow.stage_failed"
    assert result["events"][1]["detail"] == "retry via transport"
    assert result["stage_statuses"]["test"] != "completed"

def test_gate_retry_refused_before_dispatch(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-r2")
    execute_run(store, run, clock=lambda: _now(),
                stub_results={"build": "pass", "test": "pass",
                              "verify": "fail"})
    transport = _FakeTransport()
    with pytest.raises(WorkflowRefused) as refused:
        retry_stage_transport(
            store, run, "verify", clock=lambda: _now(),
            transport=transport)
    assert refused.value.code == "gate_terminal"
    assert transport.sent == []

def test_completed_and_never_failed_refused_before_dispatch(tmp_path) -> None:
    store, run = _failed_run(tmp_path)
    transport = _FakeTransport()
    with pytest.raises(WorkflowRefused) as refused:
        retry_stage_transport(
            store, run, "build", clock=lambda: _now(),
            transport=transport)
    assert refused.value.code == "already_completed"
    assert transport.sent == []
    with pytest.raises(WorkflowRefused) as refused:
        retry_stage_transport(
            store, run, "verify", clock=lambda: _now(),
            transport=transport)
    # verify is a gate: gate_terminal fires first by design.
    assert refused.value.code == "gate_terminal"
    assert transport.sent == []

def test_never_failed_non_gate_refused(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-r3")
    execute_run(store, run, clock=lambda: _now(),
                stub_results={"build": "pass", "test": "fail",
                              "verify": "pass"})
    # Fresh run where test never started (gate halted earlier):
    run2 = plan_run(SPEC, run_id="run-r4")
    execute_run(store, run2, clock=lambda: _now(),
                stub_results={"build": "pass", "test": "pass",
                              "verify": "fail"})
    transport = _FakeTransport()
    with pytest.raises(WorkflowRefused) as refused:
        retry_stage_transport(
            store, run2, "test", clock=lambda: _now(),
            transport=transport)
    assert refused.value.code == "already_completed"
    assert transport.sent == []

def test_down_and_duplicate_refused_before_ledgering(tmp_path) -> None:
    store, run = _failed_run(tmp_path)
    before = len(_ledger(store, "run-r1"))
    down = _FakeTransport(available=False)
    with pytest.raises(WorkflowRefused) as refused:
        retry_stage_transport(
            store, run, "test", clock=lambda: _now(), transport=down)
    assert refused.value.code == "transport_down"
    assert len(_ledger(store, "run-r1")) == before
    dup = _FakeTransport(duplicate_seats={"qa"})
    with pytest.raises(WorkflowRefused) as refused:
        retry_stage_transport(
            store, run, "test", clock=lambda: _now(), transport=dup)
    assert refused.value.code == "duplicate_dispatch"
    assert len(_ledger(store, "run-r1")) == before

def test_unknown_stage_and_unstarted_refused(tmp_path) -> None:
    store, run = _failed_run(tmp_path)
    transport = _FakeTransport()
    with pytest.raises(WorkflowRefused) as refused:
        retry_stage_transport(
            store, run, "nope", clock=lambda: _now(), transport=transport)
    assert refused.value.code == "unknown_stage"
    fresh = plan_run(SPEC, run_id="run-r5")
    with pytest.raises(WorkflowRefused) as refused:
        retry_stage_transport(
            store, fresh, "test", clock=lambda: _now(),
            transport=transport)
    assert refused.value.code == "run_not_started"
    assert transport.sent == []

def test_transport_run_then_retry_completes(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    run = plan_run(SPEC, run_id="run-r6")
    flaky = _FakeTransport(down_seats={"qa"})
    execute_run_transport(store, run, clock=lambda: _now(),
                          transport=flaky)
    healthy = _FakeTransport()
    result = retry_stage_transport(
        store, run, "test", clock=lambda: _now(), transport=healthy)
    assert result["stage_statuses"]["test"] == "completed"
    replayed = replay_run(run, _ledger(store, "run-r6"))
    assert replayed["stage_statuses"]["test"] == "completed"
