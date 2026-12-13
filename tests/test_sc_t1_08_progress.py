"""SC-T1-08: per-seat progress derives only from recorded evidence.

Proof bar: dashboard progress matches real evidence (journal writes,
events, mailbox); a seat with no evidence reports unknown/empty —
never an invented percentage.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fs008_support import journal_for, make_harness, up_default

from sabiroute.harness.progress import (
    seat_progress,
    work_slices,
)
from sabiroute.harness.supervisor import SupervisorRefused

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

def _rec(seq: int, path: str, ts: str, after: str = "aa") -> dict:
    return {"seq": seq, "kind": "write", "relative_path": path,
            "before_sha256": None, "after_sha256": after, "ts": ts}

def test_slices_group_live_writes_per_file() -> None:
    records = [
        _rec(1, "a.py", "2026-12-12T11:50:00+00:00"),
        _rec(2, "a.py", "2026-12-12T11:55:00+00:00", "bb"),
        _rec(3, "b.py", "2026-12-12T11:58:00+00:00", "cc"),
    ]
    slices = work_slices(records)
    assert [s["path"] for s in slices] == ["a.py", "b.py"]
    assert slices[0]["writes"] == 2
    assert slices[0]["live_seqs"] == [1, 2]
    assert slices[0]["last_at"] == "2026-12-12T11:55:00+00:00"

def test_undone_writes_disappear_from_slices() -> None:
    records = [
        _rec(1, "a.py", "2026-12-12T11:50:00+00:00"),
        _rec(2, "a.py", "2026-12-12T11:55:00+00:00", "bb"),
        {"seq": 3, "kind": "undo", "undoes_seq": 2, "ts": "2026-12-12T11:56:00+00:00"},
    ]
    progress = seat_progress(
        row={"name": "dev", "seat_id": "s1", "status": "up"},
        journal_records=records, now=NOW,
    )
    assert progress["slices"][0]["live_seqs"] == [1]
    assert progress["writes_live"] == 1
    assert progress["writes_undone"] == 1

def test_phase_working_when_write_recent() -> None:
    records = [_rec(1, "a.py", (NOW - timedelta(minutes=1)).isoformat())]
    progress = seat_progress(
        row={"name": "dev", "seat_id": "s1", "status": "up"},
        journal_records=records, now=NOW,
    )
    assert progress["phase"] == "working"

def test_phase_idle_in_task_when_write_stale() -> None:
    records = [_rec(1, "a.py", (NOW - timedelta(hours=2)).isoformat())]
    progress = seat_progress(
        row={"name": "dev", "seat_id": "s1", "status": "up"},
        journal_records=records, now=NOW,
    )
    assert progress["phase"] == "idle-in-task"

def test_no_evidence_is_unknown_never_percentage() -> None:
    progress = seat_progress(row=None, now=NOW)
    assert progress["phase"] == "unknown"
    assert progress["slices"] == []
    assert "percent" not in str(progress).lower()
    assert progress["evidence"]["has_journal"] is False

def test_parked_phase_passes_through() -> None:
    progress = seat_progress(
        row={"name": "dev", "seat_id": "s1", "status": "parked"},
        journal_records=[_rec(1, "a.py", NOW.isoformat())], now=NOW,
    )
    assert progress["phase"] == "parked"

def test_progress_over_real_harness_journal(tmp_path: Path) -> None:
    from fs008_support import opencode_manifest

    from sabiroute.harness.render import SeatContext, render_manifest

    h = make_harness(tmp_path)
    row = up_default(h, "dev")
    journal = journal_for(h, row)
    home = Path(row.seat_home)
    home.mkdir(parents=True, exist_ok=True)
    context = SeatContext(
        id=row.seat_id, name=row.name, home=home, cwd=tmp_path,
        model=row.virtual_model,
        gateway_base_url="http://127.0.0.1:4000",
        gateway_openai_base_url="http://127.0.0.1:4000/v1",
    )
    render_manifest(opencode_manifest(), context, journal)
    records = list(journal.records())
    assert records, "render must journal its writes"
    progress = seat_progress(
        row=row.to_dict(), journal_records=records,
        events=h.daemon.store.events("dev"), now=NOW,
    )
    assert progress["slice_count"] >= 1
    assert progress["writes_live"] >= 1
    assert progress["last_event"] is not None


def test_progress_refuses_unknown_seat_at_daemon_layer(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    with pytest.raises(SupervisorRefused) as excinfo:
        h.daemon.progress("ghost")
    assert excinfo.value.code == "seat_not_found"


def test_daemon_progress_counts_inbox_and_journal(tmp_path: Path) -> None:
    from fs008_support import opencode_manifest

    from sabiroute.harness.messaging import FileTransport, build_envelope
    from sabiroute.harness.render import SeatContext, render_manifest

    h = make_harness(tmp_path)
    row = up_default(h, "dev")
    journal = journal_for(h, row)
    home = Path(row.seat_home)
    home.mkdir(parents=True, exist_ok=True)
    render_manifest(opencode_manifest(), SeatContext(
        id=row.seat_id, name=row.name, home=home, cwd=tmp_path,
        model=row.virtual_model, gateway_base_url="http://127.0.0.1:4000",
        gateway_openai_base_url="http://127.0.0.1:4000/v1"), journal)
    transport = FileTransport(h.daemon.options.state_dir / h.daemon.options.project / "mailbox")
    transport.send(build_envelope(from_seat="tools", to_seat=row.seat_id,
                                  body="please review"))
    progress = h.daemon.progress("dev")
    assert progress["inbox_pending"] == 1
    assert progress["writes_live"] >= 1
    assert progress["event_count"] >= 1
