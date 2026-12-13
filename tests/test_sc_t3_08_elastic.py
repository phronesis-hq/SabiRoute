"""SC-T3-08: elastic team — fork / grow / shrink at runtime.

Proof bar: a grown seat appears in the roster and completes a
queued task; a shrunk seat drains (running task / live lease refuse
``seat_busy`` naming the blocker) then exits cleanly; the spec diff
matches the live roster exactly. Everything runs on the injected
harness fakes (ScriptedSpawner, fixed clock) — no processes, no
wall clock.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fs008_support import MODEL, PROJECT, Harness, make_harness, opencode_manifest, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.harness.elastic import (
    ElasticRefused,
    busy_blockers,
    plan_fork,
    plan_grow,
    require_idle,
    spec_roster_diff,
)
from sabiroute.harness.leases import LeaseStore
from sabiroute.harness.loader import ManifestEntry, ManifestRegistry
from sabiroute.harness.missions import MissionStore
from sabiroute.harness.team import parse_team_spec
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


# --- core: plan_grow / plan_fork / busy guards / diff ------------------------


def _rows(*statuses: tuple[str, str]) -> list[dict]:
    return [{"name": n, "status": s} for n, s in statuses]


def test_plan_grow_skips_live_and_stopped_order(tmp_path: Path) -> None:
    spec = parse_team_spec(
        {
            "format": 1,
            "name": "t",
            "project": "demo",
            "seats": [
                {"name": "lead", "harness": "opencode", "model": MODEL},
                {"name": "impl", "harness": "opencode", "model": MODEL,
                 "budget": {"usd": "5.00"}, "guidance": "do it"},
                {"name": "qa", "harness": "opencode", "model": MODEL},
            ],
        }
    )
    rows = _rows(("lead", "up"), ("impl", "down"))
    grown = plan_grow(spec.seats, rows, count=2)
    assert [g.name for g in grown] == ["impl", "qa"]
    assert grown[0].budget_usd == "5.00"
    assert grown[0].guidance == "do it"
    assert grown[0].source == "plan"
    assert plan_grow(spec.seats, _rows(("lead", "up"), ("impl", "up"), ("qa", "up"))) == []


def test_plan_fork_clones_live_row_and_refuses_duplicates() -> None:
    src = {
        "name": "lead", "status": "up", "manifest_id": "opencode",
        "virtual_model": MODEL, "permission_profile": "ask",
        "budget_usd": "3.50", "cwd": "/tmp/x", "restart_policy": "none",
    }
    rows = [src]
    fork = plan_fork(src, "lead-2", rows=rows)
    assert fork.harness == "opencode"
    assert fork.model == MODEL
    assert fork.permission_profile == "ask"
    assert fork.budget_usd == "3.50"
    assert fork.source == "fork:lead"
    with pytest.raises(ElasticRefused) as exc:
        plan_fork(src, "lead", rows=rows)
    assert exc.value.code == "seat_exists"
    with pytest.raises(ElasticRefused) as exc:
        plan_fork({**src, "status": "down"}, "lead-2", rows=rows)
    assert exc.value.code == "source_not_live"


def test_busy_blockers_lease_and_running_task() -> None:
    leases = [
        {"holder": "dev", "lease_id": "l1", "task_id": "t1",
         "mission_id": "m1", "expires_at": "2026-12-12T13:00:00+00:00"},
        {"holder": "dev", "lease_id": "l2", "task_id": "t2",
         "mission_id": "m1", "expires_at": "2026-12-12T11:00:00+00:00",
         "released_at": "2026-12-12T11:30:00+00:00"},
        {"holder": "other", "lease_id": "l3", "task_id": "t3",
         "mission_id": "m1", "expires_at": "2026-12-12T13:00:00+00:00"},
    ]
    missions = [
        {"mission": {"id": "m1"}, "tasks": [
            {"id": "t1", "seat": "dev", "status": "running"},
            {"id": "t4", "seat": "dev", "status": "completed"},
        ]},
    ]
    blockers = busy_blockers(
        "dev", leases=leases, missions=missions,
        now_iso="2026-12-12T12:00:00+00:00",
    )
    assert len(blockers) == 2
    assert any("l1" in b and "t1" in b for b in blockers)
    assert any("t1" in b for b in blockers)
    with pytest.raises(ElasticRefused) as exc:
        require_idle("dev", leases=leases, missions=missions,
                     now_iso="2026-12-12T12:00:00+00:00")
    assert exc.value.code == "seat_busy"
    assert "l1" in exc.value.reason and "t1" in exc.value.reason
    expired = [{**leases[0], "expires_at": "2026-12-12T11:00:00+00:00"}]
    assert busy_blockers(
        "dev", leases=expired, missions=[],
        now_iso="2026-12-12T12:00:00+00:00",
    ) == []


def test_spec_roster_diff_matches_live_roster() -> None:
    rows = _rows(("lead", "up"), ("qa", "up"), ("old", "down"))
    diff = spec_roster_diff(["lead", "impl", "qa"], rows)
    assert diff["in_both"] == ["lead", "qa"]
    assert diff["in_spec_not_live"] == ["impl"]
    assert diff["live_not_in_spec"] == []


# --- CLI: grow -> complete queued task; shrink drains; diff ------------------


def _cli_deps(h: Harness, tmp_path: Path) -> SeatCliDependencies:
    manifest = opencode_manifest()
    registry = ManifestRegistry(
        entries={
            manifest.id: ManifestEntry(
                manifest=manifest, sha256="a" * 64, path="<test>", source="builtin"
            )
        }
    )
    return SeatCliDependencies(
        settings=h.daemon.options.settings,
        registry=registry,
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=tmp_path / "state",
        project_dir=tmp_path / PROJECT,
        gateway_url="http://127.0.0.1:8000",
        known_models=frozenset({MODEL}),
        now=h.clock.now,
    )


def _write_team(tmp_path: Path) -> Path:
    project = tmp_path / PROJECT
    project.mkdir(parents=True, exist_ok=True)
    path = project / "sabicrew.yaml"
    path.write_text(
        "format: 1\n"
        "name: demo-team\n"
        "project: demo\n"
        "restart_policy: none\n"
        "seats:\n"
        " - {name: lead, harness: opencode, model: sabiroute-coding}\n"
        " - {name: impl, harness: opencode, model: sabiroute-coding}\n",
        encoding="utf-8",
    )
    return path


def _cli(h: Harness, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )


def _mission_events(h: Harness) -> list[dict]:
    return MissionStore(h.daemon.store).events()


def test_grow_then_queued_task_completes_and_diff_agrees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    path = _write_team(tmp_path)
    up_default(h, name="lead")
    clock = h.clock.now
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Ship it", clock=clock)
    missions.add_task("m1", "t1", "Build the thing", clock=clock)

    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(
        ["team", "diff", "--team", str(path), "--json"], cli
    ) == 0
    diff = json.loads(lines[-1])
    assert diff["in_spec_not_live"] == ["impl"]
    assert diff["live_not_in_spec"] == []

    lines.clear()
    assert run_supervisor_verb(
        ["team", "grow", "--team", str(path), "--json"], cli
    ) == 0
    payload = json.loads(lines[-1])
    assert [r["name"] for r in payload["grown"]] == ["impl"]
    roster = [r.name for r in h.daemon.store.list_rows(PROJECT)
              if r.status not in ("stopped", "down")]
    assert "impl" in roster
    assert any(e["kind"] == "team.grown" and "impl" in (e["detail"] or "")
               for e in _mission_events(h))

    leases = LeaseStore(h.daemon.store)
    lease = leases.acquire("m1", "t1", "impl", ttl_s=600, clock=clock)
    assert lease.holder == "impl"
    missions.transition("m1", "t1", "assigned", clock=clock, seat="impl")
    missions.transition("m1", "t1", "running", clock=clock)
    done = missions.transition(
        "m1", "t1", "completed", clock=clock,
        receipt_id="r" * 64, verified=True,
    )
    assert done.status == "completed" and done.receipt_id == "r" * 64
    leases.release(lease.lease_id, "impl", clock=clock)

    lines.clear()
    assert run_supervisor_verb(
        ["team", "diff", "--team", str(path), "--json"], cli
    ) == 0
    diff = json.loads(lines[-1])
    assert diff["in_spec_not_live"] == []
    assert diff["in_both"] == ["impl", "lead"]


def test_fork_joins_roster_without_spec_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    _write_team(tmp_path)
    up_default(h, name="lead")
    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(
        ["team", "fork", "lead", "lead-2", "--json"], cli
    ) == 0
    row = json.loads(lines[-1])
    assert row["name"] == "lead-2"
    assert row["manifest_id"] == "opencode"
    assert row["virtual_model"] == MODEL
    assert any(e["kind"] == "team.forked" for e in _mission_events(h))
    lines.clear()
    assert run_supervisor_verb(["team", "fork", "lead", "lead"], cli) == 2
    assert lines[-1].startswith("seat_exists:")


def test_shrink_busy_refuses_then_drains(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    _write_team(tmp_path)
    up_default(h, name="lead")
    up_default(h, name="impl")
    clock = h.clock.now
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Obj", clock=clock)
    missions.add_task("m1", "t1", "Work", clock=clock)
    leases = LeaseStore(h.daemon.store)
    lease = leases.acquire("m1", "t1", "impl", ttl_s=600, clock=clock)
    missions.transition("m1", "t1", "assigned", clock=clock, seat="impl")
    missions.transition("m1", "t1", "running", clock=clock)

    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(["team", "shrink", "impl"], cli) == 2
    assert lines[-1].startswith("seat_busy:")
    assert lease.lease_id in lines[-1]
    assert "t1" in lines[-1]
    assert h.daemon.store.get_row("impl").status not in ("stopped", "down")

    missions.transition(
        "m1", "t1", "completed", clock=clock,
        receipt_id="r" * 64, verified=True,
    )
    leases.release(lease.lease_id, "impl", clock=clock)
    lines.clear()
    assert run_supervisor_verb(["team", "shrink", "impl", "--json"], cli) == 0
    stopped = json.loads(lines[-1])
    assert stopped["status"] in ("stopped", "down")
    assert any(e["kind"] == "team.shrunk" for e in _mission_events(h))


def test_shrink_released_and_expired_never_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    _write_team(tmp_path)
    up_default(h, name="impl")
    clock = h.clock.now
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Obj", clock=clock)
    missions.add_task("m1", "t1", "Work", clock=clock)
    leases = LeaseStore(h.daemon.store)
    lease = leases.acquire("m1", "t1", "impl", ttl_s=600, clock=clock)
    leases.release(lease.lease_id, "impl", clock=clock)
    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(["team", "shrink", "impl"], cli) == 0
    assert h.daemon.store.get_row("impl").status in ("stopped", "down")
    lines.clear()
    assert run_supervisor_verb(["team", "shrink", "ghost"], cli) == 2
    assert lines[-1].startswith("seat_not_found:")


def test_grow_nothing_left_refuses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    path = _write_team(tmp_path)
    up_default(h, name="lead")
    up_default(h, name="impl")
    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(["team", "grow", "--team", str(path)], cli) == 2
    assert lines[-1].startswith("nothing_to_grow:")


def test_team_usage_and_expired_lease_core() -> None:
    assert busy_blockers(
        "dev",
        leases=[{"holder": "dev", "lease_id": "x", "task_id": "t",
                 "mission_id": "m", "expires_at": "2026-01-01T00:00:00+00:00",
                 "state": "expired"}],
        missions=[],
        now_iso="2026-12-12T12:00:00+00:00",
    ) == []
    assert (NOW + timedelta(seconds=1)).isoformat() > NOW.isoformat()
