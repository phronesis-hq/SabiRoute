"""SC-T1-04: ``sabicrew tui`` — read-only seat TUI for SSH-only use.

Owner decision (2026-12-12): FS-014 D-1 ("extend the web dashboard, do
not build a TUI") is overturned for the SSH-only case. The web dashboard
remains the primary surface; this TUI is a second *view* of the same
files under the same honesty rules — it is not a second truth.

Discipline (mirrors FS-014 exactly, by construction):

- **Read-only.** No mutating verb exists here: no up/down/restart/attach/
  undo. The TUI observes; the CLI acts (D-08 carry-over).
- **Files only.** Reads the supervisor state file and per-seat journals
  under the state dir — never the supervisor socket (D-4). A hung
  supervisor cannot hang the TUI.
- **Honest states.** ``unknown`` renders as ``unknown``, never stopped
  or $0.00 (D-3). A missing state file is "No seats running"; a
  malformed one is ``unknown`` with the parse error by path.
- **Stale, never blank.** A panel whose data is older than the refresh
  interval renders ``Stale`` with its age (D-5); a failed refresh keeps
  the previous rows and marks them Stale.
- **Flag-gated.** Refuses ``seat_dashboard_disabled`` unless both
  ``harness_plane.enabled`` and ``seat_dashboard.enabled`` are on — the
  same posture as the web panels (routes absent when off).

The row/journal/freshness helpers are the dashboard's own
(``api.seat_dashboard``), imported lazily so the plugin import surface
stays gateway-free at module load; state vocabulary is re-exported,
not redefined.
"""

from __future__ import annotations

import curses
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

#: Panel states, FS-014 §2 — re-exported from the dashboard module at
#: first use; duplicated here only as the literal fallback so import of
#: this module never touches the gateway API layer.
STATE_VOCABULARY = ("running", "starting", "stopped", "failed", "quarantined", "unknown")

EXIT_OK = 0
EXIT_REFUSED = 2
EXIT_USAGE = 64


@dataclass(frozen=True)
class TuiSnapshot:
    """One immutable render of the seat view (honesty carried through)."""

    state: str  # "known" | "unknown"
    error: str | None
    seats: tuple[dict[str, Any], ...]
    count: dict[str, Any]
    empty_reason: str | None
    as_of: datetime
    stale: bool
    age_s: float
    refresh_s: int

    @property
    def state_label(self) -> str:
        return "Stale" if self.stale else "current"


def _dashboard_helpers() -> Any:
    """The FS-014 helpers, imported lazily (plugin import stays clean)."""
    from ..api import seat_dashboard as dash

    return dash


def load_snapshot(
    state_dir: Path, *, refresh_s: int = 5, now: datetime | None = None
) -> TuiSnapshot:
    """Read the seat view from files only (FS-014 §3/D-4).

    Missing state file -> known-empty ("No seats running"). Malformed
    state file -> unknown with the error by path, never an empty panel.
    Freshness is aged by the state file mtime, exactly like the web
    panel; no file means as_of=now (current, empty).
    """
    dash = _dashboard_helpers()
    rows, error = dash._read_state_file(state_dir)
    now = now or datetime.now(UTC)
    path = state_dir / "supervisor" / "supervisor.json"
    if rows is None:
        return TuiSnapshot(
            state="unknown",
            error=error or "state unreadable",
            seats=(),
            count={"total": 0, "by_state": {}, "needs_you": 0},
            empty_reason=None,
            as_of=now,
            stale=False,
            age_s=0.0,
            refresh_s=refresh_s,
        )
    from ..harness.isolation import probe

    detected = probe().level
    seats = tuple(
        dash._row_view(row, state_dir, detected=detected)
        for row in rows.values()
        if isinstance(row, dict)
    )
    seats = tuple(sorted(seats, key=lambda s: str(s.get("name") or "")))
    as_of = (
        datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
        if path.exists()
        else now
    )
    age_s = max(0.0, (now - as_of).total_seconds())
    return TuiSnapshot(
        state="known",
        error=None,
        seats=seats,
        count=dash._seat_count(list(seats)),
        empty_reason="No seats running" if not seats else None,
        as_of=as_of,
        stale=age_s > refresh_s,
        age_s=round(age_s, 3),
        refresh_s=refresh_s,
    )


