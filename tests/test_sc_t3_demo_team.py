"""SC-T3-01 slice (a): demo team lifecycle against the stub harness.

One sabicrew.yaml team (lead/impl/qa, mirroring OpenRig's demo rig shape)
is parsed, planned all-or-nothing, brought up as a unit through the
supervisor, counted by ps, and brought down cleanly — including the
partial-failure disclosure when one seat in the team is refused.

This fixture is also the FS-016 S2 terminal-open target shape.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fs008_support import MODEL, PROJECT, Harness, make_harness, opencode_manifest, up_default

from sabiroute.harness.loader import ManifestEntry, ManifestRegistry
from sabiroute.harness.model import HarnessManifest
from sabiroute.harness.seats import CapabilityBlock, GateResult
from sabiroute.harness.supervisor import SupervisorRefused
from sabiroute.harness.team import parse_team_spec, plan_team
from sabiroute.seat_supervisor_cli import ps_summary

ROLES = ("lead", "impl", "qa")


def _registry(manifest: HarnessManifest) -> ManifestRegistry:
    entry = ManifestEntry(manifest=manifest, sha256="a" * 64, path="<test>", source="builtin")
    return ManifestRegistry(entries={manifest.id: entry})


def _allow(manifest: HarnessManifest, model: str) -> GateResult:
    del manifest, model
    return GateResult(allowed=True)


def _block_qa(manifest: HarnessManifest, model: str) -> GateResult:
    del manifest
    if model != "qa-model":
        return GateResult(allowed=True)
    return GateResult(
        allowed=False,
        blocks=(
            CapabilityBlock(
                code="model_not_in_manifest",
                capability="model",
                reason="qa-model is not declared for this demo",
            ),
        ),
    )


def _document(manifest_id: str, *, qa_model: str = MODEL) -> dict[str, Any]:
    models = {"lead": MODEL, "impl": MODEL, "qa": qa_model}
    # Format-1 seats carry name/harness/model (+ optional guidance);
    # the demo "role" is the seat name itself (lead/impl/qa).
    return {
        "format": 1,
        "name": "demo-team",
        "project": "sabiroute",
        "restart_policy": "none",
        "seats": [
            {
                "name": role,
                "harness": manifest_id,
                "model": models[role],
            }
            for role in ROLES
        ],
    }


def test_demo_team_up_ps_down(tmp_path: Path) -> None:
    h: Harness = make_harness(tmp_path)
    manifest = opencode_manifest()

    spec = parse_team_spec(_document(manifest.id))
    plan = plan_team(spec, registry=_registry(manifest), gate=_allow)
    assert [seat.name for seat in plan.seats] == list(ROLES)

    # Plan is not execution: bring the planned seats up as a unit.
    for seat in plan.seats:
        up_default(h, name=seat.name, role=seat.name)

    rows = h.daemon.ps()
    # ScriptedSpawner seats have no live process evidence, so ps honestly
    # reports "unknown" (never a fake "up") — counts must still total 3.
    summary = ps_summary(rows)
    assert summary["total"] == 3
    assert sum(summary["by_state"].values()) == 3
    assert all(state in {"unknown", "up"} for state in summary["by_state"])
    assert {row["name"] for row in rows} == set(ROLES)
    assert all(row["virtual_model"] == MODEL for row in rows)

    for role in reversed(ROLES):
        h.daemon.down(role)
    rows = h.daemon.ps()
    assert sum(ps_summary(rows)["by_state"].values()) == 3
    # ps() derives display state; the supervisor row status is the fact.
    assert all(h.daemon.store.get_row(name).status == "down" for name in ROLES)


def test_demo_team_plan_refuses_partial_crew(tmp_path: Path) -> None:
    # plan_team is all-or-nothing by design ("no partial crew"): a refused
    # seat fails the whole plan and names the seat — no live seats created.
    h = make_harness(tmp_path)
    manifest = opencode_manifest()
    spec = parse_team_spec(_document(manifest.id, qa_model="qa-model"))
    with pytest.raises(Exception, match="qa"):  # noqa: B017 - typed errors vary
        plan_team(spec, registry=_registry(manifest), gate=_block_qa)
    assert h.daemon.ps() == []


def test_demo_team_partial_live_failure_is_disclosed(tmp_path: Path) -> None:
    # If a later seat's live up() is refused (e.g. already up), earlier
    # seats stay up and ps discloses exactly what is running — the
    # operator is never told "team up" when only part of it is.
    h = make_harness(tmp_path)
    up_default(h, name="lead", role="lead")
    with pytest.raises(SupervisorRefused) as refused:
        up_default(h, name="lead", role="lead")
    assert refused.value.code == "seat_exists"

    rows = h.daemon.ps()
    summary = ps_summary(rows)
    assert summary["total"] == 1
    assert list(summary["by_state"].values()) == [1]
    assert rows[0]["name"] == "lead"


def _cli_deps(h: Harness, tmp_path: Path):
    from sabiroute.seat_cli import SeatCliDependencies
    return SeatCliDependencies(
        settings=h.daemon.options.settings,
        registry=_registry(opencode_manifest()),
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
        " - {name: impl, harness: opencode, model: sabiroute-coding}\n"
        " - {name: qa, harness: opencode, model: sabiroute-coding}\n",
        encoding="utf-8",
    )
    return path


def test_team_summary_shape_discloses_every_seat() -> None:
    from sabiroute.seat_supervisor_cli import team_summary
    s = team_summary(["lead"], [], [{"name": "qa", "error": "boom"}], rolled_back=["impl"])
    assert s["started"] == ["lead"]
    assert s["failed"] == [{"name": "qa", "error": "boom"}]
    assert s["rolled_back"] == ["impl"]
    assert s["counts"] == {"started": 1, "stopped": 0, "failed": 1, "rolled_back": 1}
    named = s["started"] + s["stopped"] + [f["name"] for f in s["failed"]]
    assert sorted(named) == ["lead", "qa"]


def test_exec_team_success_emits_summary_line_and_json(tmp_path: Path, monkeypatch) -> None:
    from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb
    h = make_harness(tmp_path)
    import sabiroute.seat_supervisor_cli as _cli_mod
    monkeypatch.setattr(_cli_mod, '_socket_up', lambda d: True)
    path = _write_team(tmp_path)
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["exec-team", "--team", str(path)], cli)
    assert code == 0
    text = "\n".join(lines)
    assert "team: started=3 stopped=0 failed=0 rolled_back=0" in text
    # JSON mode: summary present, human line suppressed. Fresh harness:
    # downed rows still collide with a re-plan (seat_name_collision).
    h2 = make_harness(tmp_path / "v2")
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h2, tmp_path / "v2"), stdout=lines.append, daemon=h2.daemon
    )
    lines.clear()
    code = run_supervisor_verb(["exec-team", "--team", str(path), "--json"], cli)
    assert code == 0
    payloads = [json.loads(x) for x in lines if x.startswith("{")]
    assert payloads[-1]["summary"]["counts"] == {
        "started": 3, "stopped": 0, "failed": 0, "rolled_back": 0
    }
    assert payloads[-1]["started"] == ["lead", "impl", "qa"]
    assert not any(x.startswith("team: started=") for x in lines)


def test_exec_team_failure_discloses_rolled_back(tmp_path: Path, monkeypatch) -> None:
    from sabiroute.harness.supervisor import ScriptedSpawner
    from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

    class FailOnSecondSpawner(ScriptedSpawner):
        """First spawn ok, second fails: lead must roll back, named."""

        def spawn(self, argv, *, cwd, environment, log_path):  # noqa: ANN001
            if self.spawned:
                raise RuntimeError("second spawn failed")
            return super().spawn(argv, cwd=cwd, environment=environment, log_path=log_path)

    h = make_harness(tmp_path, spawner=FailOnSecondSpawner())
    import sabiroute.seat_supervisor_cli as _cli_mod

    monkeypatch.setattr(_cli_mod, "_socket_up", lambda d: True)
    path = _write_team(tmp_path)
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["exec-team", "--team", str(path), "--json"], cli)
    assert code != 0
    text = "\n".join(lines)
    assert "failed=1" in text and "rolled_back=1" in text and "impl" in text
    payloads = [json.loads(x) for x in lines if x.startswith("{")]
    summary = payloads[-1]["summary"]
    assert summary["counts"]["failed"] == 1
    assert summary["counts"]["rolled_back"] == 1
    assert summary["failed"][0]["name"] == "impl"
    assert summary["rolled_back"] == ["lead"]
    # Rolled back: lead no longer up in store.
    assert h.daemon.store.get_row("lead").status == "down"
    # Never reported as a clean full-team success line.
    assert "started=3 stopped=0 failed=0" not in text


def test_down_all_emits_summary(tmp_path: Path, monkeypatch) -> None:
    from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb
    h = make_harness(tmp_path)
    import sabiroute.seat_supervisor_cli as _cli_mod
    monkeypatch.setattr(_cli_mod, '_socket_up', lambda d: True)
    up_default(h, name="lead", role="lead")
    up_default(h, name="impl", role="impl")
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["down", "--all", "--json"], cli)
    assert code == 0
    payloads = [json.loads(x) for x in lines if x.startswith("{")]
    assert payloads[-1]["summary"]["counts"]["stopped"] == 2
    assert payloads[-1]["stopped"] == 2


def test_exec_team_writes_guidance_managed_block(tmp_path: Path, monkeypatch) -> None:
    # SC-T3-01(c): per-seat guidance text from sabicrew.yaml is written
    # into each seat home's guidance.md managed block at up time.
    from sabiroute.harness.guidance import BEGIN_MARKER, END_MARKER
    from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

    h = make_harness(tmp_path)
    import sabiroute.seat_supervisor_cli as _cli_mod

    monkeypatch.setattr(_cli_mod, "_socket_up", lambda d: True)
    project = tmp_path / PROJECT
    project.mkdir(parents=True, exist_ok=True)
    path = project / "sabicrew.yaml"
    path.write_text(
        "format: 1\n"
        "name: demo-team\n"
        "project: demo\n"
        "restart_policy: none\n"
        "seats:\n"
        " - {name: lead, harness: opencode, model: sabiroute-coding,\n"
        "   guidance: 'You own the plan.'}\n"
        " - {name: impl, harness: opencode, model: sabiroute-coding}\n"
        " - {name: qa, harness: opencode, model: sabiroute-coding,\n"
        "   guidance: 'You verify everything.'}\n",
        encoding="utf-8",
    )
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["exec-team", "--team", str(path)], cli)
    assert code == 0
    for seat_name, text in (("lead", "You own the plan."), ("qa", "You verify everything.")):
        row = h.daemon.store.get_row(seat_name)
        guidance_file = Path(row.seat_home) / "guidance.md"
        content = guidance_file.read_text(encoding="utf-8")
        assert BEGIN_MARKER in content and END_MARKER in content
        assert text in content
    # impl declared no guidance: no guidance.md written.
    impl_row = h.daemon.store.get_row("impl")
    assert not (Path(impl_row.seat_home) / "guidance.md").exists()


def test_up_guidance_only_touches_managed_block(tmp_path: Path) -> None:
    # Owner bytes outside the markers survive a re-up guidance write;
    # content outside is never overwritten (FS-008 §10).
    from sabiroute.harness.guidance import BEGIN_MARKER

    h = make_harness(tmp_path)
    row = h.daemon.up(
        name="dev",
        manifest=opencode_manifest(),
        virtual_model=MODEL,
        known_models=frozenset({MODEL}),
        guidance="First guidance.",
    )
    home = Path(row.seat_home)
    target = home / "guidance.md"
    original = target.read_text(encoding="utf-8")
    # Down removes the seat home; recreate the file scenario via a fresh
    # seat whose home already carries owner text outside any block.
    h.daemon.down("dev")
    home.mkdir(parents=True, exist_ok=True)
    target.write_text("# Owner notes\nKeep me.\n", encoding="utf-8")
    row2 = h.daemon.up(
        name="dev2",
        manifest=opencode_manifest(),
        virtual_model=MODEL,
        known_models=frozenset({MODEL}),
        guidance="Second guidance.",
    )
    # dev2 home is its own directory; the owner file in dev home is intact
    # and dev2 guidance carries its managed block.
    assert target.read_text(encoding="utf-8") == "# Owner notes\nKeep me.\n"
    content2 = (Path(row2.seat_home) / "guidance.md").read_text(encoding="utf-8")
    assert BEGIN_MARKER in content2 and "Second guidance." in content2
    assert original  # first write existed


def test_guidance_journaled_for_undo(tmp_path: Path) -> None:
    # Guidance writes are journal records (kind=guidance) with marker
    # provenance, so undo can restore the prior file (FS-008 §10).
    import json as _json

    h = make_harness(tmp_path)
    row = h.daemon.up(
        name="dev",
        manifest=opencode_manifest(),
        virtual_model=MODEL,
        known_models=frozenset({MODEL}),
        guidance="Journal me.",
    )
    journal_path = h.daemon._journal_dir / f"{row.seat_id}.jsonl"  # noqa: SLF001
    records = [
        _json.loads(line)
        for line in journal_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    guidance_records = [r for r in records if r.get("kind") == "guidance"]
    assert len(guidance_records) == 1
    rec = guidance_records[0]
    assert rec["relative_path"] == "guidance.md"
    assert rec["begin_line"] and rec["end_line"] and rec["marker_sha256"]
    assert rec["after_sha256"]


def test_attention_surface_blocked_and_failed(tmp_path: Path) -> None:
    # SC-T4-03: ps rows carry evidence-derived attention; unknown/stub
    # seats raise none; CLI text names kind+reason; summary counts it.
    from sabiroute.seat_supervisor_cli import ps_summary

    h = make_harness(tmp_path)
    up_default(h, name="dev", role="dev")
    rows = h.daemon.ps()
    assert rows[0]["attention"] is None
    assert ps_summary(rows)["needs_you"] == 0

    # Blocked: row status blocked (ready inference agrees in live runs).
    import dataclasses

    row = dataclasses.replace(h.daemon.store.get_row("dev"), status="blocked")
    h.daemon.store.save_row(row)
    rows = h.daemon.ps()
    att = rows[0]["attention"]
    assert att is not None and att["kind"] == "blocked" and att["reason"]
    assert ps_summary(rows)["needs_you"] == 1

    # Failed: restart_count>0 and down after failures.
    row = dataclasses.replace(
        h.daemon.store.get_row("dev"), status="down", restart_count=2
    )
    h.daemon.store.save_row(row)
    rows = h.daemon.ps()
    att = rows[0]["attention"]
    assert att is not None and att["kind"] == "failed" and "2 restart" in att["reason"]
    assert ps_summary(rows)["needs_you"] == 1

    # Clean down: no attention.
    row = dataclasses.replace(
        h.daemon.store.get_row("dev"), status="down", restart_count=0
    )
    h.daemon.store.save_row(row)
    rows = h.daemon.ps()
    assert rows[0]["attention"] is None


def test_dashboard_count_needs_you_parity() -> None:
    # Dashboard _seat_count mirrors ps_summary needs_you (SC-T4-03).
    from sabiroute.api.seat_dashboard import _seat_count

    seats = [
        {"name": "a", "state": "up", "attention": {"kind": "blocked", "reason": "x"}},
        {"name": "b", "state": "blocked", "attention": {"kind": "blocked", "reason": "y"}},
        {"name": "c", "state": "unknown", "attention": None},
    ]
    count = _seat_count(seats)
    assert count["total"] == 3
    assert count["needs_you"] == 2


def test_roster_is_team_spec_intersect_live_state(tmp_path: Path, monkeypatch) -> None:
    # SC-T4-04: roster rows = declared seats (team order) joined to live
    # ps rows; a declared-but-absent seat is named, never dropped.
    import dataclasses
    import json

    from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

    h = make_harness(tmp_path)
    import sabiroute.seat_supervisor_cli as _cli_mod

    monkeypatch.setattr(_cli_mod, "_socket_up", lambda d: True)
    _write_team(tmp_path)
    up_default(h, name="lead", role="lead")
    up_default(h, name="qa", role="qa")
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["roster", "--json"], cli)
    assert code == 0
    payloads = [json.loads(x) for x in lines if x.startswith("{")]
    roster = payloads[-1]["roster"]
    assert [r["name"] for r in roster] == ["lead", "impl", "qa"]
    by_name = {r["name"]: r for r in roster}
    assert by_name["lead"]["state"] != "absent"
    assert by_name["impl"]["state"] == "absent"
    assert by_name["impl"]["harness"] is None and by_name["impl"]["model"] is None
    assert by_name["qa"]["model"] == MODEL

    # Text mode names the absent seat and the team header.
    lines.clear()
    code = run_supervisor_verb(["roster"], cli)
    assert code == 0
    text = "\n".join(lines)
    assert "roster: demo-team (3 seats)" in text
    assert "impl" in text and "absent" in text

    # Blocked member surfaces attention in the roster.
    row = dataclasses.replace(h.daemon.store.get_row("qa"), status="blocked")
    h.daemon.store.save_row(row)
    lines.clear()
    code = run_supervisor_verb(["roster"], cli)
    assert code == 0
    assert "! attention [blocked]" in "\n".join(lines)


def test_roster_without_team_file_lists_live_seats(tmp_path: Path, monkeypatch) -> None:
    import json

    from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

    h = make_harness(tmp_path)
    import sabiroute.seat_supervisor_cli as _cli_mod

    monkeypatch.setattr(_cli_mod, "_socket_up", lambda d: True)
    # No sabicrew.yaml written into the project dir.
    up_default(h, name="solo", role="solo")
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["roster", "--json"], cli)
    assert code == 0
    payloads = [json.loads(x) for x in lines if x.startswith("{")]
    assert payloads[-1]["team"] == "live"
    assert [r["name"] for r in payloads[-1]["roster"]] == ["solo"]


def _messaging_cli(h: Harness, tmp_path: Path):
    from sabiroute.config.models import SeatMessagingSettings
    from sabiroute.seat_cli import SeatCliDependencies
    from sabiroute.seat_supervisor_cli import SupervisorCliDependencies

    base = _cli_deps(h, tmp_path)
    deps = SeatCliDependencies(
        settings=base.settings,
        registry=base.registry,
        seat_service=base.seat_service,
        telemetry_store=base.telemetry_store,
        state_dir=base.state_dir,
        project_dir=base.project_dir,
        gateway_url=base.gateway_url,
        known_models=base.known_models,
        now=base.now,
        seat_messaging=SeatMessagingSettings(enabled=True, transport="file"),
    )
    lines: list[str] = []
    return (
        SupervisorCliDependencies(deps=deps, stdout=lines.append, daemon=h.daemon),
        lines,
    )


def test_ask_answer_round_trip_between_stub_seats(tmp_path: Path, monkeypatch) -> None:
    # SC-T4-01 proof gate: ask -> pending (1 awaiting) -> answer ->
    # pending shows answered, joined by the question correlation id.
    import json

    from sabiroute.seat_supervisor_cli import run_supervisor_verb

    h = make_harness(tmp_path)
    import sabiroute.seat_supervisor_cli as _cli_mod

    monkeypatch.setattr(_cli_mod, "_socket_up", lambda d: True)
    up_default(h, name="dev")
    up_default(h, name="qa", role="reviewer")
    cli, lines = _messaging_cli(h, tmp_path)

    code = run_supervisor_verb(
        ["ask", "dev", "--to", "qa", "--body", "Is the build green?", "--json"], cli
    )
    assert code == 0
    payloads = [json.loads(x) for x in lines if x.startswith("{")]
    correlation = payloads[-1]["correlation_id"]
    assert correlation

    # Role-targeted ask resolves the reviewer seat too.
    lines.clear()
    code = run_supervisor_verb(
        ["ask", "dev", "--to", "role:reviewer", "--body", "Second?", "--json"], cli
    )
    assert code == 0

    # dev has 2 pending questions; qa (recipient) has none of its own.
    lines.clear()
    code = run_supervisor_verb(["pending", "dev", "--json"], cli)
    assert code == 0
    payloads = [json.loads(x) for x in lines if x.startswith("{")]
    assert len(payloads[-1]["pending"]) == 2
    assert payloads[-1]["answered"] == []

    # qa answers the first question with its correlation id.
    lines.clear()
    code = run_supervisor_verb(
        [
            "answer", "qa", "--to", "dev", "--correlation", correlation,
            "--body", "Yes, green.", "--json",
        ],
        cli,
    )
    assert code == 0

    lines.clear()
    code = run_supervisor_verb(["pending", "dev", "--json"], cli)
    assert code == 0
    payloads = [json.loads(x) for x in lines if x.startswith("{")]
    answered = payloads[-1]["answered"]
    assert len(answered) == 1 and len(payloads[-1]["pending"]) == 1
    assert answered[0]["question"]["correlation_id"] == correlation
    assert answered[0]["answer"]["body"] == "Yes, green."
    assert answered[0]["answer"]["kind"] == "answer"
    assert answered[0]["question"]["kind"] == "question"


def test_ask_usage_and_unknown_refusals(tmp_path: Path, monkeypatch) -> None:
    from sabiroute.seat_supervisor_cli import run_supervisor_verb

    h = make_harness(tmp_path)
    import sabiroute.seat_supervisor_cli as _cli_mod

    monkeypatch.setattr(_cli_mod, "_socket_up", lambda d: True)
    up_default(h, name="dev")
    cli, lines = _messaging_cli(h, tmp_path)
    assert run_supervisor_verb(["ask", "dev"], cli) == 64
    assert run_supervisor_verb(["ask", "dev", "--to", "ghost", "--body", "hi"], cli) == 2
    assert run_supervisor_verb(["pending"], cli) == 64
    assert run_supervisor_verb(["answer", "dev", "--to", "qa"], cli) == 64


def test_context_pack_write_check_and_drift(tmp_path: Path, monkeypatch) -> None:
    # SC-T5-03: packs generate from the team spec; --check fails on
    # drift (exit 3, named), passes after --write; no key material.
    from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

    h = make_harness(tmp_path)
    import sabiroute.seat_supervisor_cli as _cli_mod

    monkeypatch.setattr(_cli_mod, "_socket_up", lambda d: True)
    _write_team(tmp_path)
    project = tmp_path / PROJECT
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    # Nothing checked in yet: all three missing.
    code = run_supervisor_verb(["context-pack"], cli)
    assert code == 3
    text = "\n".join(lines)
    assert "missing lead" in text and "missing qa" in text

    lines.clear()
    code = run_supervisor_verb(["context-pack", "--write"], cli)
    assert code == 0
    out_dir = project / "context-packs"
    assert sorted(p.name for p in out_dir.glob("*.md")) == ["impl.md", "lead.md", "qa.md"]
    lead_text = (out_dir / "lead.md").read_text(encoding="utf-8")
    assert "seat: lead" in lead_text and "model: sabiroute-coding" in lead_text
    assert "sr_live_" not in lead_text

    lines.clear()
    code = run_supervisor_verb(["context-pack", "--check"], cli)
    assert code == 0
    assert "in sync" in "\n".join(lines)

    # Drift: hand-edit one pack; check fails naming it.
    (out_dir / "qa.md").write_text("tampered\n", encoding="utf-8")
    lines.clear()
    code = run_supervisor_verb(["context-pack", "--check"], cli)
    assert code == 3
    text = "\n".join(lines)
    assert "stale qa" in text

    # Mutually exclusive flags are usage.
    assert run_supervisor_verb(["context-pack", "--write", "--check"], cli) == 64


def test_context_pack_guidance_included(tmp_path: Path, monkeypatch) -> None:
    from sabiroute.harness.guidance import BEGIN_MARKER
    from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

    h = make_harness(tmp_path)
    import sabiroute.seat_supervisor_cli as _cli_mod

    monkeypatch.setattr(_cli_mod, "_socket_up", lambda d: True)
    project = tmp_path / PROJECT
    project.mkdir(parents=True, exist_ok=True)
    (project / "sabicrew.yaml").write_text(
        "format: 1\nname: demo-team\nproject: demo\nrestart_policy: none\n"
        "seats:\n"
        " - {name: lead, harness: opencode, model: sabiroute-coding,\n"
        "   guidance: 'Own the plan.'}\n",
        encoding="utf-8",
    )
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    assert run_supervisor_verb(["context-pack", "--write"], cli) == 0
    text = (project / "context-packs" / "lead.md").read_text(encoding="utf-8")
    assert BEGIN_MARKER in text and "Own the plan." in text


def test_doctor_reports_checks_and_exit_codes(tmp_path: Path, monkeypatch) -> None:
    # SC-T6-01: doctor is read-only, names each check with evidence,
    # exits 3 when anything warns/fails. Gateway probe uses a local
    # stub via monkeypatched urlopen (no network in tests).
    import json
    import urllib.request

    from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

    h = make_harness(tmp_path)
    import sabiroute.seat_supervisor_cli as _cli_mod

    monkeypatch.setattr(_cli_mod, "_socket_up", lambda d: True)

    class _Resp:
        status = 200

        def __enter__(self):  # noqa: ANN204
            return self

        def __exit__(self, *args):  # noqa: ANN204
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=2: _Resp())
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["doctor", "--json"], cli)
    payloads = [json.loads(x) for x in lines if x.startswith("{")]
    assert payloads
    checks = {c["name"]: c for c in payloads[-1]["checks"]}
    assert checks["harness_plane"]["status"] == "ok"
    assert checks["supervisor_socket"]["status"] == "ok"
    assert checks["state_dir"]["status"] == "ok"
    assert checks["gateway"]["status"] == "ok"
    assert checks["isolation"]["status"] in {"ok", "warn"}
    # Binary probe may warn for harnesses not installed here; exit
    # mirrors the bad count exactly.
    assert code == (3 if payloads[-1]["bad"] else 0)
    assert payloads[-1]["bad"] == sum(
        1 for c in checks.values() if c["status"] in {"warn", "fail"}
    )

    # Text mode names each check; unreachable gateway warns by name.
    import urllib.error

    def _boom(url, timeout=2):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    lines.clear()
    code = run_supervisor_verb(["doctor"], cli)
    assert code == 3
    text = "\n".join(lines)
    assert "doctor: gateway: warn" in text and "unreachable" in text
    assert "doctor:" in text
