"""SC-T1-04: sabicrew tui honouring FS-014 honesty rules.

The TUI is a second view of the same files as the web dashboard:
read-only (no mutating surface exists), files only (never the
supervisor socket), unknown never renders as stopped/$0.00, stale
never blanks, and the same flag gate as the web panels. These tests
pin each rule at the snapshot/render layer plus the gate, and exercise
the curses loop with injected seams (no real terminal needed).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sabiroute.harness.tui import (
    EXIT_REFUSED,
    TuiSnapshot,
    load_journal,
    load_snapshot,
    render_header,
    render_journal,
    render_rows,
    run_tui,
    tui_main,
)

NOW = datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC)


def _seed(tmp_path: Path, *, age_s: float = 0.0) -> Path:
    sup = tmp_path / "supervisor"
    sup.mkdir(parents=True, exist_ok=True)
    path = sup / "supervisor.json"
    path.write_text(
        json.dumps(
            {
                "rows": {
                    "opencode": {
                        "name": "opencode",
                        "seat_id": "seat_1",
                        "status": "up",
                        "virtual_model": "sabiroute-openai",
                        "budget_usd": "5",
                        "isolation_declared": "none",
                        "isolation_backend": None,
                        "started_at": (NOW - timedelta(minutes=3)).isoformat(),
                    }
                },
                "events": [],
            }
        )
    )
    if age_s:
        old = (NOW - timedelta(seconds=age_s)).timestamp()
        import os

        os.utime(path, (old, old))
    return tmp_path


def test_missing_state_is_known_empty(tmp_path: Path) -> None:
    snap = load_snapshot(tmp_path, now=NOW)
    assert snap.state == "known"
    assert snap.empty_reason == "No seats running"
    assert render_rows(snap) == ["No seats running"]
    assert "total=0" in render_header(snap)


def test_malformed_state_is_unknown_by_path(tmp_path: Path) -> None:
    sup = tmp_path / "supervisor"
    sup.mkdir(parents=True)
    (sup / "supervisor.json").write_text("{not json")
    snap = load_snapshot(tmp_path, now=NOW)
    assert snap.state == "unknown"
    assert snap.error and "supervisor.json" in snap.error
    assert render_rows(snap) == [f"unknown: {snap.error}"]


def test_seeded_seat_renders_running_row(tmp_path: Path) -> None:
    snap = load_snapshot(_seed(tmp_path), now=NOW)
    assert snap.state == "known"
    assert snap.count["total"] == 1
    assert snap.count["by_state"] == {"running": 1}
    row = render_rows(snap)[0]
    assert "opencode" in row and "running" in row
    assert "sabiroute-openai" in row


def test_stale_snapshot_marks_stale_never_blanks(tmp_path: Path) -> None:
    snap = load_snapshot(_seed(tmp_path, age_s=120.0), refresh_s=5, now=NOW)
    assert snap.stale is True
    assert snap.state_label == "Stale"
    header = render_header(snap)
    assert "Stale" in header and "total=1" in header
    # rows still render — stale is a mark, not an erasure (D-5)
    assert render_rows(snap)


def test_journal_missing_is_unknown_not_empty(tmp_path: Path) -> None:
    # Dashboard contract (seat_dashboard._read_journal): a journal that
    # cannot be read is unknown with an error — an unreadable panel
    # never renders as a clean empty one (FS-014 D-3). Seed a directory
    # where the file belongs so the read fails with an OS error class.
    jdir = tmp_path / "journals" / "seat_1.jsonl"
    jdir.mkdir(parents=True)
    entries, error = load_journal(tmp_path, "seat_1")
    assert entries == []
    assert error is not None
    assert render_journal(entries, error) == [f"journal: unknown ({error})"]


def test_journal_empty_says_so(tmp_path: Path) -> None:
    sup = tmp_path / "journals"
    sup.mkdir(parents=True)
    (sup / "seat_1.jsonl").write_text("")
    entries, error = load_journal(tmp_path, "seat_1")
    assert error is None
    assert render_journal(entries, error) == ["No journal entries"]


def _disabled_config(tmp_path: Path) -> Path:
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "harness_plane:\n"
        "  enabled: false\n"
        "seat_dashboard:\n"
        "  enabled: false\n"
    )
    return cfg


def test_flag_off_refuses_with_dashboard_gate(tmp_path: Path) -> None:
    lines: list[str] = []
    code = tui_main(
        ["tui", "--config", str(_disabled_config(tmp_path))],
        stdout=lines.append,
    )
    assert code == EXIT_REFUSED
    assert lines and "seat_dashboard_disabled" in lines[0]


def test_run_tui_quits_on_q_with_injected_seams(tmp_path: Path) -> None:
    """The curses loop closes on q without a real terminal (seams)."""
    import curses

    snap = TuiSnapshot(
        state="known",
        error=None,
        seats=(),
        count={"total": 0, "by_state": {}},
        empty_reason="No seats running",
        as_of=NOW,
        stale=False,
        age_s=0.0,
        refresh_s=5,
    )
    keys = iter([ord("q")])

    class FakeWindow:
        def curs_set(self, n: int) -> None: ...
        def timeout(self, ms: int) -> None: ...
        def erase(self) -> None: ...
        def getmaxyx(self) -> tuple[int, int]:
            return (12, 80)
        def addstr(self, y: int, x: int, text: str) -> None: ...
        def refresh(self) -> None: ...
        def getch(self) -> int:
            try:
                return next(keys)
            except StopIteration:
                return ord("q")

    def fake_wrapper(fn, *rest_meta) -> None:
        fn(FakeWindow())

    orig = curses.wrapper
    curses.wrapper = fake_wrapper  # type: ignore[misc]
    try:
        code = run_tui(_seed(tmp_path), _snapshot=lambda: snap)
    finally:
        curses.wrapper = orig  # type: ignore[misc]
    assert code == 0, "run_tui must exit cleanly on q via the seam"