def load_journal(
    state_dir: Path, seat_id: str, *, limit: int = 50
) -> tuple[list[dict[str, Any]], str | None]:
    """Newest-first journal entries for one seat (FS-014 panel rules)."""
    dash = _dashboard_helpers()
    records, error = dash._read_journal(state_dir, seat_id)
    if error is not None:
        return [], error
    undone = {
        int(r["undo_of"]) for r in records if isinstance(r.get("undo_of"), int)
    }
    entries: list[dict[str, Any]] = []
    for record in reversed(records):
        entry = dict(record)
        seq = entry.get("seq")
        entry["undoable"] = bool(
            isinstance(seq, int)
            and "after_sha256" in entry
            and "undo_of" not in entry
            and seq not in undone
        )
        entries.append(entry)
    return entries[:limit], None


def _fmt_uptime(uptime_s: float | None) -> str:
    if uptime_s is None:
        return "-"
    total = int(uptime_s)
    hours, rem = divmod(total, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours}h{minutes:02d}m"
    if minutes:
        return f"{minutes}m{seconds:02d}s"
    return f"{seconds}s"


def render_header(snapshot: TuiSnapshot) -> str:
    """Header line: count, freshness, honest state (never blank)."""
    if snapshot.state == "unknown":
        return f"seats: unknown ({snapshot.error or 'state unreadable'})"
    count = snapshot.count
    by_state = " ".join(
        f"{state}={n}" for state, n in sorted(count.get("by_state", {}).items())
    )
    freshness = (
        f"Stale (age {snapshot.age_s:.0f}s)"
        if snapshot.stale
        else "current"
    )
    base = f"seats: total={count.get('total', 0)}"
    if by_state:
        base += f"  {by_state}"
    return f"{base}  [{freshness}]  as of {snapshot.as_of.isoformat()}"


def render_rows(snapshot: TuiSnapshot) -> list[str]:
    """One text row per seat; empty/unknown panels say so inline."""
    if snapshot.state == "unknown":
        return [f"unknown: {snapshot.error or 'state unreadable'}"]
    if not snapshot.seats:
        return [snapshot.empty_reason or "No seats running"]
    lines: list[str] = []
    for seat in snapshot.seats:
        name = str(seat.get("name") or "?")
        state = str(seat.get("state") or "unknown")
        model = str(seat.get("virtual_model") or "-")
        uptime = _fmt_uptime(seat.get("uptime_s"))
        iso = str(seat.get("isolation_label") or "-")
        budget = seat.get("budget_usd")
        budget_s = f"${budget}" if budget is not None else "no cap"
        lines.append(
            f"{name:<16} {state:<12} {model:<24} up {uptime:<8} "
            f"iso {iso:<10} budget {budget_s}"
        )
    return lines


def render_journal(entries: Sequence[dict[str, Any]], error: str | None) -> list[str]:
    """Journal panel lines; unreadable is unknown, empty says so."""
    if error is not None:
        return [f"journal: unknown ({error})"]
    if not entries:
        return ["No journal entries"]
    lines: list[str] = []
    for entry in entries:
        ts = str(entry.get("ts") or "-")
        kind = str(entry.get("kind") or "-")
        undo = " [undoable]" if entry.get("undoable") else ""
        lines.append(f"{ts}  {kind}{undo}")
    return lines


