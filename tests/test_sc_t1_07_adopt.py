"""SC-T1-07: adopt/preflight — discover existing sessions read-only.

Proof bar: a fixture session (live owned row) is discovered and
adoptable in test; foreign/ambiguous sessions refuse with named
reasons; discover sends no input to any session (list-sessions only,
asserted on the runner's argv). Preflight never mutates the store.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fs008_support import make_harness, up_default

from sabiroute.harness.supervisor import (
    SupervisorRefused,
    discover_sessions,
    verdict_for_session,
)


def _fake_runner(names: list[str], calls: list[list[str]]):
    def runner(argv, **kw):
        calls.append(list(argv))
        assert argv[:2] == ["tmux", "list-sessions"]
        assert not any(a in argv for a in ("send-keys", "new-session"))
        return SimpleNamespace(returncode=0, stdout="\n".join(names) + "\n")
    return runner

def test_discover_classifies_ours_and_foreign_sends_no_input() -> None:
    calls: list[list[str]] = []
    payload = discover_sessions(
        _fake_runner(["sabiroute-proj-dev", "personal-shell"], calls),
        project="proj",
    )
    assert payload["tmux_available"] is True
    assert payload["ours"] == ["sabiroute-proj-dev"]
    assert payload["foreign"] == ["personal-shell"]
    assert verdict_for_session("sabiroute-proj-dev", payload) == "ours"
    assert verdict_for_session("personal-shell", payload) == "foreign"
    assert verdict_for_session("nope", payload) == "absent"
    assert len(calls) == 1

def test_discover_tmux_missing_is_honest_empty() -> None:
    def runner(argv, **kw):
        raise FileNotFoundError("tmux")
    payload = discover_sessions(runner, project="proj")
    assert payload["tmux_available"] is False
    assert payload["sessions"] == []
    assert verdict_for_session("anything", payload) == "unknown"

def _make_adoptable(h, tmp_path: Path, name: str = "dev") -> None:
    """Live row whose pid is this process and whose PTY path exists."""
    up_default(h, name)
    from dataclasses import replace as _replace

    row = h.daemon.store.get_row(name)
    assert row is not None
    pty_file = tmp_path / f"{name}.pty"
    pty_file.write_text("", encoding="utf-8")
    h.daemon.store.save_row(
        _replace(row, pid=__import__("os").getpid(), pty_master_path=str(pty_file))
    )


def test_preflight_live_owned_row_is_adoptable_and_read_only(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    _make_adoptable(h, tmp_path, "dev")
    before_events = len(h.daemon.store.events("dev"))
    report = h.daemon.preflight()
    dev = next(r for r in report["rows"] if r["name"] == "dev")
    assert dev["verdict"] == "adoptable"
    assert report["summary"]["adoptable"] == 1
    # Read-only: no new events, status untouched.
    assert len(h.daemon.store.events("dev")) == before_events
    assert h.daemon.store.get_row("dev").status == "up"  # type: ignore[union-attr]

def test_preflight_dead_and_not_live_rows_named(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    h.daemon.down("dev")
    report = h.daemon.preflight()
    dev = next(r for r in report["rows"] if r["name"] == "dev")
    assert dev["verdict"] == "not_live"
    assert dev["reasons"]

def test_adopt_live_owned_row_succeeds(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    _make_adoptable(h, tmp_path, "dev")
    # Simulate a supervisor restart: handle gone, process+pty still there.
    h.daemon.handles.pop("dev", None)
    result = h.daemon.adopt("dev")
    assert result["verdict"] == "adoptable"
    kinds = [e["kind"] for e in h.daemon.store.events("dev")]
    assert "seat.adopted" in kinds

def test_adopt_foreign_session_refused_by_name(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    with pytest.raises(SupervisorRefused) as excinfo:
        h.daemon.adopt("someone-elses-shell")
    assert excinfo.value.code == "adopt_foreign"
    assert "someone-elses-shell" in excinfo.value.message

def test_adopt_non_adoptable_row_refused_named(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    h.daemon.down("dev")
    with pytest.raises(SupervisorRefused) as excinfo:
        h.daemon.adopt("dev")
    assert excinfo.value.code == "adopt_not_adoptable"
    assert "not_live" in excinfo.value.message

def test_adopt_empty_name_is_usage(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    with pytest.raises(SupervisorRefused) as excinfo:
        h.daemon.adopt("")
    assert excinfo.value.code == "usage"
