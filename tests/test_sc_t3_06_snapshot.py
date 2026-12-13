"""SC-T3-06: team snapshot / restore-point (this host only).

Proof bar: snapshot → mutate → restore returns the canonical
``ps`` output identical to pre-mutation; restore-check on drifted
state exits non-zero naming the drift. Distinct from SC-T3-02
(portable bundle export): snapshots never leave this host's state
dir and restore only replaces the team's payload slice — live
processes are never touched.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from fs008_support import MODEL, PROJECT, Harness, make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.harness.leases import LeaseStore
from sabiroute.harness.missions import MissionStore
from sabiroute.harness.snapshot import (
    SnapshotRefused,
    canonical_ps,
    capture,
    diff_against,
    restore_into,
    verify,
)
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

PsRow = dict


def _ps_row(name: str, **overrides: object) -> PsRow:
    row: dict = {
        "name": name,
        "status": "ready",
        "manifest_id": "opencode",
        "virtual_model": MODEL,
        "uptime_s": 123.5,
        "last_activity": "2026-12-12T12:00:00+00:00",
        "restart_count": 0,
    }
    row.update(overrides)
    return row


# --- core --------------------------------------------------------------------


def test_capture_seals_and_verify_rejects_tamper() -> None:
    payload = {
        "rows": {
            "lead": {"name": "lead", "project": "demo", "status": "up"},
            "other": {"name": "other", "project": "other-proj", "status": "up"},
        },
        "missions": {"m1": {"id": "m1"}},
        "leases": {},
    }
    doc = capture(payload, name="s1", project="demo",
                  ps_rows=[_ps_row("lead")], taken_at="2026-12-12T12:00:00+00:00")
    assert doc["kind"] == "sabiroute-team-snapshot"
    assert set(doc["rows"]) == {"lead"}  # other project's rows excluded
    assert verify(doc) is doc
    tampered = copy.deepcopy(doc)
    tampered["rows"]["lead"]["status"] = "down"
    with pytest.raises(SnapshotRefused) as exc:
        verify(tampered)
    assert exc.value.code == "snapshot_digest_mismatch"


def test_canonical_ps_drops_volatile_fields() -> None:
    a = canonical_ps([_ps_row("lead", uptime_s=1.0)])
    b = canonical_ps([_ps_row("lead", uptime_s=999.0,
                              last_activity="2026-12-12T13:00:00+00:00")])
    assert a == b
    assert "uptime_s" not in a[0]


def test_diff_names_seat_field_and_membership_drift() -> None:
    payload = {"rows": {}, "missions": {"m1": {"id": "m1"}}, "leases": {}}
    doc = capture(payload, name="s", project="demo",
                  ps_rows=[_ps_row("lead"), _ps_row("impl")],
                  taken_at="2026-12-12T12:00:00+00:00")
    live_ps = [_ps_row("lead", restart_count=2), _ps_row("qa")]
    live_payload = {"rows": {}, "missions": {"m1": {"id": "m1", "status": "closed"}},
                    "leases": {"l1": {}}}
    result = diff_against(doc, live_ps=live_ps, live_payload=live_payload)
    assert result["clean"] is False
    text = "\n".join(result["drifts"])
    assert "'lead'" in text and "restart_count" in text
    assert "impl" in text and "missing" in text
    assert "qa" in text and "not in snapshot" in text
    assert "mission 'm1'" in text
    assert "lease 'l1'" in text


def test_restore_into_replaces_only_project_rows() -> None:
    payload = {
        "rows": {
            "lead": {"name": "lead", "project": "demo", "status": "down"},
            "extra": {"name": "extra", "project": "demo", "status": "up"},
            "other": {"name": "other", "project": "other-proj", "status": "up"},
        },
        "missions": {"m2": {"id": "m2"}},
        "leases": {"l2": {}},
    }
    snap_payload = {
        "rows": {
            "lead": {"name": "lead", "project": "demo", "status": "up"},
            "impl": {"name": "impl", "project": "demo", "status": "up"},
        },
        "missions": {"m1": {"id": "m1"}},
        "leases": {},
    }
    doc = capture(snap_payload, name="s", project="demo", ps_rows=[],
                  taken_at="2026-12-12T12:00:00+00:00")
    payload_copy = copy.deepcopy(payload)
    summary = restore_into(payload_copy, doc)
    assert summary["removed_seats"] == ["extra"]
    assert summary["reinstated_seats"] == ["impl"]
    assert payload_copy["rows"]["other"]["project"] == "other-proj"
    assert payload_copy["rows"]["lead"]["status"] == "up"
    assert set(payload_copy["missions"]) == {"m1"}
    assert payload_copy["leases"] == {}


# --- CLI: snapshot → mutate → restore → identical ps; drift named ------------


def _cli(h: Harness, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )


def _ps_canonical(h: Harness) -> list[dict]:
    return canonical_ps(h.daemon.ps())


def test_snapshot_mutate_restore_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="lead")
    up_default(h, name="impl")
    clock = h.clock.now
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Obj", clock=clock)
    missions.add_task("m1", "t1", "Work", clock=clock)
    leases = LeaseStore(h.daemon.store)
    lease = leases.acquire("m1", "t1", "impl", ttl_s=600, clock=clock)

    before = _ps_canonical(h)
    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(
        ["team", "snapshot", "take", "pre", "--json"], cli
    ) == 0
    take = json.loads(lines[-1])
    assert take["name"] == "pre"
    assert take["digest"]
    assert (h.daemon.options.state_dir / "snapshots" / "pre.json").exists()

    lines.clear()
    assert run_supervisor_verb(["team", "snapshot", "list", "--json"], cli) == 0
    assert json.loads(lines[-1])["snapshots"] == ["pre"]

    # check is clean right after take
    lines.clear()
    assert run_supervisor_verb(
        ["team", "snapshot", "check", "pre", "--json"], cli
    ) == 0
    assert json.loads(lines[-1])["clean"] is True

    # --- mutate: down a seat, close the mission, add a seat ----------
    h.daemon.down("impl")
    missions.transition("m1", "t1", "assigned", clock=clock, seat="impl")
    missions.transition("m1", "t1", "running", clock=clock)
    missions.transition(
        "m1", "t1", "completed", clock=clock,
        receipt_id="r" * 64, verified=True,
    )
    leases.release(lease.lease_id, "impl", clock=clock)
    up_default(h, name="qa")

    # restore-check on drifted state: non-zero, naming the drift.
    lines.clear()
    code = run_supervisor_verb(
        ["team", "snapshot", "check", "pre", "--json"], cli
    )
    assert code == cli_mod.EXIT_DEGRADED
    check = json.loads(lines[-1])
    assert check["clean"] is False
    drifts = "\n".join(check["drifts"])
    assert "impl" in drifts
    assert "qa" in drifts
    assert "mission 'm1'" in drifts

    # --- restore: ps identical to pre-mutation -----------------------
    lines.clear()
    assert run_supervisor_verb(
        ["team", "snapshot", "restore", "pre", "--json"], cli
    ) == 0
    summary = json.loads(lines[-1])
    assert summary["removed_seats"] == ["qa"]
    assert summary["reinstated_seats"] == []
    assert _ps_canonical(h) == before

    events = MissionStore(h.daemon.store).events()
    assert any(e["kind"] == "team.snapshot.restored" for e in events)

    lines.clear()
    assert run_supervisor_verb(
        ["team", "snapshot", "check", "pre", "--json"], cli
    ) == 0
    assert json.loads(lines[-1])["clean"] is True


def test_snapshot_restore_reinstates_removed_seat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="lead")
    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(["team", "snapshot", "take", "s1"], cli) == 0
    h.daemon.down("lead")
    lines.clear()
    assert run_supervisor_verb(
        ["team", "snapshot", "restore", "s1", "--json"], cli
    ) == 0
    assert h.daemon.store.get_row("lead").status == "up"


def test_snapshot_unknown_and_tampered_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="lead")
    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(["team", "snapshot", "check", "ghost"], cli) == 2
    assert lines[-1].startswith("snapshot_not_found:")

    assert run_supervisor_verb(["team", "snapshot", "take", "s1"], cli) == 0
    path = h.daemon.options.state_dir / "snapshots" / "s1.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["taken_at"] = "1970-01-01T00:00:00+00:00"
    path.write_text(json.dumps(doc), encoding="utf-8")
    lines.clear()
    assert run_supervisor_verb(["team", "snapshot", "check", "s1"], cli) == 2
    assert lines[-1].startswith("snapshot_digest_mismatch:")


def test_snapshot_project_constant() -> None:
    assert PROJECT == "demo"