def run_tui(
    state_dir: Path,
    *,
    refresh_s: int = 5,
    journal_limit: int = 50,
    stdout: Callable[[str], None] = print,
    _snapshot: Callable[[], TuiSnapshot] | None = None,
    _journal: Callable[[str], tuple[list[dict[str, Any]], str | None]] | None = None,
) -> int:
    """Interactive curses loop; q/Esc quits, r refreshes, arrows select.

    ``_snapshot``/``_journal`` are test seams. In production the loop
    reads files only — it never opens the supervisor socket (D-4), and a
    failed refresh keeps the previous snapshot marked Stale (D-5).
    """
    def draw(stdscr: curses.window) -> None:
        try:
            curses.curs_set(0)
        except curses.error:
            pass  # non-tty / injected seam: cursor control is cosmetic
        stdscr.timeout(refresh_s * 1000)
        selected = 0
        snapshot = _snapshot() if _snapshot else load_snapshot(
            state_dir, refresh_s=refresh_s
        )
        while True:
            stdscr.erase()
            height, width = stdscr.getmaxyx()
            text = render_header(snapshot)
            stdscr.addstr(0, 0, text[: max(0, width - 1)])
            for i, line in enumerate(render_rows(snapshot), start=1):
                if i >= height - 1:
                    break
                prefix = "> " if i - 1 == selected else "  "
                stdscr.addstr(i, 0, (prefix + line)[: max(0, width - 1)])
            if snapshot.seats and 0 <= selected < len(snapshot.seats):
                seat = snapshot.seats[selected]
                entries, jerr = (
                    _journal(str(seat.get("seat_id") or ""))
                    if _journal
                    else load_journal(
                        state_dir,
                        str(seat.get("seat_id") or ""),
                        limit=journal_limit,
                    )
                )
                journal_lines = render_journal(entries, jerr)
                base = min(height - 2, 2 + len(snapshot.seats))
                stdscr.addstr(base, 0, "-" * max(0, width - 1))
                for j, jline in enumerate(journal_lines):
                    row = base + 1 + j
                    if row >= height:
                        break
                    stdscr.addstr(row, 0, jline[: max(0, width - 1)])
            stdscr.addstr(
                height - 1,
                0,
                "q quit  r refresh  up/down select seat"[: max(0, width - 1)],
            )
            stdscr.refresh()
            try:
                key = stdscr.getch()
            except curses.error:
                key = -1
            if key in (ord("q"), ord("Q"), 27):
                return
            if key == ord("r"):
                try:
                    snapshot = _snapshot() if _snapshot else load_snapshot(
                        state_dir, refresh_s=refresh_s
                    )
                except Exception:  # noqa: BLE001 - keep last truth, mark Stale
                    snapshot = TuiSnapshot(
                        state=snapshot.state,
                        error=snapshot.error,
                        seats=snapshot.seats,
                        count=snapshot.count,
                        empty_reason=snapshot.empty_reason,
                        as_of=snapshot.as_of,
                        stale=True,
                        age_s=snapshot.age_s,
                        refresh_s=snapshot.refresh_s,
                    )
                continue
            if key == curses.KEY_DOWN and selected + 1 < len(snapshot.seats):
                selected += 1
            elif key == curses.KEY_UP and selected > 0:
                selected -= 1

    try:
        curses.wrapper(draw)
    except curses.error as exc:
        stdout(f"tui_unavailable: {exc}")
        return EXIT_REFUSED
    return EXIT_OK


def tui_main(
    argv: Sequence[str] | None = None,
    *,
    stdout: Callable[[str], None] = print,
) -> int:
    """``sabicrew tui`` entry: flag-gated, read-only (FS-014 posture).

    Refuses ``seat_dashboard_disabled`` unless both harness_plane and
    seat_dashboard are enabled in the config the launcher passes
    (``--config`` or SABIROUTE_CONFIG_PATH) — flag-off means this verb
    is as absent as the web panels.
    """
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "tui":
        args = args[1:]
    if any(a in ("-h", "--help") for a in args):
        stdout(
            "Usage: sabicrew tui [--config <path>] [--state-dir <path>] "
            "[--refresh-s N]\n"
            "Read-only seat view for SSH sessions (FS-014 honesty rules: "
            "unknown renders unknown, stale never blanks). q quits."
        )
        return EXIT_OK

    def _opt(name: str) -> str | None:
        if name in args and args.index(name) + 1 < len(args):
            return args[args.index(name) + 1]
        return None

    from ..config.loader import load_config

    config_path = _opt("--config")
    try:
        config = load_config(config_path)
    except Exception as exc:  # noqa: BLE001 - broken config is its own refusal
        stdout(f"seat_dashboard_disabled: config unreadable: {exc}")
        return EXIT_REFUSED
    if not (config.harness_plane.enabled and config.seat_dashboard.enabled):
        stdout(
            "seat_dashboard_disabled: seat_dashboard.enabled is false (or the "
            "harness plane is off); the TUI shares the web dashboard gate. "
            "Enable with: config set seat_dashboard.enabled true"
        )
        return EXIT_REFUSED

    from ..seat_cli import _default_state_dir

    state_raw = _opt("--state-dir")
    state_dir = (
        Path(state_raw).expanduser().resolve()
        if state_raw
        else _default_state_dir().resolve()
    )
    refresh_raw = _opt("--refresh-s")
    try:
        refresh_s = int(refresh_raw) if refresh_raw else int(
            getattr(config.seat_dashboard, "refresh_s", 5) or 5
        )
    except ValueError:
        stdout("usage: --refresh-s must be an integer")
        return EXIT_USAGE
    refresh_s = max(2, min(60, refresh_s))
    journal_limit = int(getattr(config.seat_dashboard, "journal_limit", 50) or 50)
    return run_tui(
        state_dir,
        refresh_s=refresh_s,
        journal_limit=journal_limit,
        stdout=stdout,
    )


__all__ = [
    "STATE_VOCABULARY",
    "TuiSnapshot",
    "load_journal",
    "load_snapshot",
    "render_header",
    "render_journal",
    "render_rows",
    "run_tui",
    "tui_main",
]
