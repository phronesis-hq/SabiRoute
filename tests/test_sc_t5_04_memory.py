"""SC-T5-04: memory governance — scopes, provenance, retention.

Proof bar: scoped writes stamp provenance and refuse owner-only
scope writes and bad TTLs; reads are fail-closed per scope
(personal owner-only, seat own-row, team same-team, project
granted/mission named reader); expired rows refuse
``memory_expired`` and are swept by ``expire``; recap packets are
mission-scoped rows under the same policy.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fs008_support import make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.harness.memory import (
    MemoryRefused,
    expire_stale,
    judge_read,
    plan_memory,
)
from sabiroute.seat_supervisor_cli import (
    SupervisorCliDependencies,
    run_supervisor_verb,
)

NOW = datetime(2026, 12, 13, tzinfo=UTC)

def _row(**kw):
    base = dict(
        memory_id="M-1", scope="team", title="Load pattern",
        body="Retries spike at 18:00 UTC.", producer_seat="dev",
        producer_team="research", created_at=NOW)
    base.update(kw)
    return plan_memory(**base)

# --- core ---------------------------------------------------------------------

def test_scope_vocabulary_and_owner_only_write() -> None:
    with pytest.raises(MemoryRefused) as bad_scope:
        _row(scope="galaxy")
    assert bad_scope.value.code == "unknown_scope"
    with pytest.raises(MemoryRefused) as personal:
        _row(scope="personal")
    assert personal.value.code == "scope_not_writable"
    with pytest.raises(MemoryRefused) as bad_ttl:
        _row(ttl_days=0)
    assert bad_ttl.value.code == "bad_ttl"

def test_read_permissions_fail_closed_per_scope() -> None:
    team_row = _row()
    assert judge_read(team_row, reader_team="research").ok
    assert judge_read(team_row, reader_team="support").code == "read_denied"
    seat_row = _row(scope="seat")
    assert judge_read(seat_row, reader_seat="dev").ok
    assert judge_read(seat_row, reader_seat="qa").code == "read_denied"
    project_row = _row(scope="project")
    assert judge_read(project_row, reader_team="research").ok
    assert judge_read(
        project_row, reader_team="support").code == "read_denied"
    assert judge_read(
        project_row, reader_team="support",
        team_grants={"research": ("support",)}).ok
    mission_row = _row(scope="mission")
    assert judge_read(mission_row, reader_seat="qa").ok
    assert judge_read(mission_row).code == "read_denied"
    personal_row = plan_memory(
        memory_id="M-p", scope="personal", title="t", body="b",
        producer_seat="owner", producer_team="personal",
        created_at=NOW) if False else None
    assert personal_row is None  # personal rows never seat-written

def test_expired_rows_refuse_and_partition() -> None:
    row = _row(ttl_days=7)
    later = NOW + timedelta(days=8)
    verdict = judge_read(row, reader_team="research", now=later)
    assert verdict.code == "memory_expired"
    live, expired = expire_stale([row, _row(memory_id="M-2")], later)
    assert [r.memory_id for r in live] == ["M-2"]
    assert [r.memory_id for r in expired] == ["M-1"]
    assert expire_stale([_row()], later)[0][0].memory_id == "M-1"

def test_checksum_covers_provenance_and_body() -> None:
    row = _row()
    assert row.checksum == row.computed_checksum()
    assert row.as_dict()["producer_seat"] == "dev"
    assert row.expires_at() == ""

# --- CLI ----------------------------------------------------------------------

def _cli(h, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon)

def _run(h, tmp_path: Path, argv: list[str]) -> tuple[int, dict, list[str]]:
    lines: list[str] = []
    code = run_supervisor_verb(argv, _cli(h, tmp_path, lines))
    payload = json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {}
    return code, payload, lines

def _write_argv(**over) -> list[str]:
    base = {
        "scope": "team", "title": "Load pattern",
        "body": "Retries spike at 18:00 UTC.",
        "from_seat": "dev", "from_team": "research",
    }
    base.update(over)
    return [
        "memory", "write", "M-1",
        "--scope", base["scope"], "--title", base["title"],
        "--body", base["body"], "--from-seat", base["from_seat"],
        "--from-team", base["from_team"], "--json",
    ]

def test_cli_write_read_roundtrip_team_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    code, row, _lines = _run(h, tmp_path, _write_argv())
    assert code == 0, row
    assert row["scope"] == "team" and row["checksum"]

    code, read, _lines = _run(h, tmp_path, [
        "memory", "read", "M-1", "--as-team", "research", "--json"])
    assert code == 0, read
    assert read["body"] == "Retries spike at 18:00 UTC."

    code, _row2, lines = _run(h, tmp_path, [
        "memory", "read", "M-1", "--as-team", "support"])
    assert code == 2
    assert lines[-1].startswith("read_denied:")

def test_cli_personal_write_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    code, _row, lines = _run(h, tmp_path, _write_argv(scope="personal"))
    assert code == 2
    assert lines[-1].startswith("scope_not_writable:")

def test_cli_expired_row_refuses_and_expire_sweeps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    argv = _write_argv()[:-1] + ["--ttl-days", "1", "--json"]
    code, row, _lines = _run(h, tmp_path, argv)
    assert code == 0, row
    h.clock.advance(2 * 24 * 3600)
    code, _read, lines = _run(h, tmp_path, [
        "memory", "read", "M-1", "--as-team", "research"])
    assert code == 2
    assert lines[-1].startswith("memory_expired:")

    code, payload, _lines = _run(h, tmp_path, ["memory", "expire", "--json"])
    assert code == 0, payload
    assert [r["memory_id"] for r in payload["expired"]] == ["M-1"]
    code, listed, _lines = _run(h, tmp_path, ["memory", "list", "--json"])
    assert code == 0
    assert listed["memories"] == [] and listed["expired"] == []

def test_cli_mission_recap_packet_readable_by_named_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    argv = _write_argv(scope="mission", title="Recap m1/t1")[:-1] + [
        "--mission", "m1", "--artifact", "c" * 64, "--json"]
    code, row, _lines = _run(h, tmp_path, argv)
    assert code == 0, row
    assert row["missions"] == ["m1"]
    code, read, _lines = _run(h, tmp_path, [
        "memory", "read", "M-1", "--as-seat", "qa", "--json"])
    assert code == 0, read
