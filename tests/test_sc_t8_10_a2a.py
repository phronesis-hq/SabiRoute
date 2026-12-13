"""SC-T8-10: A2A handoff/fronting — delegate across the external boundary.

Proof bar: a stub A2A peer receives a task and returns an artifact;
the result is recorded with provenance (peer, artifact digest,
receipt, timestamps) as a sealed envelope in state ``unaccepted``
— delegation never auto-accepts; a non-allowlisted peer is refused
by name before anything is recorded; unproven work (no receipt) and
missing artifact bytes refuse. Everything runs on the injected
harness fakes — no processes, no network.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fs008_support import Harness, make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.agent_protocols.a2a import (
    A2APeer,
    A2ASettings,
    validate_a2a_peers,
)
from sabiroute.harness.a2a_handoff import A2ARefused, plan_delegation
from sabiroute.harness.handoff import artifact_digest
from sabiroute.harness.missions import MissionStore
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
RECEIPT = "f" * 64
PEER = "stub-peer"

# --- config posture -----------------------------------------------------------

def test_validate_a2a_peers_refuses_public_addresses() -> None:
    good = A2ASettings(peers=[A2APeer(name="p", base_url="http://127.0.0.1:9000/a2a")])
    validate_a2a_peers(good)  # must not raise
    with pytest.raises(ValueError, match="loopback"):
        validate_a2a_peers(
            A2ASettings(peers=[A2APeer(name="p", base_url="https://8.8.8.8/a2a")]))
    with pytest.raises(ValueError, match="http or https"):
        validate_a2a_peers(
            A2ASettings(peers=[A2APeer(name="p", base_url="ftp://127.0.0.1/x")]))

# --- core ---------------------------------------------------------------------

def _core_kwargs(**overrides: object) -> dict:
    base: dict = dict(
        peer=PEER, allowlisted_peers={PEER}, from_seat="dev",
        mission_id="m1", task_id="t1",
        artifact_content=b"peer artifact bytes",
        receipt_id=RECEIPT, evidence={"phase": "done"},
        delegated_at=NOW,
    )
    base.update(overrides)
    return base

def test_plan_delegation_seals_unaccepted_record() -> None:
    record = plan_delegation(**_core_kwargs())
    assert record.state == "unaccepted"
    assert record.peer == PEER
    assert record.result.artifact_sha256 == artifact_digest(b"peer artifact bytes")
    assert record.result.receipt_id == RECEIPT
    assert record.envelope.to_seat == PEER
    assert record.envelope.checksum == record.envelope.computed_checksum()
    assert record.delegation_id
    restored = record.as_dict()
    assert restored["state"] == "unaccepted"
    assert restored["envelope"]["checksum"] == record.envelope.checksum

def test_plan_delegation_refuses_non_allowlisted_by_name() -> None:
    with pytest.raises(A2ARefused) as refused:
        plan_delegation(**_core_kwargs(peer="stranger"))
    assert refused.value.code == "peer_not_allowlisted"
    assert refused.value.as_dict()["peer"] == "stranger"
    assert "stranger" in refused.value.reason

def test_plan_delegation_refusals_for_unproven_work() -> None:
    with pytest.raises(A2ARefused) as no_receipt:
        plan_delegation(**_core_kwargs(receipt_id=""))
    assert no_receipt.value.code == "usage"
    with pytest.raises(A2ARefused) as no_artifact:
        plan_delegation(**_core_kwargs(artifact_content=None))
    assert no_artifact.value.code == "usage"
    with pytest.raises(A2ARefused) as no_peer:
        plan_delegation(**_core_kwargs(peer=""))
    assert no_peer.value.code == "usage"

# --- CLI ----------------------------------------------------------------------

def _cli(h: Harness, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    deps = _cli_deps(h, tmp_path)
    deps.a2a = A2ASettings(
        enabled=True,
        peers=[A2APeer(name=PEER, base_url="http://127.0.0.1:9000/a2a")],
    )
    return SupervisorCliDependencies(deps=deps, stdout=lines.append, daemon=h.daemon)

def _setup(tmp_path: Path, *, completed: bool = True):
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Ship the thing", clock=h.clock.now)
    missions.add_task("m1", "t1", "Build it", seat="dev", clock=h.clock.now)
    if completed:
        missions.transition("m1", "t1", "assigned", clock=h.clock.now, seat="dev")
        missions.transition("m1", "t1", "running", clock=h.clock.now)
        missions.transition(
            "m1", "t1", "completed", clock=h.clock.now,
            receipt_id=RECEIPT, verified=True)
    artifact = tmp_path / "peer-artifact.txt"
    artifact.write_text("peer returned this\n", encoding="utf-8")
    return h, missions, artifact

def _run(h: Harness, tmp_path: Path, argv: list[str]) -> tuple[int, dict]:
    lines: list[str] = []
    code = run_supervisor_verb(argv, _cli(h, tmp_path, lines))
    payload = json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {}
    return code, payload

def test_delegate_records_provenance_unaccepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h, missions, artifact = _setup(tmp_path)
    code, record = _run(h, tmp_path, [
        "a2a", "delegate", "m1", "t1",
        "--from", "dev", "--peer", PEER,
        "--artifact", str(artifact), "--json"])
    assert code == 0, record
    assert record["state"] == "unaccepted"  # never auto-accepted
    assert record["peer"] == PEER
    assert record["result"]["artifact_sha256"] == artifact_digest(artifact.read_bytes())
    assert record["result"]["receipt_id"] == RECEIPT
    assert record["result"]["returned_at"]
    assert record["envelope"]["checksum"]
    assert record["delegation_id"]
    kinds = [e["kind"] for e in missions.events("m1")]
    assert "a2a.delegated" in kinds
    detail = missions.events("m1")[-1]["detail"]
    assert "state=unaccepted" in detail

    code, payload = _run(h, tmp_path, ["a2a", "list", "--json"])
    assert code == 0
    assert payload["delegations"] == [record]

def test_delegate_non_allowlisted_refused_before_recording(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h, missions, artifact = _setup(tmp_path)
    lines: list[str] = []
    code = run_supervisor_verb(
        ["a2a", "delegate", "m1", "t1", "--from", "dev", "--peer", "stranger",
         "--artifact", str(artifact)],
        _cli(h, tmp_path, lines))
    assert code == 2
    assert lines[-1].startswith("peer_not_allowlisted:")
    assert "stranger" in lines[-1]
    # Nothing recorded: no ledger event, no stored delegation.
    kinds = [e["kind"] for e in missions.events("m1")]
    assert "a2a.delegated" not in kinds
    code, payload = _run(h, tmp_path, ["a2a", "list", "--json"])
    assert code == 0
    assert payload["delegations"] == []

def test_delegate_unproven_work_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h, _missions, artifact = _setup(tmp_path, completed=False)
    lines: list[str] = []
    code = run_supervisor_verb(
        ["a2a", "delegate", "m1", "t1", "--from", "dev", "--peer", PEER,
         "--artifact", str(artifact)],
        _cli(h, tmp_path, lines))
    assert code == 64  # EXIT_USAGE for the typed usage refusal
    assert lines[-1].startswith("usage:")
