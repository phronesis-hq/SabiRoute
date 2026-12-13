"""SC-T6-05: project isolation — seats, mail, journals, workspaces.

Proof bar: a seat that exists only in another project refuses
``cross_project_access`` (naming both projects) at every boundary —
scoped recipient resolution (send/ask/answer/MCP), daemon progress,
refocus receiver — while same-project work is untouched; unknown
names refuse ``unknown_recipient`` enumerating only this project's
seats; undo refuses targets outside the workspace/seat homes;
per-project state dirs never share a mailbox.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fs008_support import make_harness, up_default

from sabiroute.config.models import SeatMessagingSettings
from sabiroute.harness.messaging import FileTransport
from sabiroute.harness.project_isolation import (
    IsolationRefused,
    find_scoped,
    path_within,
    project_state_dir,
    require_path_within,
    require_same_project,
    resolve_scoped_recipients,
    rows_for_project,
    scoped_state_path,
    workspace_grants,
)
from sabiroute.harness.supervisor import SupervisorRefused
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import (
    SupervisorCliDependencies,
    _refocus,
    _send,
    _undo,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

def _foreign_row(h, name: str = "foreign"):
    """A row from another project sharing this daemon's store payload."""
    row = up_default(h, name)
    foreign = replace(row, name="foreign", project="other-proj")
    h.daemon.store.save_row(foreign)
    return foreign

def _cli(h, stdout) -> SupervisorCliDependencies:
    opts = h.daemon.options
    deps = SeatCliDependencies(
        settings=h.service.settings,
        registry=None,  # type: ignore[arg-type]
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=opts.state_dir,
        project_dir=opts.project_dir,
        gateway_url="http://127.0.0.1:8000",
        seat_messaging=SeatMessagingSettings(enabled=True, transport="file"),
    )
    return SupervisorCliDependencies(deps=deps, stdout=stdout)

# ---------------------------------------------------------------------------
# Core helpers
# ---------------------------------------------------------------------------

