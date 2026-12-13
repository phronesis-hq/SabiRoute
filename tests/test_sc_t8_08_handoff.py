"""SC-T8-08: cross-seat collaboration — verified work-product handoff.

Proof bar: seat A delivers a receipt-backed artifact to seat B
through a digest-sealed envelope stored in the mission payload; B
re-verifies (checksum + artifact bytes + receipt) before accepting;
tampered/drifted envelopes are refused and never auto-accepted;
unproven work (no receipt), self-handoff, and unknown seats refuse.
Everything runs on the injected harness fakes — no processes.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fs008_support import Harness, make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.harness.handoff import (
    HandoffEnvelope,
    HandoffRefused,
    artifact_digest,
    plan_handoff,
    verify_envelope,
)
from sabiroute.harness.missions import MissionStore
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
RECEIPT = "f" * 64

# --- core --------------------------------------------------------------------

def test_plan_and_verify_roundtrip() -> None:
    env = plan_handoff(
        from_seat="dev", to_seat="qa", mission_id="m1", task_id="t1",
        artifact_sha256=artifact_digest(b"artifact-bytes"),
        receipt_id=RECEIPT, evidence={"phase": "done"},
        known_seats={"dev", "qa"}, sealed_at=NOW,
    )
    assert env.checksum == env.computed_checksum()
    verdict = verify_envelope(
        env, artifact_content=b"artifact-bytes", expected_receipt_id=RECEIPT)
    assert verdict.accepted and verdict.mismatches == ()
    restored = HandoffEnvelope.from_dict(env.as_dict())
    assert restored == env

def test_plan_refusals_name_the_code() -> None:
    base = dict(
        from_seat="dev", to_seat="qa", mission_id="m1", task_id="t1",
        artifact_sha256=artifact_digest(b"x"), receipt_id=RECEIPT,
    )
    with pytest.raises(HandoffRefused) as self_handoff:
        plan_handoff(**{**base, "to_seat": "dev"})
    assert self_handoff.value.code == "self_handoff"
    with pytest.raises(HandoffRefused) as no_receipt:
        plan_handoff(**{**base, "receipt_id": ""})
    assert no_receipt.value.code == "usage"
    with pytest.raises(HandoffRefused) as unknown:
        plan_handoff(**base, known_seats={"dev"})
    assert unknown.value.code == "unknown_seat"
    assert unknown.value.as_dict()["seat"] == "qa"

def test_verify_names_every_mismatch() -> None:
    env = plan_handoff(
        from_seat="dev", to_seat="qa", mission_id="m1", task_id="t1",
        artifact_sha256=artifact_digest(b"good"), receipt_id=RECEIPT,
        sealed_at=NOW)
    drifted = verify_envelope(
        env, artifact_content=b"tampered", expected_receipt_id="other")
    assert not drifted.accepted
    assert drifted.mismatches == ("artifact_drift", "receipt_mismatch")
    tampered = HandoffEnvelope.from_dict(
        {**env.as_dict(), "to_seat": "mallory"})
    verdict = verify_envelope(tampered)
    assert not verdict.accepted
    assert verdict.mismatches == ("checksum_tampered",)

# --- CLI ---------------------------------------------------------------------

def _cli(h: Harness, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )

def _setup(tmp_path: Path, *, completed: bool = True):
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    up_default(h, name="qa")
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Ship the thing", clock=h.clock.now)
    missions.add_task("m1", "t1", "Build it", seat="dev", clock=h.clock.now)
    if completed:
        missions.transition(
            "m1", "t1", "assigned", clock=h.clock.now, seat="dev")
        missions.transition("m1", "t1", "running", clock=h.clock.now)
        missions.transition(
            "m1", "t1", "completed", clock=h.clock.now,
            receipt_id=RECEIPT, verified=True)
    artifact = tmp_path / "artifact.txt"
    artifact.write_text("verified work product\n", encoding="utf-8")
    return h, missions, artifact

def _run(h: Harness, tmp_path: Path, argv: list[str]) -> tuple[int, dict]:
    lines: list[str] = []
    code = run_supervisor_verb(argv, _cli(h, tmp_path, lines))
    payload = json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {}
    return code, payload

def test_deliver_then_accept_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h, missions, artifact = _setup(tmp_path)
    code, record = _run(h, tmp_path, [
        "handoff", "deliver", "m1", "t1",
        "--from", "dev", "--to", "qa",
        "--artifact", str(artifact), "--json"])
    assert code == 0, record
    assert record["state"] == "delivered"
    assert record["from_seat"] == "dev" and record["to_seat"] == "qa"
    assert record["receipt_id"] == RECEIPT
    assert record["artifact_sha256"] == artifact_digest(artifact.read_bytes())
    assert record["checksum"]
    kinds = [e["kind"] for e in missions.events("m1")]
    assert "handoff.delivered" in kinds

    code, payload = _run(h, tmp_path, ["handoff", "accept", "m1", "t1", "--json"])
    assert code == 0, payload
    assert payload["verdict"]["accepted"] is True
    assert payload["envelope"]["state"] == "accepted"
    assert payload["envelope"]["accepted_at"]
    kinds = [e["kind"] for e in missions.events("m1")]
    assert "handoff.accepted" in kinds

    # a second accept refuses honestly instead of re-accepting
    lines: list[str] = []
    code = run_supervisor_verb(
        ["handoff", "accept", "m1", "t1"], _cli(h, tmp_path, lines))
    assert code == 2
    assert lines[-1].startswith("already_accepted:")

def test_accept_refuses_drifted_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h, missions, artifact = _setup(tmp_path)
    code, _record = _run(h, tmp_path, [
        "handoff", "deliver", "m1", "t1",
        "--from", "dev", "--to", "qa",
        "--artifact", str(artifact), "--json"])
    assert code == 0
    artifact.write_text("swapped after delivery\n", encoding="utf-8")
    lines: list[str] = []
    code = run_supervisor_verb(
        ["handoff", "accept", "m1", "t1"], _cli(h, tmp_path, lines))
    assert code == 2
    assert "artifact_drift" in lines[-1]
    kinds = [e["kind"] for e in missions.events("m1")]
    assert "handoff.refused" in kinds
    assert "handoff.accepted" not in kinds

def test_deliver_refuses_unproven_and_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h, _missions, artifact = _setup(tmp_path, completed=False)
    lines: list[str] = []
    code = run_supervisor_verb(
        ["handoff", "deliver", "m1", "t1", "--from", "dev", "--to", "qa",
         "--artifact", str(artifact)],
        _cli(h, tmp_path, lines))
    assert code == 64  # EXIT_USAGE for the typed usage refusal
    assert lines[-1].startswith("usage:")
    lines.clear()
    code = run_supervisor_verb(
        ["handoff", "deliver", "m1", "t1", "--from", "dev", "--to", "ghost",
         "--artifact", str(artifact), "--receipt", RECEIPT],
        _cli(h, tmp_path, lines))
    assert code == 2
    assert lines[-1].startswith("unknown_seat:")

def test_list_shows_stored_envelope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h, _missions, artifact = _setup(tmp_path)
    code, record = _run(h, tmp_path, [
        "handoff", "deliver", "m1", "t1",
        "--from", "dev", "--to", "qa",
        "--artifact", str(artifact), "--json"])
    assert code == 0
    code, payload = _run(h, tmp_path, ["handoff", "list", "--json"])
    assert code == 0
    assert payload["handoffs"] == [record]