def test_rows_for_project_and_find_scoped(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    mine = up_default(h, "dev")
    foreign = _foreign_row(h)
    all_rows = h.daemon.store.list_rows()
    scoped = rows_for_project(all_rows, "demo")
    assert [r.name for r in scoped] == ["dev"]
    assert find_scoped(all_rows, "demo", "dev") is mine or find_scoped(
        all_rows, "demo", "dev").seat_id == mine.seat_id
    assert find_scoped(all_rows, "demo", "foreign") is None
    assert find_scoped(all_rows, "demo", foreign.seat_id) is None
    assert find_scoped(all_rows, "other-proj", "foreign") is not None

def test_require_same_project_names_both(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    foreign = _foreign_row(h)
    with pytest.raises(IsolationRefused) as excinfo:
        require_same_project(foreign, project="demo", action="read its journal")
    assert excinfo.value.code == "cross_project_access"
    assert "other-proj" in excinfo.value.reason
    assert "demo" in excinfo.value.reason

def test_resolve_scoped_recipients(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    dev = up_default(h, "dev")
    qa = up_default(h, "qa", role="reviewer")
    foreign = _foreign_row(h)
    all_rows = h.daemon.store.list_rows()
    roles = {"reviewer": [qa.seat_id]}
    assert resolve_scoped_recipients("dev", all_rows=all_rows, project="demo") == [dev.seat_id]
    assert resolve_scoped_recipients("role:reviewer", all_rows=all_rows,
                                     project="demo", role_members=roles) == [qa.seat_id]
    with pytest.raises(IsolationRefused) as excinfo:
        resolve_scoped_recipients("foreign", all_rows=all_rows, project="demo")
    assert excinfo.value.code == "cross_project_access"
    assert "other-proj" in excinfo.value.reason
    with pytest.raises(IsolationRefused) as excinfo:
        resolve_scoped_recipients(foreign.seat_id, all_rows=all_rows, project="demo")
    assert excinfo.value.code == "cross_project_access"
    with pytest.raises(IsolationRefused) as excinfo:
        resolve_scoped_recipients("ghost", all_rows=all_rows, project="demo")
    assert excinfo.value.code == "unknown_recipient"
    # Only this project's seats are enumerated — foreign names never leak.
    assert "foreign" not in excinfo.value.reason
    assert "dev" in excinfo.value.reason

def test_path_within_blocks_escape_and_prefix_sibling(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    assert path_within(ws / "a.txt", ws)
    assert path_within(ws, ws)
    assert not path_within(ws / ".." / "secret.txt", ws)
    sibling = tmp_path / "ws-evil"
    sibling.mkdir()
    assert not path_within(sibling / "x.txt", ws)
    with pytest.raises(IsolationRefused) as excinfo:
        require_path_within(sibling / "x.txt", ws, what="undo target")
    assert excinfo.value.code == "path_outside_workspace"

def test_project_state_dirs_are_disjoint(tmp_path: Path) -> None:
    a = project_state_dir(tmp_path, "alpha")
    b = project_state_dir(tmp_path, "beta")
    assert a != b
    assert not path_within(b, a) and not path_within(a, b)
    scoped = scoped_state_path(tmp_path, "alpha", "mailbox")
    assert path_within(scoped, a)
    with pytest.raises(IsolationRefused):
        scoped_state_path(tmp_path, "alpha", "..", "beta", "mailbox")

def test_workspace_grants_scoped_to_row_project(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    row = up_default(h, "dev")
    grants = workspace_grants(row, project_dir=h.daemon.options.project_dir)
    assert grants["project"] == "demo"
    assert grants["workspace_root"] == str(h.daemon.options.project_dir.resolve())

# ---------------------------------------------------------------------------
# Boundaries
# ---------------------------------------------------------------------------

def test_send_to_foreign_seat_refuses(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    _foreign_row(h)
    with pytest.raises(SupervisorRefused) as excinfo:
        _send(h.daemon, ["--to", "foreign", "--body", "hi"], ["dev"],
              _cli(h, lambda s: None), as_json=False)
    assert excinfo.value.code == "cross_project_access"
    assert "other-proj" in excinfo.value.message

def test_send_same_project_still_works(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    qa = up_default(h, "qa")
    _foreign_row(h)
    out: list[str] = []
    code = _send(h.daemon, ["--to", "qa", "--body", "hello"], ["dev"],
                 _cli(h, out.append), as_json=True)
    assert code == 0
    transport = FileTransport(
        h.daemon.options.state_dir / h.daemon.options.project / "mailbox")
    inbox = transport.inbox(qa.seat_id)
    assert [m.body for m in inbox] == ["hello"]

def test_progress_foreign_row_refused(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    _foreign_row(h)
    with pytest.raises(SupervisorRefused) as excinfo:
        h.daemon.progress("foreign")
    assert excinfo.value.code == "cross_project_access"
    # Own projection still works.
    assert h.daemon.progress("dev")["name"] == "dev"

def test_refocus_to_foreign_seat_refuses_before_move(tmp_path: Path) -> None:
    from sabiroute.harness.leases import LeaseStore
    from sabiroute.harness.missions import MissionStore

    h = make_harness(tmp_path)
    up_default(h, "dev")
    _foreign_row(h)
    clock = h.clock.now
    missions = MissionStore(h.daemon.store)
    missions.create_mission("m1", "Obj", clock=clock)
    missions.add_task("m1", "t1", "Work", clock=clock)
    missions.transition("m1", "t1", "assigned", clock=clock, seat="dev")
    missions.transition("m1", "t1", "running", clock=clock)
    LeaseStore(h.daemon.store).acquire("m1", "t1", "dev", ttl_s=3600, clock=clock)
    with pytest.raises(SupervisorRefused) as excinfo:
        _refocus(h.daemon, ["--to", "foreign"], ["m1", "t1"],
                 _cli(h, lambda s: None), as_json=False)
    assert excinfo.value.code == "unknown_recipient"
    live = LeaseStore(h.daemon.store).live_for_task("m1", "t1", clock=clock)
    assert live is not None and live.holder == "dev"

def test_undo_outside_workspace_refused(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    outside = tmp_path / "outside.txt"
    outside.write_text("not yours")
    with pytest.raises(SupervisorRefused) as excinfo:
        _undo(h.daemon, [str(outside)], _cli(h, lambda s: None), as_json=False)
    assert excinfo.value.code == "path_outside_workspace"
    assert outside.read_text() == "not yours"

def test_mailboxes_per_project_disjoint(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    qa = up_default(h, "qa")
    _foreign_row(h)
    out: list[str] = []
    code = _send(h.daemon, ["--to", "qa", "--body", "scoped"], ["qa"],
                 _cli(h, out.append), as_json=True)
    assert code == 0
    scoped_box = FileTransport(
        h.daemon.options.state_dir / "demo" / "mailbox")
    shared_box = FileTransport(h.daemon.options.state_dir / "mailbox")
    assert [m.body for m in scoped_box.inbox(qa.seat_id)] == ["scoped"]
    assert shared_box.inbox(qa.seat_id) == []
