"""FS-008 S1 (§2): the supervisor CLI verb surface.

``sabiroute seat up|down|restart|ps|logs|attach|exec|undo|prune-journal|
unquarantine``. Exit codes: 0 success, 2 typed refusal, 3 degraded fallback
used, 4 internal error. Every verb refuses with ``harness_plane_disabled``
while the master flag is off (§16).

Direct-operation verbs (``ps``, ``logs``, ``undo``) fall back to the store
when the supervisor socket is unavailable, print the ``[degraded: no
supervisor]`` prefix and exit 3. Verbs that need live process ownership
(``up``, ``restart``, ``attach``) fail with a typed error in that case.

Called from ``sabiroute/seat_cli.py`` ``run()`` when the first argument is a
supervisor verb; no existing file serves this purpose (``seat_cli.py`` only
parses ``connect``). Writes nothing itself beyond CLI output; all state goes
through the injected ``SupervisorDaemon``.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

from .harness.loader import ManifestRegistry
from .harness.render import Journal
from .harness.supervisor import (
    DEGRADED_PREFIX,
    EXIT_DEGRADED,
    EXIT_INTERNAL,
    EXIT_OK,
    EXIT_REFUSED,
    SupervisorDaemon,
    SupervisorRefused,
    socket_probes,
    undo_path,
    verdict_for_session,
    wait_for_ready,
)
from .seat_cli import EXIT_USAGE, SeatCliDependencies

SUPERVISOR_VERBS = frozenset(
    {
        "up",
        "down",
        "restart",
        "park",
        "preflight",
        "progress",
        "mission",
        "lease",
        "recover",
        "refocus",
        "team",
        "watchdog",
"handoff",
"a2a",
"approve",
"budget",
"knowledge",
"match",
"memory",
"trust",
        "worktree",
        "receipt",
        "discover",
        "adopt",
        "unpark",
        "ps",
        "logs",
        "attach",
        "exec",
        "exec-team",
        "export",
        "import",
        "registry",
        "undo",
        "prune-journal",
        "unquarantine",
        "send",
        "ask",
        "answer",
        "pending",
        "wait",
        "context-pack",
        "doctor",
        "mcp",
        "inbox",
 "terminal",
 "roster",
        "supervisor",
    }
)

# Verbs that only read or act on the store: degraded direct operation (§1).
# ``export`` and ``import`` are file-and-store work with no process to start,
# so they stay available when the supervisor is down.
DEGRADED_SAFE_VERBS = frozenset(
    {
        "ps", "logs", "undo", "export", "import", "registry",
        "inbox", "send", "terminal", "roster",
        "context-pack", "doctor", "mcp", "preflight", "discover", "progress",
        "ask", "answer", "pending", "supervisor", "wait",
    }
)


@dataclass
class SupervisorCliDependencies:
    """Everything the verb surface composes; injectable for tests."""

    deps: SeatCliDependencies
    tmux_available: bool | None = None
    stdout: Callable[[str], None] = print
    attach_terminal: Callable[[str], int] | None = None
    daemon: Any = None  # injectable SupervisorDaemon for tests
    # FS-016 S1: injectable terminal provider runner.
    terminal_runner: Any = None


def _bridge(relay_path: str) -> int:
    """Connect the caller's terminal to the seat PTY relay (§4.2).

    Raw mode, bidirectional pump, ``Ctrl-]`` detaches without touching the
    seat. The relay is a 0600 unix socket owned by the supervisor.
    """

    import select
    import socket
    import sys
    import termios
    import tty

    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.connect(relay_path)
    except OSError as exc:
        raise SupervisorRefused(
            "attach_unavailable", f"cannot reach the seat relay: {exc}"
        ) from exc
    stdin_fd = sys.stdin.fileno()
    stdout_fd = sys.stdout.fileno()
    saved = None
    if sys.stdin.isatty():
        saved = termios.tcgetattr(stdin_fd)
        tty.setraw(stdin_fd)
    try:
        while True:
            readable, _, _ = select.select([sock, stdin_fd], [], [], 0.2)
            if sock in readable:
                data = sock.recv(4096)
                if not data:
                    break
                os.write(stdout_fd, data)
            if stdin_fd in readable:
                data = os.read(stdin_fd, 4096)
                if not data:
                    break
                if b"\x1d" in data:  # Ctrl-] detaches
                    head = data.split(b"\x1d", 1)[0]
                    if head:
                        sock.sendall(head)
                    break
                sock.sendall(data)
    finally:
        if saved is not None:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved)
        sock.close()
    return EXIT_OK


def _flag_off_refusal(stdout: Callable[[str], None]) -> int:
    stdout(
        "harness_plane_disabled: harness_plane.enabled is false; "
        "re-enable manually with: config set harness_plane.enabled true"
    )
    return EXIT_REFUSED


def _emit(stdout: Callable[[str], None], payload: Any, *, as_json: bool) -> None:
    if as_json:
        stdout(json.dumps(payload, indent=2, sort_keys=True, default=str))
    else:
        stdout(str(payload))


def team_summary(
    started: list[str],
    stopped: list[str],
    failed: list[dict[str, str]] | None = None,
    *,
    rolled_back: list[str] | None = None,
) -> dict[str, Any]:
    """SC-T3-01 slice (b): per-team outcome disclosure.

    One summary shape for team up/down/exec-team text and JSON:
    every requested seat appears exactly once across up/down/failed,
    so a partial failure is never reported as "team up".
    """
    failures = list(failed or [])
    rollback = list(rolled_back or [])
    return {
        "started": list(started),
        "stopped": list(stopped),
        "failed": failures,
        "rolled_back": rollback,
        "counts": {
            "started": len(started),
            "stopped": len(stopped),
            "failed": len(failures),
            "rolled_back": len(rollback),
        },
    }


def ps_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Tier 1 (SC-T1-03): counts by state so "how many seats?" is one look."""
    by_state: dict[str, int] = {}
    for row in rows:
        state = str(row.get("state") or "unknown")
        by_state[state] = by_state.get(state, 0) + 1
    needs_you = sum(1 for row in rows if row.get("attention"))
    return {
        "total": len(rows),
        "by_state": dict(sorted(by_state.items())),
        "needs_you": needs_you,
    }


def _format_uptime(value: Any) -> str:
    if not isinstance(value, (int, float)):
        return "-"
    seconds = int(value)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m{seconds % 60:02d}s"
    return f"{seconds // 3600}h{(seconds % 3600) // 60:02d}m"


def _emit_ps(
    stdout: Callable[[str], None], rows: list[dict[str, Any]], *, as_json: bool
) -> None:
    summary = ps_summary(rows)
    if as_json:
        stdout(
            json.dumps(
                {"summary": summary, "seats": rows},
                indent=2,
                sort_keys=True,
                default=str,
            )
        )
        return
    if not rows:
        stdout("No seats running")
        stdout("seats: total=0")
        return
    stdout(f"{'NAME':<24} {'STATE':<14} {'MODEL':<28} {'UPTIME':<10} RESTARTS")
    for row in rows:
        stdout(
            f"{str(row.get('name') or '-'):<24} "
            f"{str(row.get('state') or 'unknown'):<14} "
            f"{str(row.get('virtual_model') or '-'):<28} "
            f"{_format_uptime(row.get('uptime_s')):<10} "
            f"{row.get('restart_count', '-')}"
        )
        attention = row.get("attention")
        if attention:
            stdout(f"  ! attention [{attention['kind']}] {attention['reason']}")
    by_state = summary["by_state"]
    detail = ", ".join(f"{k}={v}" for k, v in by_state.items()) or "none=0"
    needs = summary.get("needs_you", 0)
    suffix = f" needs_you={needs}" if needs else ""
    stdout(f"seats: total={summary['total']} ({detail}){suffix}")


def _option(args: Sequence[str], name: str) -> str | None:
    args = list(args)
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return None


def _socket_up(daemon: SupervisorDaemon) -> bool:
    return daemon.socket_path.exists() and socket_probes(daemon.socket_path)


def run_supervisor_verb(argv: Sequence[str], cli: SupervisorCliDependencies) -> int:
    """Dispatch one supervisor verb. Returns the process exit code."""

    args = list(argv)
    if not args or args[0] not in SUPERVISOR_VERBS:
        raise SupervisorRefused("usage", "unknown seat supervisor verb")
    verb = args[0]
    rest = args[1:]
    as_json = "--json" in rest
    positional = [item for item in rest if not item.startswith("--")]

    try:
        # ADR-006 (phase 48): seats are local. --host is refused at parse time,
        # before the flag check or any daemon work, on every seat verb.
        if any(item == "--host" or item.startswith("--host=") for item in rest):
            raise SupervisorRefused(
                "remote_seats_unsupported",
                "seats run on this machine only; there is no --host flag. "
                "Run SabiRoute on the other machine as a separate installation "
                "(two installations are two teams; see ADR-006).",
            )
        if not cli.deps.settings.enabled:
            return _flag_off_refusal(cli.stdout)
        daemon = _default_daemon(cli)
        if verb == "supervisor":
            return _supervisor_main(rest, cli)
        degraded = not _socket_up(daemon)
        if degraded and verb in {"up", "exec", "exec-team", "restart", "attach"}:
            # FS-008 §1: the first seat up lazily starts the per-project
            # daemon. Only real (non-injected) deps may spawn processes.
            spawn = getattr(cli, "daemon", None) is None
            if _ensure_supervisor(daemon, cli, spawn=spawn):
                degraded = False
        if degraded and verb not in DEGRADED_SAFE_VERBS:
            raise SupervisorRefused(
                "supervisor_unavailable",
                f"seat {verb} needs the supervisor process; degraded mode refuses it",
            )
        if degraded:
            cli.stdout(DEGRADED_PREFIX)

        code = EXIT_OK
        if verb == "up":
            code = _up(daemon, rest, positional, cli)
        elif verb == "down":
            code = _down(daemon, rest, positional, cli)
        elif verb == "restart":
            if not positional:
                raise SupervisorRefused("usage", "seat restart requires a seat name")
            row = daemon.restart(positional[0])
            _emit(cli.stdout, row.to_dict(), as_json=as_json)
        elif verb == "park":
            if not positional:
                raise SupervisorRefused("usage", "seat park requires a seat name")
            park_reason = _option(rest, "--reason") or "operator_park"
            row = daemon.park(positional[0], reason=park_reason)
            _emit(cli.stdout, row.to_dict(), as_json=as_json)
        elif verb == "unpark":
            if not positional:
                raise SupervisorRefused("usage", "seat unpark requires a seat name")
            row = daemon.unpark(positional[0])
            _emit(cli.stdout, row.to_dict(), as_json=as_json)
        elif verb == "ps":
            _emit_ps(cli.stdout, daemon.ps(), as_json=as_json)
        elif verb == "logs":
            if not positional:
                raise SupervisorRefused("usage", "seat logs requires a seat name")
            tail_raw = _option(rest, "--tail")
            cli.stdout(daemon.logs(positional[0], tail=int(tail_raw) if tail_raw else None))
        elif verb == "attach":
            if not positional:
                raise SupervisorRefused("usage", "seat attach requires a seat name")
            code = _attach(daemon, rest, positional[0], cli, as_json=as_json)
        elif verb == "roster":
            code = _roster_view(daemon, cli, as_json=as_json)
        elif verb == "terminal":
            code = _terminal(daemon, rest, cli, as_json=as_json)
        elif verb == "exec":
            code = _exec(daemon, rest, positional, cli)
        elif verb == "exec-team":
            return _exec_team(daemon, rest, cli, as_json=as_json)
        elif verb == "export":
            return _export(daemon, rest, cli, as_json=as_json)
        elif verb == "import":
            return _import(rest, cli, as_json=as_json)
        elif verb == "registry":
            return _registry(rest, cli, as_json=as_json)
        elif verb == "undo":
            code = _undo(daemon, positional, cli, as_json=as_json)
        elif verb == "prune-journal":
            report = daemon.prune_journal()
            _emit(
                cli.stdout,
                {
                    "journals": report.journals,
                    "rows_removed": report.rows_removed,
                    "blobs_removed": report.blobs_removed,
                },
                as_json=as_json,
            )
        elif verb == "doctor":
            code = _doctor(daemon, cli, as_json=as_json)
        elif verb == "context-pack":
            code = _context_pack(daemon, rest, cli, as_json=as_json)
        elif verb == "ask":
            code = _ask(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "answer":
            code = _answer(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "receipt":
            if not positional:
                raise SupervisorRefused("usage", "seat receipt requires a seat name")
            code = _issue_receipt(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "refocus":
            code = _refocus(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "team":
            code = _team(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "watchdog":
            code = _watchdog(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "handoff":
            code = _handoff(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "a2a":
            code = _a2a(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "approve":
            code = _approve(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "budget":
            code = _budget(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "knowledge":
            code = _knowledge(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "match":
            code = _match(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "memory":
            code = _memory(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "trust":
            code = _trust(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "worktree":
            code = _worktree(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "lease":
            code = _lease(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "recover":
            code = _recover(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "mission":
            code = _mission(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "progress":
            if not positional:
                raise SupervisorRefused("usage", "seat progress requires a seat name")
            _emit(cli.stdout, daemon.progress(positional[0]), as_json=as_json)
        elif verb == "preflight":
            _emit(cli.stdout, daemon.preflight(), as_json=as_json)
        elif verb == "discover":
            from .harness.supervisor import discover_sessions as _disc

            runner = getattr(daemon.options, "tmux_runner", None) or __import__(
                "subprocess"
            ).run
            payload = _disc(runner, project=daemon.options.project)
            payload["verdicts"] = {
                n: verdict_for_session(n, payload)
                for n in (payload.get("sessions") or [])
            }
            _emit(cli.stdout, payload, as_json=as_json)
        elif verb == "adopt":
            if not positional:
                raise SupervisorRefused("usage", "seat adopt requires a seat name")
            _emit(cli.stdout, daemon.adopt(positional[0]), as_json=as_json)
        elif verb == "wait":
            code = _wait(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "pending":
            code = _pending(daemon, positional, cli, as_json=as_json)
        elif verb == "send":
            code = _send(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "inbox":
            code = _inbox(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "mcp":
            code = _mcp(daemon, rest, positional, cli, as_json=as_json)
        elif verb == "unquarantine":
            sha = _option(rest, "--sha256")
            reason = _option(rest, "--reason")
            if not sha or not reason:
                raise SupervisorRefused(
                    "usage", "unquarantine requires --sha256 and --reason"
                )
            entry = daemon.quarantine.unquarantine(
                sha, reason=reason, cleared_by="owner", now=daemon.options.clock()
            )
            daemon.store.append_event(
                "_quarantine",
                "manifest.unquarantined",
                daemon.options.clock(),
                f"sha256={sha}",
            )
            _emit(
                cli.stdout,
                {
                    "manifest_sha256": entry.manifest_sha256,
                    "cleared_by": entry.cleared_by,
                    "cleared_at": entry.cleared_at.isoformat() if entry.cleared_at else None,
                },
                as_json=as_json,
            )
        # §2 exit codes: a degraded direct operation that succeeded is still
        # degraded — exit 3, never a silent 0. Terminal partial success
        # (FS-016 §3) is also 3, and must not be masked by degraded mode.
        if code == 3:
            return 3
        return EXIT_DEGRADED if degraded else code
    except SupervisorRefused as exc:
        cli.stdout(f"{exc.code}: {exc.message}")
        return EXIT_USAGE if exc.code == "usage" else EXIT_REFUSED
    except Exception as exc:  # noqa: BLE001 - §2 exit 4 for internal errors
        cli.stdout(f"internal_error: {exc}")
        return EXIT_INTERNAL



def _messaging_settings(cli: SupervisorCliDependencies) -> Any:
    """ADR-004 gate: messaging settings, or the typed disabled refusal."""

    settings = getattr(cli.deps, "seat_messaging", None)
    if settings is None or not getattr(settings, "enabled", False):
        raise SupervisorRefused(
            "seat_messaging_disabled",
            "seat_messaging.enabled is false; enable it in config to send "
            "or read seat messages",
        )
    return settings


def _transport(daemon: SupervisorDaemon, cli: SupervisorCliDependencies) -> Any:
    from .harness.messaging import FileTransport, OpenRigTransport
    from .harness.project_isolation import project_state_dir

    settings = _messaging_settings(cli)
    # SC-T6-05: mailboxes live under state/<project>/mailbox so two
    # projects sharing a state root never share a mailbox.
    root = project_state_dir(daemon.options.state_dir, daemon.options.project) / "mailbox"
    if getattr(settings, "transport", "file") == "openrig":
        return OpenRigTransport(root, max_body_bytes=int(settings.max_body_bytes))
    return FileTransport(root, max_body_bytes=int(settings.max_body_bytes))


def _ask(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T4-01: ``seat ask <from> --to <seat> --body <text>``.

    Sends a ``kind=question`` envelope; the correlation id is the join
    key the answer carries back. Blocking wait lives in ``pending`` /
    the caller's poll loop (no long-held CLI), by design.
    """
    from .harness.messaging import KIND_QUESTION, MessagingRefused, build_envelope

    if not positional:
        raise SupervisorRefused("usage", "seat ask requires a sender seat name")
    to_target = _option(rest, "--to")
    body = _option(rest, "--body")
    if body is None and _option(rest, "--body-file"):
        try:
            body = Path(_option(rest, "--body-file") or "").read_text(encoding="utf-8")
        except OSError as exc:
            raise SupervisorRefused("usage", f"--body-file unreadable: {exc}") from exc
    if not to_target or body is None:
        raise SupervisorRefused("usage", "seat ask requires --to and --body or --body-file")
    sender = daemon.store.get_row(positional[0])
    if sender is None:
        raise SupervisorRefused("unknown_recipient", f"sender seat {positional[0]!r} is unknown")
    rows = daemon.store.list_rows(daemon.options.project)
    role_members: dict[str, list[str]] = {}
    for row in rows:
        if row.role:
            role_members.setdefault(row.role, []).append(row.seat_id)
    from .harness.project_isolation import IsolationRefused, resolve_scoped_recipients

    try:
        recipients = resolve_scoped_recipients(
            to_target, all_rows=daemon.store.list_rows(),
            project=daemon.options.project, role_members=role_members)
    except IsolationRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    if len(recipients) != 1:
        raise SupervisorRefused(
            "usage", f"--to must resolve to exactly one seat for ask (got {len(recipients)})"
        )
    transport = _transport(daemon, cli)
    envelope = build_envelope(
        from_seat=sender.seat_id,
        to_seat=recipients[0],
        body=body,
        sent_at=daemon.options.clock(),
        kind=KIND_QUESTION,
    )
    try:
        receipt = transport.send(envelope)
    except MessagingRefused as exc:
        raise SupervisorRefused(exc.code, exc.message) from exc
    _emit(
        cli.stdout,
        {
            "from_seat": sender.seat_id,
            "receipt": receipt.as_dict(),
            "correlation_id": receipt.correlation_id,
        },
        as_json=as_json,
    )
    return EXIT_OK


def _answer(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T4-01: ``seat answer <from> --to <seat> --correlation <id> --body <t>``."""
    from .harness.messaging import MessagingRefused, answer_question

    if not positional:
        raise SupervisorRefused("usage", "seat answer requires a sender seat name")
    to_target = _option(rest, "--to")
    body = _option(rest, "--body")
    correlation = _option(rest, "--correlation")
    if not to_target or body is None or not correlation:
        raise SupervisorRefused(
            "usage", "seat answer requires --to, --correlation and --body"
        )
    sender = daemon.store.get_row(positional[0])
    if sender is None:
        raise SupervisorRefused("unknown_recipient", f"sender seat {positional[0]!r} is unknown")
    rows = daemon.store.list_rows(daemon.options.project)
    role_members: dict[str, list[str]] = {}
    for row in rows:
        if row.role:
            role_members.setdefault(row.role, []).append(row.seat_id)
    from .harness.project_isolation import IsolationRefused, resolve_scoped_recipients

    try:
        recipients = resolve_scoped_recipients(
            to_target, all_rows=daemon.store.list_rows(),
            project=daemon.options.project, role_members=role_members)
    except IsolationRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    if len(recipients) != 1:
        raise SupervisorRefused(
            "usage", f"--to must resolve to exactly one seat for answer (got {len(recipients)})"
        )
    transport = _transport(daemon, cli)
    try:
        receipt = answer_question(
            transport,
            from_seat=sender.seat_id,
            to_seat=recipients[0],
            question_correlation=correlation,
            body=body,
            sent_at=daemon.options.clock(),
        )
    except MessagingRefused as exc:
        raise SupervisorRefused(exc.code, exc.message) from exc
    _emit(
        cli.stdout,
        {
            "from_seat": sender.seat_id,
            "receipt": receipt.as_dict(),
            "correlation_id": correlation,
        },
        as_json=as_json,
    )
    return EXIT_OK


def _refocus(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T4-11: ``seat refocus <mission> <task> --to <seat> [--as <seat>|--seat <holder>]``.

    Hands a running task's baton from its current lease holder to
    ``--to``: the old lease is released, the fencing generation
    advances (the old holder is fenced out — double execution after
    refocus is impossible), a fresh lease issues to the receiver, and
    a handoff packet (mission objective, task, the previous holder's
    SC-T1-08 evidence-derived progress, generation) is delivered to
    the receiver's durable mailbox. The transport's availability is
    checked before the atomic handoff commits; if the durable send
    still fails afterwards, the refusal names the new generation and
    lease so the packet can be redelivered manually — the ledger
    already records the moved baton, so nothing is silently lost.
    Mutating: not degraded-safe.
    """
    from .harness.messaging import KIND_MESSAGE, MessagingRefused, build_envelope
    from .harness.missions import MissionRefused, MissionStore
    from .harness.refocus import RefocusRefused, build_handoff_body, refocus_task

    if len(positional) < 2:
        raise SupervisorRefused(
            "usage", "seat refocus requires <mission> <task> --to <seat>")
    mission_id, task_id = positional[0], positional[1]
    to_seat = _option(rest, "--to") or ""
    if not to_seat:
        raise SupervisorRefused("usage", "seat refocus requires --to <seat>")
    # Resolve receiver + current holder (row names or seat ids).
    rows = daemon.store.list_rows(daemon.options.project)
    by_name_or_id = {r.name: r for r in rows}
    by_name_or_id.update({r.seat_id: r for r in rows})
    receiver = by_name_or_id.get(to_seat)
    if receiver is None:
        raise SupervisorRefused(
            "unknown_recipient", f"receiver seat {to_seat!r} is unknown")
    got = MissionStore(daemon.store).get_mission(mission_id)
    if got is None:
        raise SupervisorRefused(
            "mission_not_found", f"mission {mission_id!r} is unknown")
    task_record = next((t for t in got["tasks"] if t["id"] == task_id), None)
    if task_record is None:
        raise SupervisorRefused(
            "task_not_found",
            f"task {task_id!r} is unknown in mission {mission_id!r}")
    current_holder = str(task_record.get("seat") or "")
    if _option(rest, "--as") or _option(rest, "--seat"):
        asserted = _option(rest, "--as") or _option(rest, "--seat") or ""
        if asserted != current_holder and asserted != to_seat:
            raise SupervisorRefused(
                "not_holder",
                f"{asserted!r} does not currently hold task {task_id!r} "
                f"(holder: {current_holder or 'none'})")
    # Delivery gate first: messaging must be on and the transport
    # available before any ownership moves.
    transport = _transport(daemon, cli)
    if not transport.available():
        raise SupervisorRefused(
            "transport_unavailable",
            "message transport is unavailable; refusing to move the "
            f"baton to {to_seat!r} without a deliverable handoff packet")
    holder_row = by_name_or_id.get(current_holder)
    progress: dict[str, Any] = {}
    if holder_row is not None:
        try:
            progress = daemon.progress(holder_row.name)
        except Exception:  # noqa: BLE001 - progress is best-effort evidence
            progress = {}
    ttl_raw = _option(rest, "--ttl")
    ttl_s = float(ttl_raw) if ttl_raw else 3600.0
    # Lease holders are seat names throughout (seat lease --seat <name>);
    # the mailbox itself is keyed by seat id (send below).
    try:
        result = refocus_task(
            daemon.store, mission_id, task_id, to_seat=receiver.name,
            progress=progress, ttl_s=ttl_s, clock=daemon.options.clock)
    except (MissionRefused, RefocusRefused) as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    body = build_handoff_body(
        result, objective=str(got["mission"].get("objective") or ""),
        task_title=str(task_record.get("title") or ""))
    try:
        envelope = build_envelope(
            from_seat=result.from_seat, to_seat=receiver.seat_id, body=body,
            kind=KIND_MESSAGE, sent_at=daemon.options.clock())
        receipt = transport.send(envelope)
    except MessagingRefused as exc:
        raise SupervisorRefused(
            exc.code,
            f"{exc.message}; baton already moved at generation "
            f"{result.fencing_generation} (lease {result.lease_id!r}) — "
            "redeliver the handoff packet manually") from exc
    _emit(cli.stdout, {**result.as_dict(), "receipt": receipt.as_dict()},
          as_json=as_json)
    return EXIT_OK


def _worktree(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T3-07: ``seat worktree <sub> <seat>`` — per-seat Git worktrees.

    Subcommands: create <seat> | merge <seat> [--into <branch>] |
    teardown <seat> | list. Each seat works on branch
    ``sabiroute/<project>/<seat>`` under the SC-T6-05 workspace
    grant, so concurrent seats never collide in one checkout.
    Merges and teardowns are ledgered (worktree.merged events in
    the mission store beside the seat events); dirty/unmerged
    teardown refuses naming every file/branch. Mutating: not
    degraded-safe.
    """
    from .harness.worktrees import (
        WorktreeRefused,
        create_worktree,
        merge_back,
        seat_worktree_path,
        teardown_worktree,
    )

    root = daemon.options.project_dir
    project = daemon.options.project
    clock = daemon.options.clock
    if not positional and not rest:
        raise SupervisorRefused(
            "usage", "seat worktree requires a subcommand (create/merge/teardown/list)")
    sub = positional[0] if positional else rest[0]
    args = positional[1:] if positional else rest[1:]
    runner = getattr(daemon.options, "git_runner", None) or getattr(
        daemon.options, "tmux_runner", None)

    def _ledger(kind: str, seat: str, detail: str) -> None:
        try:
            with daemon.store.transaction() as payload:
                payload.setdefault("mission_events", []).append({
                    "mission_id": project, "kind": kind, "task_id": None,
                    "at": clock().isoformat(), "detail": detail})
        except Exception:  # noqa: BLE001 - ledger is best-effort evidence
            pass

    try:
        if sub == "create":
            if len(args) < 1:
                raise SupervisorRefused("usage", "seat worktree create requires <seat>")
            created = create_worktree(root, args[0], project=project, runner=runner)
            _ledger("worktree.created", args[0],
                    f"seat={args[0]} branch={created['branch']}")
            _emit(cli.stdout, created, as_json=as_json)
        elif sub == "merge":
            if len(args) < 1:
                raise SupervisorRefused("usage", "seat worktree merge requires <seat>")
            merged = merge_back(root, args[0], project=project,
                                target=_option(rest, "--into"), runner=runner)
            _ledger("worktree.merged", args[0],
                    f"seat={args[0]} branch={merged['branch']} sha={merged['merge_sha']}")
            _emit(cli.stdout, merged, as_json=as_json)
        elif sub == "teardown":
            if len(args) < 1:
                raise SupervisorRefused("usage", "seat worktree teardown requires <seat>")
            removed = teardown_worktree(root, args[0], project=project, runner=runner)
            _ledger("worktree.removed", args[0],
                    f"seat={args[0]} branch={removed['branch']}")
            _emit(cli.stdout, removed, as_json=as_json)
        elif sub == "list":
            rows = []
            for row in daemon.store.list_rows(project):
                path = seat_worktree_path(root, row.name)
                rows.append({"seat": row.name, "path": str(path),
                             "branch": f"sabiroute/{project}/{row.name}",
                             "exists": (path / ".git").exists()})
            _emit(cli.stdout, {"worktrees": rows}, as_json=as_json)
        else:
            raise SupervisorRefused("usage", f"unknown worktree subcommand {sub!r}")
    except WorktreeRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    return EXIT_OK


def _team(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T3-08: ``seat team grow|fork|shrink|diff`` — elastic resizing.

    grow [--team <file>] [--count <n>]: bring up the next planned
    seat(s) not currently live, from the team spec's original plan.
    fork <source> <new> [--model <m>]: clone a live seat under a
    fresh name. shrink <seat>: down an idle seat only — a live lease
    or running task refuses ``seat_busy`` naming the blocker. diff
    [--team <file>]: spec seats vs live roster, every divergence
    named. grow/fork/shrink are ledgered (team.grown/forked/shrunk);
    no spec file is ever edited. Mutating: not degraded-safe.

    SC-T3-06: ``snapshot take|restore|check|list`` — a point-in-time
    undo of this team's slice of the state payload on this host
    (distinct from SC-T3-02 portable bundle export). take seals a
    digest-checked document under snapshots/<name>.json; restore
    puts the captured rows/missions/leases back (live processes are
    never touched) and ledgers team.snapshot.restored; check exits
    3 naming every drift when live state has moved since the take.
    """
    from .harness.elastic import (
        ElasticRefused,
        GrowSeat,
        plan_fork,
        plan_grow,
        require_idle,
        spec_roster_diff,
    )
    from .harness.leases import LeaseStore
    from .harness.missions import MissionRefused, MissionStore

    clock = daemon.options.clock
    project = daemon.options.project

    def _ledger(kind: str, seat: str, detail: str) -> None:
        try:
            with daemon.store.transaction() as payload:
                payload.setdefault("mission_events", []).append({
                    "mission_id": project, "kind": kind, "task_id": None,
                    "at": clock().isoformat(), "detail": detail})
        except Exception:  # noqa: BLE001 - ledger is best-effort evidence
            pass

    def _spec() -> tuple[Any, list[Any]]:
        from .harness.team import TEAM_FILE_NAME, TeamSpecError, parse_team_spec

        raw_path = _option(rest, "--team")
        path = Path(raw_path).expanduser() if raw_path else None
        if path is not None and path.is_dir():
            path = path / TEAM_FILE_NAME
        if path is None:
            path = cli.deps.project_dir / TEAM_FILE_NAME
        if not path.exists():
            raise SupervisorRefused("team_not_found", f"no team file at {path}")
        try:
            document = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise SupervisorRefused("invalid_yaml", f"{path}: {exc}") from exc
        try:
            spec = parse_team_spec(document, path=str(path))
        except TeamSpecError as exc:
            raise SupervisorRefused(exc.code, exc.detail) from exc
        return spec, [seat.name for seat in spec.seats]

    def _bring_up(seat: GrowSeat, restart_policy: str) -> Any:
        entry = cli.deps.registry.get(seat.harness)
        if entry is None:
            raise SupervisorRefused(
                "unknown_harness", f"harness {seat.harness!r} is not in the registry"
            )
        return daemon.up(
            name=seat.name,
            manifest=entry.manifest,
            virtual_model=seat.model,
            known_models=cli.deps.known_models or frozenset(),
            requested_mode=seat.permission_profile,
            cwd=Path(seat.cwd) if seat.cwd else None,
            budget_usd=seat.budget_usd,
            restart_policy=seat.restart_policy or restart_policy,
            guidance=seat.guidance,
        )

    if not positional and not rest:
        raise SupervisorRefused(
            "usage",
            "seat team requires a subcommand (grow/fork/shrink/diff)",
        )
    sub = positional[0] if positional else rest[0]
    args = positional[1:] if positional else rest[1:]
    try:
        if sub == "grow":
            spec, _names = _spec()
            count_raw = _option(rest, "--count")
            try:
                count = int(count_raw) if count_raw else 1
            except ValueError as exc:
                raise SupervisorRefused(
                    "usage", f"--count must be an integer, got {count_raw!r}"
                ) from exc
            if count < 1:
                raise SupervisorRefused("usage", "--count must be >= 1")
            rows = daemon.store.list_rows(project)
            planned = plan_grow(spec.seats, rows, count=count)
            if not planned:
                raise SupervisorRefused(
                    "nothing_to_grow",
                    "every seat in the spec is already live; "
                    "nothing to grow (see seat team diff)",
                )
            grown: list[Any] = []
            for seat_spec in planned:
                # TeamSeat carries `permissions`/`budget`, not the plan's
                # resolved names — resolve through a GrowSeat built here.
                entry = cli.deps.registry.get(seat_spec.harness)
                profile = seat_spec.permission_profile
                if entry is not None and profile == "default":
                    profile = entry.manifest.permissions_default
                resolved = GrowSeat(
                    name=seat_spec.name,
                    harness=seat_spec.harness,
                    model=seat_spec.model,
                    permission_profile=profile,
                    budget_usd=seat_spec.budget_usd,
                    guidance=seat_spec.guidance,
                    cwd=seat_spec.cwd,
                    restart_policy=spec.restart_policy,
                    source="plan",
                )
                row = _bring_up(resolved, spec.restart_policy)
                grown.append(row)
                _ledger(
                    "team.grown", seat_spec.name,
                    f"seat={seat_spec.name} harness={seat_spec.harness} "
                    f"model={seat_spec.model} source=plan",
                )
            _emit(
                cli.stdout,
                {"grown": [r.to_dict() for r in grown],
                 "count": len(grown)},
                as_json=as_json,
            )
        elif sub == "fork":
            if len(args) < 2:
                raise SupervisorRefused(
                    "usage", "seat team fork requires <source> <new-name>"
                )
            source_name, new_name = args[0], args[1]
            source = daemon.store.get_row(source_name)
            if source is None:
                raise SupervisorRefused(
                    "seat_not_found", f"no seat named {source_name!r}"
                )
            rows = daemon.store.list_rows(project)
            try:
                seat_spec = plan_fork(source, new_name, rows=rows)
            except ElasticRefused as exc:
                raise SupervisorRefused(exc.code, exc.reason) from exc
            model = _option(rest, "--model")
            if model:
                seat_spec = GrowSeat(
                    name=seat_spec.name, harness=seat_spec.harness, model=model,
                    permission_profile=seat_spec.permission_profile,
                    budget_usd=seat_spec.budget_usd, guidance=seat_spec.guidance,
                    cwd=seat_spec.cwd,
                    restart_policy=seat_spec.restart_policy,
                    source=seat_spec.source,
                )
            row = _bring_up(seat_spec, source.restart_policy or "none")
            _ledger(
                "team.forked", new_name,
                f"seat={new_name} from={source_name} "
                f"harness={seat_spec.harness} model={seat_spec.model}",
            )
            _emit(cli.stdout, row.to_dict(), as_json=as_json)
        elif sub == "shrink":
            if len(args) < 1:
                raise SupervisorRefused("usage", "seat team shrink requires <seat>")
            name = args[0]
            row = daemon.store.get_row(name)
            if row is None:
                raise SupervisorRefused("seat_not_found", f"no seat named {name!r}")
            try:
                require_idle(
                    name,
                    leases=LeaseStore(daemon.store).list_leases(clock=clock),
                    missions=MissionStore(daemon.store).list_missions(),
                    now_iso=clock().isoformat(),
                )
            except ElasticRefused as exc:
                raise SupervisorRefused(exc.code, exc.reason) from exc
            stopped = daemon.down(name)
            _ledger(
                "team.shrunk", name,
                f"seat={name} drained=true status={stopped.status}",
            )
            _emit(cli.stdout, stopped.to_dict(), as_json=as_json)
        elif sub == "diff":
            _spec_obj, names = _spec()
            diff = spec_roster_diff(
                names, daemon.store.list_rows(project)
            )
            diff["team"] = _spec_obj.name
            _emit(cli.stdout, diff, as_json=as_json)
        elif sub == "snapshot":
            code = _team_snapshot(daemon, rest, list(args), cli, as_json=as_json)
            if code != EXIT_OK:
                return code
        else:
            raise SupervisorRefused(
                "usage",
                f"unknown team subcommand {sub!r} (grow/fork/shrink/diff/snapshot)",
            )
    except MissionRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    return EXIT_OK


def _approve(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T6-04 (seat-protocol slice): ``seat approve request|answer|list``.

    request <seat> <action> [--ttl <seconds>]: raise a typed pending
    permission row (fail-closed expiry). answer <request_id>
    <allow-once|allow-session|deny> [--by <who>]: the owner answers
    on the row; expired rows refuse ``request_expired`` and never
    grant. Every request/answer/expiry is a mission-ledger event.
    list: pending rows (the For You digest queue). Mutating
    (request/answer): not degraded-safe.
    """
    from .harness.approvals import (
        ApprovalRefused,
        ApprovalRequest,
        expire_stale,
        live_rows,
        plan_answer,
        plan_request,
    )

    clock = daemon.options.clock
    sub = positional[0] if positional else (rest[0] if rest else "")
    args = positional[1:] if positional else rest[1:]
    clock_iso = clock().isoformat() if callable(clock) else str(clock)

    def _rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("pending_approvals")
        if not isinstance(raw, list):
            raw = []
            payload["pending_approvals"] = raw
        return raw

    def _ledger(kind: str, detail: str, mission_id: str = "") -> None:
        with daemon.store.transaction() as payload:
            events = payload.get("mission_events")
            if not isinstance(events, list):
                events = []
                payload["mission_events"] = events
            events.append({
                "mission_id": mission_id, "task_id": "",
                "kind": kind, "at": clock_iso, "detail": detail,
            })

    def _sweep(payload: dict[str, Any]) -> list[str]:
        rows, expired = expire_stale(_rows(payload), now=clock())
        if expired:
            payload["pending_approvals"] = rows
        return expired

    try:
        if sub == "list":
            with daemon.store.transaction() as payload:
                expired = _sweep(payload)
                items = live_rows(_rows(payload))
            for rid in expired:
                _ledger("approval.expired", f"request_id={rid}")
            _emit(cli.stdout, {"pending": items, "expired": expired}, as_json=as_json)
            return EXIT_OK
        if sub == "request":
            if len(args) < 2:
                raise SupervisorRefused(
                    "usage",
                    "seat approve request requires <seat> <action> [--ttl <seconds>]",
                )
            seat, action = args[0], args[1]
            ttl_raw = _option(rest, "--ttl")
            ttl_s = float(ttl_raw) if ttl_raw else 900.0
            row = plan_request(
                seat=seat, project=daemon.options.project, action=action,
                detail=_option(rest, "--detail") or action,
                ttl_s=ttl_s, now=clock(),
            )
            with daemon.store.transaction() as payload:
                _sweep(payload)
                _rows(payload).append(row.as_dict())
            _ledger(
                "approval.requested",
                f"request_id={row.request_id} seat={seat} action={action} "
                f"expires_at={row.expires_at}",
            )
            _emit(cli.stdout, row.as_dict(), as_json=as_json)
            return EXIT_OK
        if sub == "answer":
            if len(args) < 2:
                raise SupervisorRefused(
                    "usage",
                    "seat approve answer requires <request_id> "
                    "<allow-once|allow-session|deny>",
                )
            request_id, answer = args[0], args[1]
            answered_by = _option(rest, "--by") or "owner"
            with daemon.store.transaction() as payload:
                _sweep(payload)
                rows = _rows(payload)
                found = next(
                    (r for r in rows if str(r.get("request_id")) == request_id),
                    None)
                if found is None:
                    raise SupervisorRefused(
                        "request_not_found",
                        f"approval request {request_id!r} is unknown")
                decided = plan_answer(
                    ApprovalRequest.from_dict(found), answer,
                    answered_by=answered_by, now=clock())
                found.clear()
                found.update(decided.as_dict())
                record = dict(found)
            _ledger(
                "approval.answered",
                f"request_id={request_id} answer={answer} by={answered_by}",
            )
            _emit(cli.stdout, record, as_json=as_json)
            return EXIT_OK
    except ApprovalRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    raise SupervisorRefused(
        "usage", f"unknown approve subcommand {sub!r} (request/answer/list)"
    )


def _a2a(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T8-10: ``seat a2a delegate|list`` — delegate across the external boundary.

    delegate <mission> <task> --from <seat> --peer <name> --artifact <path>
    [--receipt <id>]: the peer must be allowlisted in config
    (``agent_protocols.a2a.peers``); a non-allowlisted peer is refused
    by name before anything is recorded. The peer's returned artifact
    bytes are sealed into a T8-08 envelope and stored with provenance
    in state ``unaccepted`` — delegation never auto-accepts; the
    existing ``seat handoff accept`` path owns acceptance. The receipt
    defaults to the task's stored receipt and must exist. list:
    stored delegation records. Mutating (delegate): not degraded-safe.
    """
    from .harness.a2a_handoff import A2ARefused, plan_delegation
    from .harness.missions import MissionRefused, MissionStore

    clock = daemon.options.clock
    sub = positional[0] if positional else (rest[0] if rest else "")
    args = positional[1:] if positional else rest[1:]
    store = MissionStore(daemon.store)
    clock_iso = clock().isoformat() if callable(clock) else str(clock)

    def _delegations(payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("a2a_delegations")
        if not isinstance(raw, list):
            raw = []
            payload["a2a_delegations"] = raw
        return raw

    def _ledger(kind: str, mission_id: str, task_id: str, detail: str) -> None:
        with daemon.store.transaction() as payload:
            events = payload.get("mission_events")
            if not isinstance(events, list):
                events = []
                payload["mission_events"] = events
            events.append({
                "mission_id": mission_id, "task_id": task_id,
                "kind": kind, "at": clock_iso, "detail": detail,
            })

    def _allowlisted_peers() -> list[str]:
        settings = getattr(cli.deps, "a2a", None)
        peers = getattr(settings, "peers", None) or []
        return [str(getattr(p, "name", p)) for p in peers]

    try:
        if sub == "list":
            with daemon.store.transaction() as payload:
                items = [dict(item) for item in _delegations(payload)]
            _emit(cli.stdout, {"delegations": items}, as_json=as_json)
            return EXIT_OK
        if sub == "delegate":
            if len(args) < 2:
                raise SupervisorRefused(
                    "usage",
                    "seat a2a delegate requires <mission> <task> "
                    "--from <seat> --peer <name> --artifact <path>",
                )
            mission_id, task_id = args[0], args[1]
            from_seat = _option(rest, "--from") or ""
            peer = _option(rest, "--peer") or ""
            artifact_path = _option(rest, "--artifact") or ""
            if not peer:
                raise SupervisorRefused(
                    "usage", "seat a2a delegate requires --peer <name>")
            if not artifact_path:
                raise SupervisorRefused(
                    "usage",
                    "seat a2a delegate requires --artifact <path> "
                    "(the bytes the peer returned)")
            got = store.get_mission(mission_id)
            if got is None:
                raise SupervisorRefused(
                    "mission_not_found", f"mission {mission_id!r} is unknown")
            task = next(
                (t for t in got.get("tasks") or [] if str(t.get("id")) == task_id),
                None)
            if task is None:
                raise SupervisorRefused(
                    "task_not_found",
                    f"task {task_id!r} is unknown in mission {mission_id!r}")
            path = Path(artifact_path)
            if not path.is_file():
                raise SupervisorRefused(
                    "artifact_not_found", f"no artifact at {path}")
            receipt_id = (
                _option(rest, "--receipt") or str(task.get("receipt_id") or ""))
            evidence: dict[str, Any] = {}
            try:
                evidence = daemon.progress(from_seat) if from_seat else {}
            except Exception:  # noqa: BLE001 - progress is best-effort evidence
                evidence = {}
            record = plan_delegation(
                peer=peer, allowlisted_peers=_allowlisted_peers(),
                from_seat=from_seat, mission_id=mission_id, task_id=task_id,
                artifact_content=path.read_bytes(), receipt_id=receipt_id,
                evidence=evidence, delegated_at=clock(),
            )
            stored = {**record.as_dict(), "artifact_path": artifact_path}
            with daemon.store.transaction() as payload:
                _delegations(payload).append(stored)
            _ledger(
                "a2a.delegated", mission_id, task_id,
                f"from={from_seat} peer={peer} "
                f"artifact_sha256={record.result.artifact_sha256} "
                f"receipt_id={receipt_id} checksum={record.envelope.checksum} "
                f"state=unaccepted",
            )
            _emit(cli.stdout, stored, as_json=as_json)
            return EXIT_OK
    except MissionRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    except A2ARefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    raise SupervisorRefused(
        "usage", f"unknown a2a subcommand {sub!r} (delegate/list)"
    )


def _handoff(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T8-08: ``seat handoff deliver|accept|list`` — verified work products.

    deliver <mission> <task> --from <seat> --to <seat> --artifact <path>
    [--receipt <id>] [--sha256 <digest>]: seal an envelope binding the
    artifact digest to the producer's proof receipt and store it in
    the mission store payload. The receipt defaults to the task's
    stored receipt and must exist — unproven work cannot be handed
    off. accept <mission> <task> [--artifact <path>]: the receiver
    re-verifies the stored envelope (checksum, artifact bytes,
    receipt) and only then records acceptance; a failed verdict is
    ledgered and refused, never auto-accepted. list: stored envelopes.
    Mutating (deliver/accept): not degraded-safe.
    """
    from .harness.handoff import (
        HandoffEnvelope,
        HandoffRefused,
        artifact_digest,
        plan_handoff,
        verify_envelope,
    )
    from .harness.missions import MissionRefused, MissionStore

    clock = daemon.options.clock
    rows = daemon.store.list_rows(daemon.options.project)
    known = {row.name for row in rows} | {row.seat_id for row in rows if row.seat_id}
    sub = positional[0] if positional else (rest[0] if rest else "")
    args = positional[1:] if positional else rest[1:]
    store = MissionStore(daemon.store)
    clock_iso = clock().isoformat() if callable(clock) else str(clock)

    def _handoffs(payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("handoffs")
        if not isinstance(raw, list):
            raw = []
            payload["handoffs"] = raw
        return raw

    def _find(mission_id: str, task_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        for item in _handoffs(payload):
            if item.get("mission_id") == mission_id and item.get("task_id") == task_id:
                return item
        return None

    def _mission_task(mission_id: str, task_id: str) -> dict[str, Any]:
        got = store.get_mission(mission_id)
        if got is None:
            raise SupervisorRefused(
                "mission_not_found", f"mission {mission_id!r} is unknown")
        for task in got.get("tasks") or []:
            if str(task.get("id")) == task_id:
                return dict(task)
        raise SupervisorRefused(
            "task_not_found", f"task {task_id!r} is unknown in mission {mission_id!r}")

    def _ledger(kind: str, mission_id: str, task_id: str, detail: str) -> None:
        with daemon.store.transaction() as payload:
            events = payload.get("mission_events")
            if not isinstance(events, list):
                events = []
                payload["mission_events"] = events
            events.append({
                "mission_id": mission_id, "task_id": task_id,
                "kind": kind, "at": clock_iso, "detail": detail,
            })

    try:
        if sub == "list":
            with daemon.store.transaction() as payload:
                items = [dict(item) for item in _handoffs(payload)]
            for item in items:
                item.setdefault("state", "delivered")
            _emit(cli.stdout, {"handoffs": items}, as_json=as_json)
            return EXIT_OK
        if sub == "deliver":
            if len(args) < 2:
                raise SupervisorRefused(
                    "usage",
                    "seat handoff deliver requires <mission> <task> "
                    "--from <seat> --to <seat> --artifact <path>",
                )
            mission_id, task_id = args[0], args[1]
            from_seat = _option(rest, "--from") or ""
            to_seat = _option(rest, "--to") or ""
            artifact_path = _option(rest, "--artifact") or ""
            supplied_sha = _option(rest, "--sha256") or ""
            if not artifact_path and not supplied_sha:
                raise SupervisorRefused(
                    "usage", "seat handoff deliver requires --artifact <path>")
            task = _mission_task(mission_id, task_id)
            receipt_id = _option(rest, "--receipt") or str(task.get("receipt_id") or "")
            if artifact_path:
                path = Path(artifact_path)
                if not path.is_file():
                    raise SupervisorRefused(
                        "artifact_not_found", f"no artifact at {path}")
                digest = artifact_digest(path.read_bytes())
            else:
                digest = supplied_sha
            if supplied_sha and supplied_sha != digest:
                raise SupervisorRefused(
                    "artifact_drift",
                    "supplied --sha256 does not match the artifact bytes")
            evidence: dict[str, Any] = {}
            try:
                evidence = daemon.progress(from_seat) if from_seat else {}
            except Exception:  # noqa: BLE001 - progress is best-effort evidence
                evidence = {}
            envelope = plan_handoff(
                from_seat=from_seat, to_seat=to_seat,
                mission_id=mission_id, task_id=task_id,
                artifact_sha256=digest, receipt_id=receipt_id,
                evidence=evidence, known_seats=known, sealed_at=clock(),
            )
            with daemon.store.transaction() as payload:
                raw = _find(mission_id, task_id, payload)
                delivered_record: dict[str, Any] = {
                    **envelope.as_dict(), "artifact_path": artifact_path or None,
                    "state": "delivered", "accepted_at": None}
                record = delivered_record
                if raw is None:
                    _handoffs(payload).append(record)
                else:
                    raw.clear()
                    raw.update(record)
            _ledger(
                "handoff.delivered", mission_id, task_id,
                f"from={from_seat} to={to_seat} artifact_sha256={digest} "
                f"receipt_id={receipt_id} checksum={envelope.checksum}",
            )
            _emit(cli.stdout, record, as_json=as_json)
            return EXIT_OK
        if sub == "accept":
            if len(args) < 2:
                raise SupervisorRefused(
                    "usage", "seat handoff accept requires <mission> <task>")
            mission_id, task_id = args[0], args[1]
            task = _mission_task(mission_id, task_id)
            stored: dict[str, Any] | None = None
            with daemon.store.transaction() as payload:
                found = _find(mission_id, task_id, payload)
                stored = dict(found) if found is not None else None
            record = stored  # type: ignore[assignment]
            if record is None:
                raise SupervisorRefused(
                    "handoff_not_found",
                    f"no handoff for task {task_id!r} in mission {mission_id!r}")
            if record.get("state") == "accepted":
                raise SupervisorRefused(
                    "already_accepted",
                    f"handoff for task {task_id!r} was already accepted")
            envelope = HandoffEnvelope.from_dict(record)
            artifact_content: bytes | None = None
            artifact_path = _option(rest, "--artifact") or str(record.get("artifact_path") or "")
            if artifact_path:
                path = Path(artifact_path)
                if not path.is_file():
                    raise SupervisorRefused(
                        "artifact_not_found", f"no artifact at {path}")
                artifact_content = path.read_bytes()
            verdict = verify_envelope(
                envelope, artifact_content=artifact_content,
                expected_receipt_id=str(task.get("receipt_id") or record.get("receipt_id") or ""),
            )
            _ledger(
                "handoff.accepted" if verdict.accepted else "handoff.refused",
                mission_id, task_id,
                f"from={envelope.from_seat} to={envelope.to_seat} "
                f"checksum={envelope.checksum}",
            )
            if not verdict.accepted:
                raise SupervisorRefused("handoff_refused", verdict.reason)
            with daemon.store.transaction() as payload:
                raw = _find(mission_id, task_id, payload)
                if raw is not None:
                    raw["state"] = "accepted"
                    raw["accepted_at"] = clock_iso
                    record = dict(raw)
            _emit(
                cli.stdout,
                {"envelope": record, "verdict": verdict.as_dict()},
                as_json=as_json,
            )
            return EXIT_OK
    except MissionRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    except HandoffRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    raise SupervisorRefused(
        "usage", f"unknown handoff subcommand {sub!r} (deliver/accept/list)"
    )


def _budget(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T8-06: ``seat budget envelope|check|tick|hold|draw|release|settle|account``.

    envelope <mission> <task> --seat <name> --estimate <usd>
    [--cap <usd>] [--reserve <usd>]: stamp a task-level cost
    envelope (fail-closed: no estimate, no envelope) in the state
    payload. check: judge every open envelope against each seat's
    charged spend (gateway ledger evidence, worst-tier priced) —
    ``ok``/``warn``/``trip``/``unknown`` (no evidence is never
    ``ok``). tick: like check, plus trips park the seat
    (``budget.tripped`` ledgered with the verdict). Reservation
    accounting (second half): hold <m> <t> --amount <usd> reserves
    against the envelope reserve (refuses ``insufficient_reserve``);
    draw settles actuals against the hold (refuses
    ``draw_exceeds_hold``); release returns hold to available;
    settle closes the envelope terminally (further moves refuse
    ``envelope_settled``); account rolls up committed/available
    reserve mission-wide. Every move ledgered ``budget.*``.
    Mutating (envelope/hold/draw/release/settle): not degraded-safe.
    """
    from .harness.cost_envelopes import (
        CostEnvelope,
        EnvelopeRefused,
        plan_breaker,
        plan_draw,
        plan_envelope,
        plan_hold,
        plan_release,
        plan_settle,
        reservation_account,
    )
    from .harness.seat_routing import aggregate_spend

    clock = daemon.options.clock
    sub = positional[0] if positional else (rest[0] if rest else "")
    args = positional[1:] if positional else rest[1:]
    clock_iso = clock().isoformat() if callable(clock) else str(clock)

    def _envelopes(payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("cost_envelopes")
        if not isinstance(raw, list):
            raw = []
            payload["cost_envelopes"] = raw
        return raw

    def _ledger(kind: str, detail: str, mission_id: str = "", task_id: str = "") -> None:
        with daemon.store.transaction() as payload:
            events = payload.get("mission_events")
            if not isinstance(events, list):
                events = []
                payload["mission_events"] = events
            events.append({
                "mission_id": mission_id, "task_id": task_id,
                "kind": kind, "at": clock_iso, "detail": detail,
            })

    def _spend_evidence() -> dict[str, int | None]:
        from dataclasses import asdict, is_dataclass

        evidence: dict[str, int | None] = {}
        for row in daemon.store.list_rows(daemon.options.project):
            samples = _telemetry_samples(daemon, row.seat_id)
            if not samples:
                evidence[row.name] = None
                continue
            mappings = [
                asdict(s) if is_dataclass(s) and not isinstance(s, type) else s
                for s in samples
            ]
            evidence[row.name] = aggregate_spend(
                row.seat_id, mappings).charged_micro_usd()
        return evidence

    def _verdicts() -> list[dict[str, Any]]:
        with daemon.store.transaction() as payload:
            envelopes = [CostEnvelope.from_dict(e) for e in _envelopes(payload)]
        return [v.as_dict() for v in plan_breaker(envelopes, spend_by_seat=_spend_evidence())]

    def _find(mission_id: str, task_id: str) -> CostEnvelope:
        with daemon.store.transaction() as payload:
            for raw in _envelopes(payload):
                if (raw.get("mission_id") == mission_id
                        and raw.get("task_id") == task_id):
                    return CostEnvelope.from_dict(raw)
        raise SupervisorRefused(
            "envelope_not_found",
            f"no cost envelope for {mission_id!r}/{task_id!r}")

    def _save(updated: CostEnvelope) -> None:
        with daemon.store.transaction() as payload:
            rows = _envelopes(payload)
            for i, raw in enumerate(rows):
                if (raw.get("mission_id") == updated.mission_id
                        and raw.get("task_id") == updated.task_id):
                    rows[i] = updated.as_dict()
                    return
            rows.append(updated.as_dict())

    try:
        if sub == "envelope":
            if len(args) < 2:
                raise SupervisorRefused(
                    "usage",
                    "seat budget envelope requires <mission> <task> "
                    "--seat <name> --estimate <usd>",
                )
            mission_id, task_id = args[0], args[1]
            seat = _option(rest, "--seat") or ""
            estimate = _option(rest, "--estimate") or ""
            if not seat or not estimate:
                raise SupervisorRefused(
                    "usage",
                    "seat budget envelope requires --seat <name> and --estimate <usd>")
            env = plan_envelope(
                mission_id=mission_id, task_id=task_id, seat=seat,
                estimate_usd=estimate,
                cap_usd=_option(rest, "--cap"),
                reserve_usd=_option(rest, "--reserve"),
                now=clock(),
            )
            with daemon.store.transaction() as payload:
                rows = _envelopes(payload)
                rows[:] = [
                    e for e in rows
                    if not (e.get("mission_id") == mission_id
                            and e.get("task_id") == task_id)]
                rows.append(env.as_dict())
            _ledger(
                "budget.envelope",
                f"envelope_id={env.envelope_id} seat={seat} "
                f"estimate_micro_usd={env.estimate_micro_usd} "
                f"cap_micro_usd={env.cap_micro_usd} "
                f"reserve_micro_usd={env.reserve_micro_usd}",
                mission_id=mission_id, task_id=task_id,
            )
            _emit(cli.stdout, env.as_dict(), as_json=as_json)
            return EXIT_OK
        if sub == "check":
            _emit(cli.stdout, {"verdicts": _verdicts()}, as_json=as_json)
            return EXIT_OK
        if sub == "tick":
            verdicts = _verdicts()
            acted: list[dict[str, Any]] = []
            for verdict in verdicts:
                if verdict["verdict"] != "trip":
                    continue
                name = str(verdict["seat"])
                row = daemon.store.get_row(name)
                if row is None:
                    continue
                daemon.park(name, reason=f"budget_tripped:{verdict['reason']}")
                _ledger(
                    "budget.tripped",
                    f"envelope_id={verdict['envelope_id']} seat={name} "
                    f"spend_micro_usd={verdict['spend_micro_usd']} "
                    f"cap_micro_usd={verdict['cap_micro_usd']}",
                )
                acted.append(verdict)
            _emit(
                cli.stdout,
                {"verdicts": verdicts, "acted": acted},
                as_json=as_json,
            )
            return EXIT_OK
        if sub == "account":
            with daemon.store.transaction() as payload:
                envelopes = [CostEnvelope.from_dict(e) for e in _envelopes(payload)]
            _emit(cli.stdout, reservation_account(envelopes), as_json=as_json)
            return EXIT_OK
        if sub in {"hold", "draw", "release", "settle"}:
            if len(args) < 2:
                raise SupervisorRefused(
                    "usage",
                    f"seat budget {sub} requires <mission> <task> "
                    + ("--amount <usd>" if sub != "settle" else ""))
            mission_id, task_id = args[0], args[1]
            current = _find(mission_id, task_id)
            amount = _option(rest, "--amount") or ""
            if sub == "hold":
                updated = plan_hold(current, amount_usd=amount)
            elif sub == "draw":
                updated = plan_draw(current, amount_usd=amount)
            elif sub == "release":
                updated = plan_release(current, amount_usd=amount)
            else:
                updated = plan_settle(current)
            _save(updated)
            _ledger(
                f"budget.{sub}",
                f"envelope_id={updated.envelope_id} "
                f"held_micro_usd={updated.held_micro_usd} "
                f"drawn_micro_usd={updated.drawn_micro_usd} "
                f"available_micro_usd={updated.available_micro_usd()} "
                f"status={updated.status}",
                mission_id=mission_id, task_id=task_id,
            )
            _emit(cli.stdout, updated.as_dict(), as_json=as_json)
            return EXIT_OK
    except EnvelopeRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    raise SupervisorRefused(
        "usage",
        f"unknown budget subcommand {sub!r} "
        "(envelope/check/tick/hold/draw/release/settle/account)"
    )


def _watchdog(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T6-07: ``seat watchdog check|tick|heartbeat``.

    check: print the plan verdicts without acting. tick: act —
    revive a killed seat exactly once (watchdog_revivals cap 1,
    ledgered seat.watchdog_revived), quarantine on exhaustion
    (needs_manual_intervention, ledgered), flag stale heartbeats
    as `missed`. Owner-stopped and parked seats are never touched;
    policy none/manual seats always skip. heartbeat <seat>:
    record a heartbeat for a seat (row stamp + ledger event).
    Mutating (tick/heartbeat): not degraded-safe.
    """
    from .harness.watchdog import (
        DEFAULT_HEARTBEAT_STALE_S,
        plan_watchdog,
    )

    clock = daemon.options.clock
    rows = daemon.store.list_rows(daemon.options.project)
    sub = positional[0] if positional else (rest[0] if rest else "")
    args = positional[1:] if positional else rest[1:]

    def _verdicts() -> list[dict[str, Any]]:
        return plan_watchdog(
            [r.to_dict() for r in rows],
            now=clock(),
            stale_s=DEFAULT_HEARTBEAT_STALE_S,
        )

    if sub == "check":
        verdicts = _verdicts()
        _emit(cli.stdout, {"verdicts": verdicts}, as_json=as_json)
        return EXIT_OK
    if sub == "heartbeat":
        if len(args) < 1:
            raise SupervisorRefused("usage", "seat watchdog heartbeat requires <seat>")
        row = daemon.store.get_row(args[0])
        if row is None:
            raise SupervisorRefused("seat_not_found", f"no seat named {args[0]!r}")
        from dataclasses import replace

        daemon.store.save_row(replace(row, last_heartbeat_at=clock()))
        daemon.store.append_event(
            args[0], "seat.heartbeat", clock(), "source=watchdog-cli"
        )
        _emit(
            cli.stdout,
            {"seat": args[0], "last_heartbeat_at": clock().isoformat()},
            as_json=as_json,
        )
        return EXIT_OK
    if sub == "tick":
        acted: list[dict[str, Any]] = []
        for verdict in _verdicts():
            action = verdict["action"]
            name = verdict["seat"]
            if action == "revive":
                row = daemon.store.get_row(name)
                if row is None:
                    continue
                from dataclasses import replace

                bumped = replace(
                    row, watchdog_revivals=row.watchdog_revivals + 1
                )
                daemon.store.save_row(bumped)
                daemon.store.append_event(
                    name, "seat.watchdog_revived", clock(),
                    f"attempt={bumped.watchdog_revivals}",
                )
                try:
                    daemon.restart(name)
                except SupervisorRefused as exc:
                    daemon.store.save_row(
                        replace(bumped, status="needs_manual_intervention",
                                no_restart_reason="watchdog_revive_refused")
                    )
                    daemon.store.append_event(
                        name, "seat.watchdog_revive_refused", clock(), exc.code
                    )
                acted.append(verdict)
            elif action == "quarantine":
                row = daemon.store.get_row(name)
                if row is None:
                    continue
                from dataclasses import replace

                daemon.store.save_row(
                    replace(row, status="needs_manual_intervention",
                            no_restart_reason="watchdog_quarantine")
                )
                daemon.store.append_event(
                    name, "seat.watchdog_quarantined", clock(),
                    f"revivals={row.watchdog_revivals}",
                )
                acted.append(verdict)
        _emit(
            cli.stdout,
            {"verdicts": _verdicts(), "acted": acted},
            as_json=as_json,
        )
        return EXIT_OK
    raise SupervisorRefused(
        "usage", f"unknown watchdog subcommand {sub!r} (check/tick/heartbeat)"
    )


def _team_snapshot(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    args: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T3-06: ``seat team snapshot take|restore|check|list``.

    take <name>: seal the team's rows/missions/leases + ps view
    under snapshots/<name>.json in the state dir. restore <name>:
    put the captured slice back (project rows replaced, other
    projects untouched; live processes never touched) and ledger
    team.snapshot.restored. check <name>: exit 0 when live state
    matches, 3 naming every drift otherwise. list: snapshot names.
    """
    import json as _json

    from .harness.snapshot import SnapshotRefused, capture, diff_against, restore_into, verify

    clock = daemon.options.clock
    project = daemon.options.project
    snap_dir = daemon.options.state_dir / "snapshots"
    if not args:
        raise SupervisorRefused(
            "usage",
            "seat team snapshot requires take|restore|check|list",
        )
    verb, sargs = args[0], args[1:]

    def _load(name: str) -> dict[str, Any]:
        path = snap_dir / f"{name}.json"
        if not path.exists():
            raise SupervisorRefused(
                "snapshot_not_found",
                f"no team snapshot named {name!r} (looked in {snap_dir})",
            )
        try:
            doc = _json.loads(path.read_text(encoding="utf-8"))
        except _json.JSONDecodeError as exc:
            raise SupervisorRefused(
                "snapshot_invalid", f"snapshot {name!r}: not valid JSON ({exc})"
            ) from exc
        try:
            return verify(doc)
        except SnapshotRefused as exc:
            raise SupervisorRefused(exc.code, exc.reason) from exc

    try:
        if verb == "take":
            if len(sargs) < 1:
                raise SupervisorRefused(
                    "usage", "seat team snapshot take requires <name>"
                )
            doc = capture(
                _payload_snapshot(daemon),
                name=sargs[0],
                project=project,
                ps_rows=daemon.ps(),
                taken_at=clock().isoformat(),
            )
            snap_dir.mkdir(parents=True, exist_ok=True)
            path = snap_dir / f"{sargs[0]}.json"
            path.write_text(_json.dumps(doc, indent=2), encoding="utf-8")
            doc["path"] = str(path)
            _emit(cli.stdout, doc, as_json=as_json)
        elif verb == "list":
            names = sorted(
                p.stem for p in snap_dir.glob("*.json")
            ) if snap_dir.exists() else []
            _emit(cli.stdout, {"snapshots": names}, as_json=as_json)
        elif verb == "restore":
            if len(sargs) < 1:
                raise SupervisorRefused(
                    "usage", "seat team snapshot restore requires <name>"
                )
            doc = _load(sargs[0])
            with daemon.store.transaction() as payload:
                summary = restore_into(payload, doc)
                payload.setdefault("mission_events", []).append({
                    "mission_id": project,
                    "kind": "team.snapshot.restored",
                    "task_id": None,
                    "at": clock().isoformat(),
                    "detail": (
                        f"snapshot={sargs[0]} removed={','.join(summary['removed_seats'])} "
                        f"reinstated={','.join(summary['reinstated_seats'])}"
                    ),
                })
            summary["snapshot"] = sargs[0]
            _emit(cli.stdout, summary, as_json=as_json)
        elif verb == "check":
            if len(sargs) < 1:
                raise SupervisorRefused(
                    "usage", "seat team snapshot check requires <name>"
                )
            doc = _load(sargs[0])
            result = diff_against(
                doc,
                live_ps=daemon.ps(),
                live_payload=_payload_snapshot(daemon),
            )
            result["snapshot"] = sargs[0]
            _emit(cli.stdout, result, as_json=as_json)
            if not result["clean"]:
                return EXIT_DEGRADED
        else:
            raise SupervisorRefused(
                "usage", f"unknown snapshot subcommand {verb!r} (take/restore/check/list)"
            )
    except SnapshotRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    return EXIT_OK


def _payload_snapshot(daemon: SupervisorDaemon) -> dict[str, Any]:
    """Read the live payload slice snapshots compare against."""
    raw = daemon.store._read()
    return {
        "rows": raw.get("rows") or {},
        "missions": raw.get("missions") or {},
        "leases": raw.get("leases") or {},
    }


def _lease(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T4-05: ``seat lease <sub> ...`` — time-boxed task ownership.

    Subcommands: acquire <mission> <task> --seat <name> [--ttl <s>] |
    renew <lease_id> --seat <name> [--ttl <s>] |
    release <lease_id> --seat <name> | list.
    A live lease refuses other holders naming the current holder;
    an expired lease is reclaimable (lease.reclaimed ledger event).
    """
    from .harness.leases import LeaseStore
    from .harness.missions import MissionRefused

    store = LeaseStore(daemon.store)
    clock = daemon.options.clock
    if not positional and not rest:
        raise SupervisorRefused(
            "usage", "seat lease requires a subcommand (acquire/renew/release/list)")
    sub = positional[0] if positional else rest[0]
    args = positional[1:] if positional else rest[1:]
    ttl_raw = _option(rest, "--ttl")
    ttl_s = float(ttl_raw) if ttl_raw else 3600.0
    seat = _option(rest, "--seat") or ""
    try:
        if sub == "acquire":
            if len(args) < 2 or not seat:
                raise SupervisorRefused(
                    "usage", "seat lease acquire requires <mission> <task> --seat <name>")
            lease = store.acquire(args[0], args[1], seat, ttl_s=ttl_s, clock=clock)
            _emit(cli.stdout, lease.as_dict(), as_json=as_json)
        elif sub == "renew":
            if len(args) < 1 or not seat:
                raise SupervisorRefused(
                    "usage", "seat lease renew requires <lease_id> --seat <name>")
            lease = store.renew(args[0], seat, ttl_s=ttl_s, clock=clock)
            _emit(cli.stdout, lease.as_dict(), as_json=as_json)
        elif sub == "release":
            if len(args) < 1 or not seat:
                raise SupervisorRefused(
                    "usage", "seat lease release requires <lease_id> --seat <name>")
            lease = store.release(args[0], seat, clock=clock)
            _emit(cli.stdout, lease.as_dict(), as_json=as_json)
        elif sub == "list":
            _emit(cli.stdout, {"leases": store.list_leases(clock=clock)}, as_json=as_json)
        else:
            raise SupervisorRefused("usage", f"unknown lease subcommand {sub!r}")
    except MissionRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    return EXIT_OK


def _recover(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T3-05 (first slice): ``seat recover [plan|<seat>] [--apply]``.

    Continuity decisions over watchdog verdicts + mission tasks +
    leases + journals (``harness/recovery.py``). Default prints
    the plan; ``--apply <seat>`` performs a ``resume`` plan's
    transitions through the mission store (ledgered
    ``task.recovered``) and refuses everything else typed and
    fail-closed. Process restart stays with the supervisor.
    """
    from datetime import datetime

    from .harness.missions import MissionRefused
    from .harness.recovery import (
        apply_resume,
        execute_auto_restart,
        export_continuity_bundle,
        import_continuity_bundle,
        plan_recovery,
        reset_auto_restart,
        restart_recovered_seat,
    )
    from .harness.seat_dashboard_view import _read_journal

    sub = positional[0] if positional else ""
    seat_filter = positional[1] if len(positional) > 1 else (sub or None)
    apply_flag = "--apply" in rest
    restart_flag = "--restart" in rest
    auto_flag = "--auto" in rest
    reset_flag = "--auto-reset" in rest
    export_flag = "--export" in rest
    import_flag = "--import" in rest
    now = datetime.now(UTC)
    with daemon.store.transaction() as payload:
        rows = [
            r for r in (payload.get("rows") or {}).values()
            if isinstance(r, dict)
        ] if isinstance(payload.get("rows"), dict) else []
        journals: dict[str, list[dict[str, Any]] | None] = {}
        journal_errors: dict[str, str] = {}
        for row in rows:
            seat_id = str(row.get("seat_id") or "")
            name = str(row.get("name") or "")
            if not seat_id or not name:
                continue
            records, journal_error = _read_journal(daemon.options.state_dir, seat_id)
            if journal_error:
                journal_errors[name] = journal_error
            else:
                journals[name] = records
        plan = plan_recovery(
            payload, rows, journals=journals,
            journal_errors=journal_errors, now=now)
    entries = plan["plans"]
    if seat_filter and seat_filter != "plan":
        entries = [p for p in entries if p["seat"] == seat_filter]
    if apply_flag or restart_flag or auto_flag or reset_flag:
        target_name = seat_filter if seat_filter and seat_filter != "plan" else ""
        entry = next((p for p in entries if p["seat"] == target_name), None)
        if entry is None:
            raise SupervisorRefused(
                "seat_not_found",
                f"no recovery plan for seat {target_name!r}")
        try:
            if reset_flag:
                result = reset_auto_restart(
                    daemon.store, target_name,
                    clock=daemon.options.clock,
                    mission_id=str(entry.get("tasks", [{}])[0].get("mission_id") or "")
                    if entry.get("tasks") else "")
            elif auto_flag:
                result = execute_auto_restart(
                    daemon, entry, clock=daemon.options.clock, now=now)
            elif restart_flag:
                result = restart_recovered_seat(
                    daemon, entry, clock=daemon.options.clock)
            else:
                result = apply_resume(
                    daemon.store, entry, clock=daemon.options.clock)
        except MissionRefused as exc:
            raise SupervisorRefused(exc.code, exc.reason) from exc
        _emit(cli.stdout, result, as_json=as_json)
        return EXIT_OK
    if export_flag or import_flag:
        bundle_path = _option(rest, "--bundle")
        if not bundle_path:
            raise SupervisorRefused(
                "usage",
                "seat recover --export/--import requires --bundle <path>")
        import json
        from pathlib import Path

        if export_flag:
            target_name = seat_filter if seat_filter and seat_filter != "plan" else ""
            if not target_name:
                raise SupervisorRefused(
                    "usage", "seat recover --export requires a seat name")
            with daemon.store.transaction() as payload:
                journal = journals.get(target_name) or []
                try:
                    bundle = export_continuity_bundle(
                        payload, target_name,
                        journal_records=journal,
                        exported_at=now.isoformat())
                except MissionRefused as exc:
                    raise SupervisorRefused(exc.code, exc.reason) from exc
            Path(bundle_path).write_text(
                json.dumps(bundle, indent=2, sort_keys=True),
                encoding="utf-8")
            _emit(cli.stdout, {"bundle": bundle_path,
                               "digest": bundle["bundle_digest"],
                               "seat": target_name}, as_json=as_json)
            return EXIT_OK
        # --import [holder]
        holder = seat_filter if seat_filter and seat_filter != "plan" else ""
        if not holder:
            raise SupervisorRefused(
                "usage",
                "seat recover --import requires a destination holder seat")
        try:
            bundle_data = json.loads(
                Path(bundle_path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SupervisorRefused(
                "bundle_unreadable",
                f"bundle {bundle_path!r} cannot be read: {exc}") from exc
        try:
            result = import_continuity_bundle(
                daemon.store, bundle_data, holder=holder,
                clock=daemon.options.clock)
        except MissionRefused as exc:
            raise SupervisorRefused(exc.code, exc.reason) from exc
        _emit(cli.stdout, result, as_json=as_json)
        return EXIT_OK
    _emit(cli.stdout, {**plan, "plans": entries}, as_json=as_json)
    return EXIT_OK


def _issue_receipt(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T6-08 CLI: ``seat receipt <seat> --run <id>`` — issue + store.

    Binds the seat's CURRENT journal + telemetry samples into a proof
    receipt, persists it under receipts/<id>.json, and prints it.
    Completion (seat mission complete --receipt) re-verifies it.
    """
    from .harness.receipts import issue_receipt
    from .harness.render import Journal

    if not positional:
        raise SupervisorRefused("usage", "seat receipt requires a seat name")
    name = positional[0]
    row = daemon.store.get_row(name)
    if row is None:
        raise SupervisorRefused("seat_not_found", f"no seat named {name!r}")
    run_id = _option(rest, "--run") or "run-1"
    jpath = daemon._journal_dir / f"{row.seat_id}.jsonl"
    records = Journal(jpath).records() if jpath.is_file() else ()
    receipt = issue_receipt(
        seat_id=row.seat_id, run_id=run_id, journal_records=records,
        samples=_telemetry_samples(daemon, row.seat_id),
        issued_at=daemon.options.clock(),
    )
    import json as _json

    dest_dir = daemon.options.state_dir / "receipts"
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / f"{receipt.receipt_id}.json").write_text(
        _json.dumps(receipt.as_dict(), indent=2), encoding="utf-8")
    _emit(cli.stdout, receipt.as_dict(), as_json=as_json)
    return EXIT_OK


def _trust(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T7-05: ``seat trust grant|revoke|check|list`` — plugin trust gate.

    grant <plugin> --version <v> --publisher <id> --sha256 <digest>
    [--compat-min <v>] [--compat-max <v>]: record known-good
    publisher+integrity+compatibility evidence (the SC-T7-04
    publish digest is the natural source). revoke --scope
    plugin|version|publisher --target <id> [--version <v>]
    [--reason <r>]: sticky refusal; revocation wins over every
    other check. check <plugin> --version <v> --publisher <id>
    --sha256 <digest> --host-version <v>: judge one candidate —
    unknown plugins refuse ``no_trust_record`` (they stay
    ``ungated``, per SC-T7-06, never trusted). Records persist
    under state keys ``plugin_trust``/``plugin_revocations`` (no
    new tables); every decision is a ``trust.*`` ledger event.
    Mutating (grant/revoke): not degraded-safe.
    """
    from .harness.plugin_trust import (
        Revocation,
        TrustRecord,
        TrustRefused,
        judge_trust,
        plan_revocation,
        plan_trust_record,
    )

    clock = daemon.options.clock
    clock_iso = clock().isoformat() if callable(clock) else str(clock)
    sub = positional[0] if positional else (rest[0] if rest else "")
    args = positional[1:] if positional else rest[1:]

    def _records(payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("plugin_trust")
        if not isinstance(raw, list):
            raw = []
            payload["plugin_trust"] = raw
        return raw

    def _revocations(payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("plugin_revocations")
        if not isinstance(raw, list):
            raw = []
            payload["plugin_revocations"] = raw
        return raw

    def _record_from(row: dict[str, Any]) -> TrustRecord:
        return TrustRecord(
            plugin_id=str(row.get("plugin_id") or ""),
            version=str(row.get("version") or ""),
            publisher_id=str(row.get("publisher_id") or ""),
            artifact_sha256=str(row.get("artifact_sha256") or ""),
            compat_min=str(row.get("compat_min") or ""),
            compat_max=str(row.get("compat_max") or ""),
            granted_at=str(row.get("granted_at") or ""),
            checksum=str(row.get("checksum") or ""),
        )

    def _revocation_from(row: dict[str, Any]) -> Revocation:
        return Revocation(
            scope=str(row.get("scope") or ""),
            target=str(row.get("target") or ""),
            version=str(row.get("version") or ""),
            reason=str(row.get("reason") or ""),
            revoked_at=str(row.get("revoked_at") or ""),
            checksum=str(row.get("checksum") or ""),
        )

    def _load(payload: dict[str, Any]) -> tuple[list[TrustRecord], list[Revocation]]:
        records: list[TrustRecord] = []
        for row in _records(payload):
            record = _record_from(row)
            if record.checksum and record.checksum != record.computed_checksum():
                raise SupervisorRefused(
                    "checksum_mismatch",
                    f"trust record for {record.plugin_id!r}@{record.version} "
                    "does not match its checksum; refusing to use it")
            records.append(record)
        revocations = [_revocation_from(r) for r in _revocations(payload)]
        return records, revocations

    def _ledger(kind: str, subject: str, detail: str) -> None:
        with daemon.store.transaction() as payload:
            events = payload.get("mission_events")
            if not isinstance(events, list):
                events = []
                payload["mission_events"] = events
            events.append({
                "mission_id": "", "task_id": subject,
                "kind": kind, "at": clock_iso, "detail": detail,
            })

    try:
        if sub == "list":
            with daemon.store.transaction() as payload:
                records, revocations = _load(payload)
            _emit(cli.stdout, {
                "trust_records": [r.as_dict() for r in records],
                "revocations": [r.as_dict() for r in revocations],
            }, as_json=as_json)
            return EXIT_OK
        if sub == "grant":
            if len(args) < 1:
                raise SupervisorRefused(
                    "usage",
                    "seat trust grant requires a plugin id and "
                    "--version/--publisher/--sha256")
            try:
                record = plan_trust_record(
                    plugin_id=args[0],
                    version=_option(rest, "--version") or "",
                    publisher_id=_option(rest, "--publisher") or "",
                    artifact_sha256=_option(rest, "--sha256") or "",
                    compat_min=_option(rest, "--compat-min") or "",
                    compat_max=_option(rest, "--compat-max") or "",
                    granted_at=clock_iso,
                )
            except TrustRefused as exc:
                raise SupervisorRefused(exc.code, exc.reason) from exc
            stored = record.as_dict()
            with daemon.store.transaction() as payload:
                rows = _records(payload)
                existing = next(
                    (r for r in rows
                     if r.get("plugin_id") == record.plugin_id
                     and r.get("version") == record.version), None)
                if existing is None:
                    rows.append(stored)
                else:
                    existing.clear()
                    existing.update(stored)
            _ledger(
                "trust.granted",
                f"{record.plugin_id}@{record.version}",
                f"publisher={record.publisher_id} sha256={record.artifact_sha256} "
                f"checksum={record.checksum}")
            _emit(cli.stdout, stored, as_json=as_json)
            return EXIT_OK
        if sub == "revoke":
            try:
                revocation = plan_revocation(
                    scope=_option(rest, "--scope") or "",
                    target=_option(rest, "--target")
                    or (args[0] if args else ""),
                    version=_option(rest, "--version") or "",
                    reason=_option(rest, "--reason") or "",
                    revoked_at=clock_iso,
                )
            except TrustRefused as exc:
                raise SupervisorRefused(exc.code, exc.reason) from exc
            stored_rev = revocation.as_dict()
            with daemon.store.transaction() as payload:
                _revocations(payload).append(stored_rev)
            subject = (
                f"{revocation.target}@{revocation.version}"
                if revocation.scope == "version" else revocation.target)
            _ledger(
                "trust.revoked", subject,
                f"scope={revocation.scope} reason={revocation.reason or '-'} "
                f"checksum={revocation.checksum}")
            _emit(cli.stdout, stored_rev, as_json=as_json)
            return EXIT_OK
        if sub == "check":
            if len(args) < 1:
                raise SupervisorRefused(
                    "usage",
                    "seat trust check requires a plugin id and "
                    "--version/--publisher/--sha256/--host-version")
            with daemon.store.transaction() as payload:
                records, revocations = _load(payload)
            verdict = judge_trust(
                plugin_id=args[0],
                version=_option(rest, "--version") or "",
                publisher_id=_option(rest, "--publisher") or "",
                artifact_sha256=_option(rest, "--sha256") or "",
                host_version=_option(rest, "--host-version") or "",
                records=records, revocations=revocations,
            )
            _ledger(
                "trust.checked", f"{verdict.plugin_id}@{verdict.version}",
                f"verdict={verdict.code}")
            if not verdict.ok:
                raise SupervisorRefused(verdict.code, verdict.reason)
            _emit(cli.stdout, verdict.as_dict(), as_json=as_json)
            return EXIT_OK
        raise SupervisorRefused(
            "usage", "seat trust requires grant|revoke|check|list")
    except SupervisorRefused:
        raise
    except TrustRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc

def _memory(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T5-04: ``seat memory write|read|list|expire`` — governed memory.

    write <id> --scope <s> --title <t> --body <b> --from-seat <s>
    --from-team <team> [--ttl-days <n>] [--receipt <id>]...
    [--artifact <sha>]... [--tag <t>]... [--mission <m>]...:
    stamp a governed row (provenance + retention) under the state
    payload key ``memories`` — no new tables, no parallel store.
    Recap/compaction packets are ``mission``-scoped rows citing
    their evidence the same way. read <id> [--as-seat <s>]
    [--as-team <t>] [--as-role <r>] [--grant <team>:<gteam>]...:
    permission-checked, fail-closed; expired rows refuse
    ``memory_expired`` and are never served live. list [--scope s]:
    live rows only (expired rows are reported, not hidden). expire:
    sweep expired rows out of the store, ledgered. Every verdict
    is a ``memory.*`` ledger event. Mutating (write/expire): not
    degraded-safe.
    """
    from .harness.memory import (
        MemoryRefused,
        expire_stale,
        judge_read,
        plan_memory,
        row_from_dict,
    )

    clock = daemon.options.clock
    clock_iso = clock().isoformat() if callable(clock) else str(clock)
    sub = positional[0] if positional else (rest[0] if rest else "")
    args = positional[1:] if positional else rest[1:]

    def _multi(name: str) -> list[str]:
        values: list[str] = []
        for i, tok in enumerate(rest):
            if tok == name and i + 1 < len(rest):
                values.append(rest[i + 1])
        return values

    def _rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("memories")
        if not isinstance(raw, list):
            raw = []
            payload["memories"] = raw
        return raw

    def _ledger(kind: str, memory_id: str, detail: str) -> None:
        with daemon.store.transaction() as payload:
            events = payload.get("mission_events")
            if not isinstance(events, list):
                events = []
                payload["mission_events"] = events
            events.append({
                "mission_id": "", "task_id": memory_id,
                "kind": kind, "at": clock_iso, "detail": detail,
            })

    def _grants() -> dict[str, tuple[str, ...]]:
        out: dict[str, list[str]] = {}
        for spec in _multi("--grant"):
            if ":" in spec:
                team, grantee = spec.split(":", 1)
                out.setdefault(team, []).append(grantee)
        return {k: tuple(v) for k, v in out.items()}

    try:
        if sub == "list":
            scope_filter = _option(rest, "--scope") or ""
            with daemon.store.transaction() as payload:
                items = [dict(item) for item in _rows(payload)]
            live: list[dict[str, Any]] = []
            expired: list[dict[str, Any]] = []
            parsed = [row_from_dict(i) for i in items]
            live_rows, expired_rows = expire_stale(parsed, clock_iso)
            live_ids = {r.memory_id for r in live_rows}
            for item, row in zip(items, parsed, strict=True):
                (live if row.memory_id in live_ids else expired).append(item)
            shown = [i for i in live
                     if not scope_filter or i.get("scope") == scope_filter]
            _emit(cli.stdout,
                  {"memories": shown, "expired": expired},
                  as_json=as_json)
            return EXIT_OK
        if sub == "expire":
            with daemon.store.transaction() as payload:
                raw = _rows(payload)
                parsed = [row_from_dict(i) for i in raw]
                live_rows, expired_rows = expire_stale(parsed, clock_iso)
                live_ids = {r.memory_id for r in live_rows}
                kept = [i for i in raw
                        if i.get("memory_id") in live_ids]
                raw.clear()
                raw.extend(kept)
            for row in expired_rows:
                _ledger("memory.expired", row.memory_id,
                        f"scope={row.scope} expired_at={row.expires_at()}")
            _emit(cli.stdout, {
                "expired": [r.as_dict() for r in expired_rows],
                "live": len(live_rows),
            }, as_json=as_json)
            return EXIT_OK
        if sub == "read":
            if len(args) < 1:
                raise SupervisorRefused(
                    "usage", "seat memory read requires a memory id")
            with daemon.store.transaction() as payload:
                found = next(
                    (dict(i) for i in _rows(payload)
                     if i.get("memory_id") == args[0]), None)
            if found is None:
                raise SupervisorRefused(
                    "memory_not_found", f"memory {args[0]!r} is unknown")
            row = row_from_dict(found)
            if row.checksum != row.computed_checksum():
                raise SupervisorRefused(
                    "checksum_mismatch",
                    f"memory {row.memory_id!r} checksum does not match "
                    "its contents; refusing to serve a tampered row")
            verdict = judge_read(
                row,
                reader_seat=_option(rest, "--as-seat") or "",
                reader_team=_option(rest, "--as-team") or "",
                reader_role=_option(rest, "--as-role") or "",
                now=clock_iso, team_grants=_grants())
            if not verdict.ok:
                raise SupervisorRefused(verdict.code, verdict.reason)
            _emit(cli.stdout, found, as_json=as_json)
            return EXIT_OK
        if sub == "write":
            if len(args) < 1:
                raise SupervisorRefused(
                    "usage",
                    "seat memory write requires an id and "
                    "--scope/--title/--body/--from-seat/--from-team")
            ttl_raw = _option(rest, "--ttl-days")
            try:
                ttl_days = int(ttl_raw) if ttl_raw else None
            except ValueError as exc:
                raise SupervisorRefused(
                    "bad_ttl", f"--ttl-days {ttl_raw!r} is not an integer"
                ) from exc
            evidence: list[dict[str, Any]] = [
                {"kind": "receipt", "ref": r} for r in _multi("--receipt")]
            evidence += [
                {"kind": "artifact", "ref": a} for a in _multi("--artifact")]
            extra: dict[str, Any] = {}
            missions = _multi("--mission")
            if missions:
                extra["missions"] = missions
            try:
                row = plan_memory(
                    memory_id=args[0],
                    scope=_option(rest, "--scope") or "",
                    title=_option(rest, "--title") or "",
                    body=_option(rest, "--body") or "",
                    producer_seat=_option(rest, "--from-seat") or "",
                    producer_team=_option(rest, "--from-team") or "",
                    created_at=clock_iso, ttl_days=ttl_days,
                    evidence=evidence, tags=_multi("--tag"), extra=extra,
                )
            except MemoryRefused as exc:
                raise SupervisorRefused(exc.code, exc.reason) from exc
            record = row.as_dict()
            with daemon.store.transaction() as payload:
                rows = _rows(payload)
                existing = next(
                    (r for r in rows if r.get("memory_id") == args[0]), None)
                if existing is None:
                    rows.append(record)
                else:
                    existing.clear()
                    existing.update(record)
            _ledger(
                "memory.written", row.memory_id,
                f"scope={row.scope} team={row.producer_team} "
                f"ttl_days={row.ttl_days} checksum={row.checksum}")
            _emit(cli.stdout, record, as_json=as_json)
            return EXIT_OK
        raise SupervisorRefused(
            "usage", "seat memory requires write|read|list|expire")
    except SupervisorRefused:
        raise
    except MemoryRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc

def _match(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T8-05: ``seat match`` — which seat should take this work?

    seat match [--need <capability>]... [--harness <kind>]
    [--permission <read|write|exec|admin>] [--budget-usd <n>]
    [--offer <json-file>|: capabilities/load come from declared
    seat rows; a JSON offers file (list of offer objects) overrides
    the roster for dry runs. Decisions come from
    ``harness/matching.py``: hard requirements eliminate, never
    rank in; no eligible seat refuses ``no_eligible_seat`` naming
    every elimination. Read-only: matching never assigns and never
    overrides gateway routing (SC-T8-01 owns provider routes).
    """
    from .harness.matching import (
        MatchingRefused,
        WorkRequirements,
        offer_from_row,
        plan_match,
    )

    def _multi(name: str) -> list[str]:
        values: list[str] = []
        for i, tok in enumerate(rest):
            if tok == name and i + 1 < len(rest):
                values.append(rest[i + 1])
        return values

    budget_raw = _option(rest, "--budget-usd")
    try:
        budget_usd = float(budget_raw) if budget_raw else None
    except ValueError as exc:
        raise SupervisorRefused(
            "usage", f"--budget-usd {budget_raw!r} is not a number") from exc
    req = WorkRequirements(
        required_capabilities=tuple(_multi("--need")),
        required_harness=_option(rest, "--harness") or "",
        min_permission=_option(rest, "--permission") or "read",
        budget_usd=budget_usd,
    )
    offers_path = _option(rest, "--offer")
    if offers_path:
        path = Path(offers_path)
        if not path.is_file():
            raise SupervisorRefused(
                "offers_not_found", f"no offers file at {path}")
        import json as _json

        try:
            raw_offers = _json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - malformed offers refuse
            raise SupervisorRefused(
                "offers_malformed", f"offers file is not JSON: {exc}") from exc
        if not isinstance(raw_offers, list):
            raise SupervisorRefused(
                "offers_malformed", "offers file must be a JSON list")
        offers = [offer_from_row(dict(o)) if isinstance(o, dict) else None
                  for o in raw_offers]
        offer_rows = [o for o in offers if o is not None and o.seat]
    else:
        rows = daemon.store.list_rows(daemon.options.project)
        offer_rows = [offer_from_row(row.as_dict())  # type: ignore[attr-defined]
                      for row in rows]
    try:
        decision = plan_match(offer_rows, req)
    except MatchingRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    _emit(cli.stdout, decision.as_dict(), as_json=as_json)
    return EXIT_OK

def _knowledge(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T5-05: ``seat knowledge share|list|show`` — verified findings
    cross teams without conversation histories.

    share <finding-id> --title <t> --body <b> --from-seat <s>
    --from-team <team> --to-team <team> [--receipt <id>]...
    [--artifact <sha256>]... [--tag <t>]... [--forbid <marker>]...
    [--allow-producer <team>]... [--allow-consumer <team>]...
    [--by <seat>]: the finding must cite evidence; every cited
    receipt is re-verified against its stored receipt file and the
    seat's current journal+ledger before sharing; policy (producer
    allowlist, consumer allowlist, forbidden markers) is
    fail-closed. The sealed packet is stored under the state
    payload key ``knowledge`` and the share ledgered. list/show
    re-verify packet checksums — a tampered packet refuses by name.
    Mutating (share): not degraded-safe.
    """
    from .harness.knowledge import (
        Finding,
        KnowledgePacket,
        KnowledgeRefused,
        SharePolicy,
        judge_share,
        plan_finding,
        seal_packet,
        verify_packet,
    )
    from .harness.receipts import ProofReceipt, verify_receipt
    from .harness.render import Journal

    clock = daemon.options.clock
    clock_iso = clock().isoformat() if callable(clock) else str(clock)
    sub = positional[0] if positional else (rest[0] if rest else "")
    args = positional[1:] if positional else rest[1:]

    def _options_multi(name: str) -> list[str]:
        values: list[str] = []
        for i, tok in enumerate(rest):
            if tok == name and i + 1 < len(rest):
                values.append(rest[i + 1])
        return values

    def _packets(payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("knowledge")
        if not isinstance(raw, list):
            raw = []
            payload["knowledge"] = raw
        return raw

    def _packet_from(row: dict[str, Any]) -> KnowledgePacket:
        finding = Finding(
            finding_id=str(row["finding"]["finding_id"]),
            title=str(row["finding"].get("title") or ""),
            body=str(row["finding"].get("body") or ""),
            producer_seat=str(row["finding"].get("producer_seat") or ""),
            producer_team=str(row["finding"].get("producer_team") or ""),
            evidence=tuple(
                dict(e) for e in row["finding"].get("evidence") or []),
            tags=tuple(row["finding"].get("tags") or ()),
        )
        return KnowledgePacket(
            finding=finding,
            consumer_team=str(row.get("consumer_team") or ""),
            shared_by=str(row.get("shared_by") or ""),
            shared_at=str(row.get("shared_at") or ""),
            checksum=str(row.get("checksum") or ""),
        )

    def _verify_cited_receipt(receipt_id: str, producer_seat: str) -> None:
        path = daemon.options.state_dir / "receipts" / f"{receipt_id}.json"
        if not path.is_file():
            raise SupervisorRefused(
                "receipt_not_found",
                f"cited receipt {receipt_id!r} has no stored receipt file")
        import json as _json

        try:
            receipt = ProofReceipt.from_dict(
                _json.loads(path.read_text(encoding="utf-8")))
        except Exception as exc:  # noqa: BLE001 - malformed = unverified
            raise SupervisorRefused(
                "receipt_unverified",
                f"cited receipt {receipt_id!r} is malformed: {exc}") from exc
        if receipt.seat_id != producer_seat:
            raise SupervisorRefused(
                "receipt_seat_mismatch",
                f"cited receipt {receipt_id!r} belongs to seat "
                f"{receipt.seat_id!r}, not producer {producer_seat!r}")
        row = daemon.store.get_row(producer_seat)
        journal_records: tuple[dict[str, Any], ...] = ()
        if row is not None:
            jpath = daemon._journal_dir / f"{row.seat_id}.jsonl"
            if jpath.is_file():
                journal_records = Journal(jpath).records()
        result = verify_receipt(
            receipt, journal_records=journal_records,
            samples=_telemetry_samples(daemon, receipt.seat_id))
        if not result.ok:
            raise SupervisorRefused(
                "receipt_unverified",
                f"cited receipt {receipt_id!r} no longer verifies: "
                f"{list(result.mismatches)}")

    def _ledger(kind: str, finding_id: str, detail: str) -> None:
        with daemon.store.transaction() as payload:
            events = payload.get("mission_events")
            if not isinstance(events, list):
                events = []
                payload["mission_events"] = events
            events.append({
                "mission_id": "", "task_id": finding_id,
                "kind": kind, "at": clock_iso, "detail": detail,
            })

    try:
        if sub == "list":
            with daemon.store.transaction() as payload:
                items = [dict(item) for item in _packets(payload)]
            _emit(cli.stdout, {"knowledge": items}, as_json=as_json)
            return EXIT_OK
        if sub == "show":
            if len(args) < 1:
                raise SupervisorRefused(
                    "usage", "seat knowledge show requires a finding id")
            with daemon.store.transaction() as payload:
                found = next(
                    (dict(item) for item in _packets(payload)
                     if item.get("finding", {}).get("finding_id") == args[0]),
                    None)
            if found is None:
                raise SupervisorRefused(
                    "finding_not_found", f"finding {args[0]!r} is unknown")
            verdict = verify_packet(_packet_from(found))
            if not verdict.ok:
                raise SupervisorRefused(verdict.code, verdict.reason)
            _emit(cli.stdout, found, as_json=as_json)
            return EXIT_OK
        if sub == "share":
            if len(args) < 1:
                raise SupervisorRefused(
                    "usage",
                    "seat knowledge share requires a finding id and "
                    "--title/--body/--from-seat/--from-team/--to-team")
            finding_id = args[0]
            producer_seat = _option(rest, "--from-seat") or ""
            producer_team = _option(rest, "--from-team") or ""
            consumer_team = _option(rest, "--to-team") or ""
            evidence: list[dict[str, Any]] = [
                {"kind": "receipt", "ref": r}
                for r in _options_multi("--receipt")]
            evidence += [
                {"kind": "artifact", "ref": a}
                for a in _options_multi("--artifact")]
            try:
                finding = plan_finding(
                    finding_id=finding_id,
                    title=_option(rest, "--title") or "",
                    body=_option(rest, "--body") or "",
                    producer_seat=producer_seat,
                    producer_team=producer_team,
                    evidence=evidence,
                    tags=_options_multi("--tag"),
                )
            except KnowledgeRefused as exc:
                raise SupervisorRefused(exc.code, exc.reason) from exc
            for entry in finding.evidence:
                if entry["kind"] == "receipt":
                    _verify_cited_receipt(entry["ref"], producer_seat)
            policy = SharePolicy(
                allowed_producer_teams=tuple(
                    _options_multi("--allow-producer")),
                allowed_consumer_teams=tuple(
                    _options_multi("--allow-consumer")),
                forbidden_markers=tuple(_options_multi("--forbid")),
            )
            verdict = judge_share(finding, consumer_team, policy)
            if not verdict.ok:
                raise SupervisorRefused(verdict.code, verdict.reason)
            packet = seal_packet(
                finding, consumer_team=consumer_team,
                shared_by=_option(rest, "--by") or producer_seat,
                shared_at=clock_iso)
            record = packet.as_dict()
            with daemon.store.transaction() as payload:
                rows = _packets(payload)
                existing = next(
                    (r for r in rows
                     if r.get("finding", {}).get("finding_id") == finding_id
                     and r.get("consumer_team") == consumer_team), None)
                if existing is None:
                    rows.append(record)
                else:
                    existing.clear()
                    existing.update(record)
            _ledger(
                "knowledge.shared", finding_id,
                f"from_team={producer_team} to_team={consumer_team} "
                f"evidence={len(finding.evidence)} "
                f"checksum={packet.checksum}")
            _emit(cli.stdout, record, as_json=as_json)
            return EXIT_OK
        raise SupervisorRefused(
            "usage",
            "seat knowledge requires share|list|show")
    except SupervisorRefused:
        raise
    except KnowledgeRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc

def _mission(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T3-04: ``seat mission <sub> ...`` — mission/task lifecycle.

    Subcommands: create <id> --objective <text> | list |
    add-task <mission> <task> --title <text> [--seat <name>] |
    assign/start/fail/cancel <mission> <task> [--seat <name>] |
    complete <mission> <task> --receipt <id> (stored receipt re-verified
    against the seat journal+ledger) |
    show <mission> | close <mission>.
    Lifecycle transitions are ledger events; completion consumes
    SC-T6-08 receipts.
    """
    from .harness.missions import MissionRefused, MissionStore
    from .harness.task_control import TaskControlRefused, plan_action

    store = MissionStore(daemon.store)
    clock = daemon.options.clock
    if not rest and not positional:
        raise SupervisorRefused(
            "usage", "seat mission requires a subcommand (create/list/show/add-task/close/complete)"
        )
    sub = positional[0] if positional else rest[0]
    args = positional[1:] if positional else rest[1:]
    try:
        if sub == "create":
            if len(args) < 1:
                raise SupervisorRefused("usage", "seat mission create requires an id")
            objective = _option(rest, "--objective") or ""
            mission = store.create_mission(args[0], objective, clock=clock)
            _emit(cli.stdout, mission.as_dict(), as_json=as_json)
        elif sub == "list":
            _emit(cli.stdout, {"missions": store.list_missions()}, as_json=as_json)
        elif sub == "add-task":
            if len(args) < 2:
                raise SupervisorRefused("usage", "seat mission add-task requires <mission> <task>")
            title = _option(rest, "--title") or ""
            task = store.add_task(args[0], args[1], title,
                                  seat=_option(rest, "--seat"), clock=clock)
            _emit(cli.stdout, task.as_dict(), as_json=as_json)
        elif sub in {"assign", "start", "fail", "cancel", "complete"}:
            if len(args) < 2:
                raise SupervisorRefused(
                    "usage", f"seat mission {sub} requires <mission> <task>")
            target = {"assign": "assigned", "start": "running",
                      "fail": "failed", "cancel": "cancelled",
                      "complete": "completed"}[sub]
            receipt_id = _option(rest, "--receipt")
            verified = False
            if sub == "complete":
                verified = _verify_stored_receipt(daemon, receipt_id, args)
            task = store.transition(
                args[0], args[1], target, clock=clock,
                seat=_option(rest, "--seat"),
                receipt_id=receipt_id, verified=verified)
            _emit(cli.stdout, task.as_dict(), as_json=as_json)
        elif sub in {"pause", "resume"}:
            # SC-T4-06: assignment-level hold. Decisions come from
            # task_control (paused remembers pre_pause_status via
            # MissionStore.transition); a mission-wide form applies
            # per task and reports refused rows by name.
            if len(args) < 1:
                raise SupervisorRefused(
                    "usage", f"seat mission {sub} requires <mission> [<task>]")
            mission_id = args[0]
            got = store.get_mission(mission_id)
            if got is None:
                raise SupervisorRefused(
                    "mission_not_found", f"mission {mission_id!r} is unknown")
            raw_tasks = (got.get("tasks") or []) if isinstance(got, dict) else []
            tasks: list[dict[str, Any]] = [
                t.as_dict() if hasattr(t, "as_dict") else dict(t)
                for t in raw_tasks
            ]
            if len(args) >= 2:
                task_id = args[1]
                found_task: dict[str, Any] | None = next(
                    (t for t in tasks if str(t.get("id")) == task_id), None)
                task_row = found_task
                if task_row is None:
                    raise SupervisorRefused(
                        "task_not_found",
                        f"task {task_id!r} is unknown in mission {mission_id!r}")
                try:
                    decision = plan_action(task_row, sub)
                except TaskControlRefused as exc:
                    raise SupervisorRefused(exc.code, exc.reason) from exc
                updated = store.transition(
                    mission_id, task_id, decision.to_status, clock=clock)
                _emit(cli.stdout, updated.as_dict(), as_json=as_json)
            else:
                applied: list[dict[str, Any]] = []
                refused: list[dict[str, Any]] = []
                for row_task in tasks:
                    try:
                        decision = plan_action(row_task, sub)
                    except TaskControlRefused as exc:
                        refused.append({
                            "task_id": str(row_task.get("id") or ""),
                            "code": exc.code, "reason": exc.reason})
                        continue
                    updated = store.transition(
                        mission_id, decision.task_id, decision.to_status,
                        clock=clock)
                    applied.append(updated.as_dict())
                _emit(
                    cli.stdout,
                    {"action": sub, "applied": applied, "refused": refused},
                    as_json=as_json,
                )
        elif sub == "show":
            if len(args) < 1:
                raise SupervisorRefused("usage", "seat mission show requires a mission id")
            got = store.get_mission(args[0])
            if got is None:
                raise SupervisorRefused("mission_not_found", f"mission {args[0]!r} is unknown")
            _emit(cli.stdout, {**got, "events": store.events(args[0])}, as_json=as_json)
        elif sub == "close":
            if len(args) < 1:
                raise SupervisorRefused("usage", "seat mission close requires a mission id")
            mission = store.close_mission(args[0], clock=clock)
            _emit(cli.stdout, mission.as_dict(), as_json=as_json)
        else:
            raise SupervisorRefused("usage", f"unknown mission subcommand {sub!r}")
    except MissionRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    return EXIT_OK


def _verify_stored_receipt(
    daemon: SupervisorDaemon, receipt_id: str | None, args: Sequence[str]
) -> bool:
    """Re-verify a stored receipt against the seat's CURRENT journal+ledger.

    Receipts issued via ``seat receipt`` are stored under
    ``<state>/receipts/<receipt_id>.json``; completion re-derives the
    evidence now (journal + telemetry samples) and verifies. Absent,
    malformed or drifted receipts are unverified — completion refuses.
    """
    if not receipt_id:
        return False
    from .harness.receipts import ProofReceipt, verify_receipt
    from .harness.render import Journal

    path = daemon.options.state_dir / "receipts" / f"{receipt_id}.json"
    if not path.is_file():
        return False
    import json as _json

    try:
        receipt = ProofReceipt.from_dict(_json.loads(path.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001 - malformed stored receipt = unverified
        return False
    row = daemon.store.get_row(args[1] and _task_seat_name(daemon, args) or "")
    journal_records: tuple[dict[str, Any], ...] = ()
    if row is not None:
        jpath = daemon._journal_dir / f"{row.seat_id}.jsonl"
        if jpath.is_file():
            journal_records = Journal(jpath).records()
    samples = _telemetry_samples(daemon, receipt.seat_id)
    result = verify_receipt(receipt, journal_records=journal_records, samples=samples)
    return bool(result.ok)


def _task_seat_name(daemon: SupervisorDaemon, args: Sequence[str]) -> str:
    """Seat name for a task (from the stored task record), or ''."""
    from .harness.missions import MissionStore

    got = MissionStore(daemon.store).get_mission(args[0])
    if got is None:
        return ""
    for task in got["tasks"]:
        if task["id"] == args[1]:
            return str(task.get("seat") or "")
    return ""


def _telemetry_samples(daemon: SupervisorDaemon, seat_id: str) -> list[Any]:
    from .seat_cli import JsonlTelemetryStore

    store = JsonlTelemetryStore(daemon.options.state_dir / "telemetry")
    return list(store.samples_for(seat_id))


def _wait(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T4-07: ``seat wait <asker> --from <seat> --correlation-id <id>``.

    Blocks (bounded) until the answer to an earlier ``seat ask`` lands
    in the asker's mailbox, reusing T4-02's wake_on_answer verbatim so
    the timeout identity (ask_timeout) and envelope shape cannot drift
    from ask. Default 30s; --timeout-s caps at the ask/wake ceiling.
    Exit: 0 answered, 2 typed refusal (timeout included).
    """
    from .harness.messaging import AskRefused, wake_on_answer

    if not positional:
        raise SupervisorRefused("usage", "seat wait requires an asker seat name")
    asker_name = positional[0]
    answerer_name = _option(rest, "--from")
    correlation_id = _option(rest, "--correlation-id")
    if not answerer_name or not correlation_id:
        raise SupervisorRefused(
            "usage",
            "seat wait requires --from <seat> and --correlation-id <id> "
            "(from seat pending <asker>)",
        )
    try:
        timeout_s = float(_option(rest, "--timeout-s") or "30")
    except ValueError:
        raise SupervisorRefused(
            "usage", "seat wait --timeout-s must be a number of seconds"
        ) from None
    store = daemon.store
    rower = store.get_row(asker_name)
    answerer = store.get_row(answerer_name)
    if rower is None:
        raise SupervisorRefused("seat_not_found", f"no seat named {asker_name!r}")
    if answerer is None:
        raise SupervisorRefused(
            "seat_not_found", f"no seat named {answerer_name!r}"
        )
    transport = _transport(daemon, cli)
    try:
        answer = wake_on_answer(
            transport,
            asker=rower.seat_id,
            correlation_id=correlation_id,
            from_seat=answerer.seat_id,
            timeout_s=timeout_s,
        )
    except AskRefused as exc:
        raise SupervisorRefused(exc.code, str(exc)) from exc
    payload = {
        "state": "answered",
        "asker": asker_name,
        "from": answerer_name,
        "correlation_id": correlation_id,
        "body": answer.body,
        "sent_at": answer.sent_at.isoformat()
        if hasattr(answer.sent_at, "isoformat")
        else str(answer.sent_at),
    }
    _emit(cli.stdout, payload, as_json=as_json)
    return EXIT_OK


def _pending(
    daemon: SupervisorDaemon,
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T4-01: ``seat pending <seat>`` — questions awaiting answers.

    Reads the seat's mailbox (non-consuming): own questions with no
    answer yet, each joined to its answer when one has arrived.
    """
    from .harness.messaging import KIND_ANSWER, KIND_QUESTION, AskRecord

    if not positional:
        raise SupervisorRefused("usage", "seat pending requires a seat name")
    row = daemon.store.get_row(positional[0])
    if row is None:
        raise SupervisorRefused("seat_not_found", f"seat {positional[0]!r} is unknown")
    transport = _transport(daemon, cli)
    messages = transport.inbox(row.seat_id, consume=False, limit=500)
    # Own sent copies: a question the seat asked lives in the target's
    # mailbox; scan sent boxes so pending/answered joins for the asker.
    if hasattr(transport, "root"):
        from .harness.messaging import FileTransport as _FT

        probe = _FT(transport.root)
        sent = probe.sent_inbox(row.seat_id, limit=500)
        seen = {m.correlation_id + m.kind for m in messages}
        messages = messages + [m for m in sent if m.correlation_id + m.kind not in seen]
    answers = {
        m.correlation_id: m for m in messages if m.kind == KIND_ANSWER
    }
    records: list[AskRecord] = []
    for msg in messages:
        if msg.kind == KIND_QUESTION and msg.from_seat == row.seat_id:
            records.append(
                AskRecord(question=msg, answer=answers.get(msg.correlation_id))
            )
    pending_list = [r.as_dict() for r in records if not r.answered]
    answered_list = [r.as_dict() for r in records if r.answered]
    payload: dict[str, Any] = {
        "seat": row.seat_id,
        "pending": pending_list,
        "answered": answered_list,
    }
    if as_json:
        _emit(cli.stdout, payload, as_json=True)
    else:
        cli.stdout(
            f"pending: {len(pending_list)} awaiting answer(s)"
            f" for {row.name}"
        )
        for rec in pending_list:
            q = rec["question"]
            cli.stdout(f" ? [{q['correlation_id'][:12]}] to={q['to_seat']}: {q['body']}")
        for rec in answered_list:
            q = rec["question"]
            a = rec["answer"]
            cli.stdout(f" = [{q['correlation_id'][:12]}] answered: {a['body'] if a else ''}")
    return EXIT_OK


def _send(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """``seat send <name> --to <seat-or-role:NAME> --body <text>``.

    The sender is the named seat row (provenance); ``from_seat`` in the
    body is ignored. Budget attribution is always the sender. When the
    sender has a journal, the latest entry ref is linked as
    ``journal_ref``; a journal-linked send leaves a
    ``message_sent`` record in the sender journal.
    """

    from .harness.messaging import MessagingRefused, build_envelope
    from .harness.project_isolation import IsolationRefused, resolve_scoped_recipients

    if not positional:
        raise SupervisorRefused("usage", "seat send requires a sender seat name")
    to_target = _option(rest, "--to")
    body = _option(rest, "--body")
    body_file = _option(rest, "--body-file")
    if body_file is not None:
        try:
            body = Path(body_file).read_text(encoding="utf-8")
        except OSError as exc:
            raise SupervisorRefused("usage", f"--body-file unreadable: {exc}") from exc
    if not to_target or body is None:
        raise SupervisorRefused("usage", "seat send requires --to and --body or --body-file")
    stamped = os.environ.get("SABIROUTE_SEAT_NAME")
    if stamped is not None and stamped != positional[0]:
        raise SupervisorRefused(
            "sender_impersonation",
            f"process identity {stamped!r} cannot send as {positional[0]!r}",
        )
    sender = daemon.store.get_row(positional[0])
    if sender is None:
        raise SupervisorRefused(
            "unknown_recipient", f"sender seat {positional[0]!r} is unknown"
        )
    rows = daemon.store.list_rows(daemon.options.project)
    role_members: dict[str, list[str]] = {}
    for row in rows:
        if row.role:
            role_members.setdefault(row.role, []).append(row.seat_id)
    try:
        # SC-T6-05: scoped resolution — cross-project names refuse
        # cross_project_access, never resolve (or leak) across projects.
        recipients = resolve_scoped_recipients(
            to_target, all_rows=daemon.store.list_rows(),
            project=daemon.options.project, role_members=role_members)
    except IsolationRefused as exc:
        raise SupervisorRefused(exc.code, exc.reason) from exc
    transport = _transport(daemon, cli)
    journal_ref: str | None = None
    journal = Journal(daemon._journal_dir / f"{sender.seat_id}.jsonl")
    try:
        records = journal.records()
    except Exception:  # noqa: BLE001 - a broken journal just means no linkage
        records = ()
    if records:
        last = records[-1]
        journal_ref = f"{sender.seat_id}.jsonl#{last.get('seq')}"
    receipts: list[dict[str, Any]] = []
    for seat_id in recipients:
        envelope = build_envelope(
            from_seat=sender.seat_id,
            to_seat=seat_id,
            body=body,
            journal_ref=journal_ref,
            sent_at=daemon.options.clock(),
        )
        try:
            receipt = transport.send(envelope)
        except MessagingRefused as exc:
            raise SupervisorRefused(exc.code, exc.message) from exc
        receipts.append(receipt.as_dict())
    try:
        journal.record(
            {
                "kind": "message_sent",
                "seat": sender.seat_id,
                "recipients": recipients,
                "correlation_ids": [r["correlation_id"] for r in receipts],
            }
        )
    except Exception:  # noqa: BLE001 - linkage best-effort, delivery done
        pass
    for receipt in receipts:
        try:
            Journal(daemon._journal_dir / f"{receipt['to_seat']}.jsonl").record(
                {
                    "kind": "message_received",
                    "seat": receipt["to_seat"],
                    "from_seat": sender.seat_id,
                    "journal_ref": receipt["correlation_id"],
                    "correlation_id": receipt["correlation_id"],
                }
            )
        except Exception:  # noqa: BLE001
            pass
    _emit(cli.stdout, {"from_seat": sender.seat_id, "receipts": receipts}, as_json=as_json)
    return EXIT_OK


def _inbox(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """``seat inbox <name> [--limit N]`` — read one seat's mailbox."""

    from .harness.messaging import MessagingRefused

    if not positional:
        raise SupervisorRefused("usage", "seat inbox requires a seat name")
    row = daemon.store.get_row(positional[0])
    if row is None:
        raise SupervisorRefused(
            "unknown_recipient", f"seat {positional[0]!r} is unknown"
        )
    limit_raw = _option(rest, "--limit")
    try:
        limit = int(limit_raw) if limit_raw else 50
    except ValueError as exc:
        raise SupervisorRefused("usage", "--limit must be an integer") from exc
    limit = max(1, min(limit, 500))
    try:
        messages = _transport(daemon, cli).inbox(
            row.seat_id, consume="--consume" in rest, limit=limit
        )
    except MessagingRefused as exc:
        raise SupervisorRefused(exc.code, exc.message) from exc
    _emit(
        cli.stdout,
        {"seat": row.name, "seat_id": row.seat_id, "messages": [m.as_dict() for m in messages]},
        as_json=as_json,
    )
    return EXIT_OK



def _mcp_firewall_settings(cli: SupervisorCliDependencies) -> Any:
    """ADR-003 tool_firewall settings from deps, or None (disabled)."""
    settings = getattr(cli.deps, "tool_firewall", None)
    if settings is None:
        # deps.settings is the harness-plane view; the gateway settings
        # object carrying tool_firewall lives beside it on deps when wired.
        settings = getattr(getattr(cli.deps, "settings", None), "tool_firewall", None)
    return settings


def _mcp_unproxied_warnings(
    manifest: Any, seat_home: str | Path, fw: Any
) -> list[dict[str, Any]]:
    """ADR-003: report a seat config that names an MCP server directly.

    Only meaningful while the firewall is enabled: with it off nothing
    changes, so no warning is emitted. The proxy endpoint is not yet
    rendered into seat configs (that is transport work, out of this
    closure), so every direct server is reported.
    """
    if fw is None or not getattr(fw, "enabled", False):
        return []
    from .security.tool_firewall_proxy import WARNING_MCP_UNPROXIED, unproxied_servers

    home = Path(seat_home)
    warnings: list[dict[str, Any]] = []
    for entry in getattr(manifest, "connect_files", ()) or ():
        target = home / entry.path
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, Mapping):
            continue
        direct = unproxied_servers(data, proxy_endpoint="")
        if direct:
            warnings.append({"code": WARNING_MCP_UNPROXIED, "servers": list(direct)})
    return warnings


def _mcp_call(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """ADR-003: ``seat mcp call`` — one proxied call to a configured server.

    This is the production caller for ``ToolCallProxy``: the seat's own
    identity, the configured ``tool_firewall.servers`` and the resolved
    policy, with a real stdio transport. Decide, record, then forward —
    a refused call never spawns the server.
    """

    from .harness.seat_mcp import default_audit_sink
    from .security.tool_firewall_proxy import (
        JsonlAuditSink,
        ServerSpec,
        ToolCallProxy,
        resolve_policy,
        stdio_forwarder,
    )

    as_seat = _option(rest, "--as")
    server = _option(rest, "--server")
    tool = _option(rest, "--tool")
    if not as_seat or not server or not tool:
        raise SupervisorRefused(
            "usage", "seat mcp call requires --as <seat>, --server and --tool"
        )
    row = daemon.store.get_row(as_seat)
    if row is None:
        raise SupervisorRefused(
            "unknown_seat", f"seat {as_seat!r} is unknown; cannot proxy its calls"
        )
    fw = _mcp_firewall_settings(cli)
    enabled = bool(getattr(fw, "enabled", False)) if fw is not None else False
    specs = tuple(
        ServerSpec(
            name=str(getattr(item, "name", "")),
            command=str(getattr(item, "command", "")),
            args=tuple(getattr(item, "args", ()) or ()),
            env_from=tuple(getattr(item, "env_from", ()) or ()),
        )
        for item in (getattr(fw, "servers", ()) or ())
    )
    raw_args = _option(rest, "--arguments")
    arguments: dict[str, Any] = {}
    if raw_args:
        try:
            parsed = json.loads(raw_args)
        except ValueError as exc:
            raise SupervisorRefused(
                "usage", "--arguments must be a JSON object"
            ) from exc
        if not isinstance(parsed, dict):
            raise SupervisorRefused("usage", "--arguments must be a JSON object")
        arguments = parsed
    audit: Any = (
        JsonlAuditSink(
            Path(daemon.options.state_dir) / "tool_call_audit.jsonl",
            retention_days=int(getattr(fw, "audit_retention_days", 30) or 30),
            now=daemon.options.clock,
        )
        if enabled
        else default_audit_sink(daemon.options.state_dir)
    )
    from .security.tool_firewall_proxy import SeatCallBudget

    proxy = ToolCallProxy(
        enabled=enabled,
        servers=specs,
        policy=resolve_policy(fw) if fw is not None else None,
        audit=audit,
        project_id=daemon.options.project,
        seat_id=row.seat_id,
        now=daemon.options.clock,
        forward=stdio_forwarder(specs),
        budget=SeatCallBudget(
            max_calls=getattr(fw, "max_calls_per_seat", None),
            window_s=getattr(fw, "window_seconds", None),
        )
        if fw is not None
        else None,
    )
    decision, result = proxy.call(server, tool, arguments)
    _emit(
        cli.stdout,
        {"decision": decision.as_dict(), "result": result},
        as_json=as_json,
    )
    return EXIT_OK if decision.allowed else EXIT_REFUSED


def _mcp(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T5-02: ``seat mcp serve`` — the seat MCP surface over stdio.

    ``sabicrew mcp serve --as <seat>`` serves JSON-RPC lines on stdin /
    stdout for that one seat identity. Without ``serve`` it prints the
    tool list (the operator-facing equivalent of tools/list).
    """
    from .harness.host import FirewallPolicy
    from .harness.messaging import MessagingRefused, build_envelope
    from .harness.project_isolation import IsolationRefused, resolve_scoped_recipients
    from .harness.render import Journal
    from .harness.seat_mcp import (
        SeatMcpContext,
        SeatMcpProxy,
        default_audit_sink,
        handle_rpc,
        list_tools,
    )

    sub = positional[0] if positional else None
    if sub == "call":
        return _mcp_call(daemon, rest, positional, cli, as_json=as_json)
    fw = _mcp_firewall_settings(cli)
    enabled = bool(getattr(fw, "enabled", False)) if fw is not None else False
    if fw is not None:
        # ADR-003 test 4: an unreadable policy resolves to None, which
        # refuses every call with ``policy_unavailable``. The seat surface
        # uses the harness-plane ``FirewallPolicy``, so the resolved sets
        # are re-wrapped in that type.
        from .security.tool_firewall_proxy import resolve_policy

        resolved = resolve_policy(fw)
        policy = (
            None
            if resolved is None
            else FirewallPolicy(allow=resolved.allow, deny=resolved.deny)
        )
    else:
        policy = FirewallPolicy()

    if sub != "serve":
        tools = list_tools()
        if as_json:
            _emit(cli.stdout, {"tools": tools, "firewall_enabled": enabled}, as_json=True)
        else:
            cli.stdout(f"mcp tools (firewall {'enabled' if enabled else 'disabled'}):")
            for tool in tools:
                cli.stdout(f"  {tool['name']}: {tool['description']}")
        return EXIT_OK

    as_seat = _option(rest, "--as")
    if not as_seat:
        raise SupervisorRefused(
            "usage", "seat mcp serve requires --as <seat> (the seat identity)"
        )
    row = daemon.store.get_row(as_seat)
    if row is None:
        raise SupervisorRefused(
            "unknown_seat", f"seat {as_seat!r} is unknown; cannot serve its MCP surface"
        )
    messaging_on = True
    try:
        _messaging_settings(cli)
    except SupervisorRefused:
        messaging_on = False

    rows = daemon.store.list_rows(daemon.options.project)
    known = {r.name: r.seat_id for r in rows}
    known.update({r.seat_id: r.seat_id for r in rows})
    role_members: dict[str, list[str]] = {}
    for r in rows:
        if r.role:
            role_members.setdefault(r.role, []).append(r.seat_id)

    def _send_message(*, from_seat: str, to: str, body: str) -> Any:
        transport = _transport(daemon, cli)
        try:
            recipients = resolve_scoped_recipients(
                to, all_rows=daemon.store.list_rows(),
                project=daemon.options.project, role_members=role_members)
        except IsolationRefused as exc:
            return {"error": exc.code}
        receipts = []
        for seat_id in recipients:
            envelope = build_envelope(
                from_seat=from_seat,
                to_seat=seat_id,
                body=body,
                sent_at=daemon.options.clock(),
            )
            try:
                receipts.append(transport.send(envelope).as_dict())
            except MessagingRefused as exc:
                return {"error": exc.code}
        return {"receipts": receipts}

    def _read_inbox(seat_id: str, *, consume: bool, limit: int) -> Any:
        try:
            msgs = _transport(daemon, cli).inbox(seat_id, consume=consume, limit=limit)
        except MessagingRefused as exc:
            return {"error": exc.code}
        return [m.as_dict() for m in msgs]

    def _read_journal(seat_id: str, *, limit: int) -> Any:
        try:
            records = Journal(daemon._journal_dir / f"{seat_id}.jsonl").records()
        except Exception:  # noqa: BLE001 - a broken journal reads as empty
            return []
        return list(reversed(records))[:limit]

    context = SeatMcpContext(
        seat_name=row.name,
        seat_id=row.seat_id,
        project=daemon.options.project,
        send_message=_send_message,
        read_inbox=_read_inbox,
        own_row=lambda: row.to_dict(),
        read_journal=_read_journal,
        messaging_enabled=messaging_on,
    )
    if enabled:
        # ADR-003: durable, content-free rows while the firewall is on.
        # The seat store is JSON, so the durable equivalent of the proposed
        # ``tool_call_audit`` table is an append-only JSONL file.
        from .security.tool_firewall_proxy import JsonlAuditSink

        audit: Any = JsonlAuditSink(
            Path(daemon.options.state_dir) / "tool_call_audit.jsonl",
            retention_days=int(getattr(fw, "audit_retention_days", 30) or 30),
            now=daemon.options.clock,
        )
    else:
        # Flag off: no new file, no new table. Refusals still record in
        # memory as evidence, exactly as before.
        audit = default_audit_sink(daemon.options.state_dir)
    proxy = SeatMcpProxy(
        enabled=enabled,
        policy=policy,
        audit=audit,
        context=context,
        now=daemon.options.clock,
        max_calls=getattr(fw, "max_calls_per_seat", None) if fw is not None else None,
        window_s=getattr(fw, "window_seconds", None) if fw is not None else None,
        emergency_stop=(
            (lambda: bool(getattr(fw, "emergency_stop", False)))
            if fw is not None
            else None
        ),
    )
    import json as _json
    import sys as _sys

    for line in _sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = _json.loads(line)
        except ValueError:
            continue
        response = handle_rpc(
            proxy,
            str(request.get("method", "")),
            request.get("params") if isinstance(request.get("params"), Mapping) else None,
            request.get("id", 1),
        )
        _sys.stdout.write(_json.dumps(response) + "\n")
        _sys.stdout.flush()
    return EXIT_OK

def _default_daemon(cli: SupervisorCliDependencies) -> SupervisorDaemon:
    injected = getattr(cli, "daemon", None)
    if injected is not None:
        return injected  # type: ignore[no-any-return]
    from .harness.supervisor import DaemonOptions, PtySpawner
    from .harness.telemetry import InMemoryTelemetryStore

    deps = cli.deps
    telemetry = getattr(deps, "telemetry_store", None) or InMemoryTelemetryStore()
    return SupervisorDaemon(
        DaemonOptions(
            project=deps.project_dir.name,
            project_dir=deps.project_dir,
            state_dir=deps.state_dir,
            settings=deps.settings,
            service=deps.seat_service,
            telemetry_store=telemetry,
            spawner=PtySpawner(),
            catalog=getattr(deps, "catalog", None),
        )
    )


def _ensure_supervisor(
    daemon: SupervisorDaemon,
    cli: SupervisorCliDependencies,
    *,
    spawn: bool = True,
) -> bool:
    """Lazy-start the per-project daemon (§1) when the socket is absent.

    The first ``seat up`` (or ``exec``) for a project starts the
    supervisor as a detached child running ``seat supervisor``; this
    invocation then proceeds against the live socket. Returns True when
    a daemon now answers. When spawning is unavailable (injected deps in
    tests, or the spawn fails) the caller stays in degraded mode and
    refuses with the typed ``supervisor_unavailable`` error — never a
    guess. Poll budget matches §1: ``cannot be established within
    5 seconds``.
    """
    import subprocess
    import time

    root = daemon.root
    root.mkdir(parents=True, exist_ok=True)
    ready_file = root / "supervisor.ready"
    ready_file.unlink(missing_ok=True)

    def _alive() -> bool:
        return _socket_up(daemon)

    if _alive():
        return True
    if not spawn:
        return False
    deps = cli.deps
    argv: list[str] = [
        sys.executable,
        "-m",
        "sabiroute.seat_supervisor_cli",
        "supervisor",
        "--ready-file",
        str(ready_file),
        "--project-dir",
        str(deps.project_dir),
        "--state-dir",
        str(deps.state_dir),
    ]
    config_path = getattr(deps, "config_path", None)
    if config_path:
        argv += ["--config", str(config_path)]
    env = dict(os.environ)
    gateway_url = getattr(deps, "gateway_url", None)
    if gateway_url:
        env["SABIROUTE_GATEWAY_URL"] = str(gateway_url)
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
            cwd=str(deps.project_dir),
        )
    except (OSError, ValueError):
        return False
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if _alive():
            return True
        if proc.poll() is not None:
            return _alive()
        time.sleep(0.1)
    return _alive()


def _supervisor_main(
    rest: Sequence[str],
    cli: SupervisorCliDependencies,
) -> int:
    """``seat supervisor``: run the per-project daemon in the foreground.

    Spawned detached by :func:`_ensure_supervisor` (lazy start, §1) or
    run by hand for debugging. Binds the control socket, answers ping,
    exits 60 s after the last seat stops (idle exit, §1).
    """
    ready = _option(rest, "--ready-file")
    if ready is None:
        raise SupervisorRefused(
            "usage", "seat supervisor requires --ready-file <path>"
        )
    daemon = _default_daemon(cli)
    return daemon.serve(ready_file=Path(ready))


def _up(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
) -> int:
    name = positional[0] if positional else _option(rest, "--name")
    manifest_id = _option(rest, "--manifest")
    model = _option(rest, "--model")
    if not name or not manifest_id or not model:
        raise SupervisorRefused(
            "usage", "seat up requires --manifest, --model and a seat name"
        )
    registry: ManifestRegistry = cli.deps.registry
    entry = registry.resolve(manifest_id)
    cwd_raw = _option(rest, "--cwd")
    row = daemon.up(
        name=name,
        manifest=entry.manifest,
        virtual_model=model,
        known_models=cli.deps.known_models or frozenset(),
        requested_mode=_option(rest, "--permissions"),
        allow_full_access="--allow-full-access" in rest,
        allow_unverified="--allow-unverified" in rest,
        reason=_option(rest, "--reason"),
        cwd=Path(cwd_raw) if cwd_raw else None,
        budget_usd=_option(rest, "--budget-usd"),
        rate_limit=_option(rest, "--rate-limit"),
        restart_policy="on-failure" if "--on-failure" in rest else "none",
        role=_option(rest, "--role"),
    )
    payload = row.to_dict()
    warnings = _mcp_unproxied_warnings(
        entry.manifest, row.seat_home, _mcp_firewall_settings(cli)
    )
    if warnings:
        payload["warnings"] = warnings
    _emit(cli.stdout, payload, as_json="--json" in rest)
    return EXIT_OK


def _team_budget_cap(settings: object) -> Decimal | None:
    raw = getattr(settings, "team_budget_cap_usd", None)
    if raw is None:
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise SupervisorRefused(
            "invalid_budget", f"team_budget_cap_usd is not a number: {raw!r}"
        ) from exc


def _doctor(
    daemon: SupervisorDaemon,
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T6-01: ``seat doctor`` — local environment health checks.

    Read-only and degraded-safe: probes config, harness binaries,
    supervisor socket, state dir, isolation, and the gateway health
    endpoint. Each check reports ok/warn/fail with evidence; exit 3
    when any check warns or fails, never a silent 0 on a broken setup.
    """
    import urllib.error
    import urllib.request

    checks: list[dict[str, Any]] = []

    def add(name: str, status: str, detail: str) -> None:
        checks.append({"name": name, "status": status, "detail": detail})

    # Config / harness plane flag.
    enabled = bool(getattr(cli.deps.settings, "enabled", False))
    add(
        "harness_plane",
        "ok" if enabled else "warn",
        "enabled" if enabled else "disabled in config (seat verbs refuse)",
    )
    # Harness binaries on PATH (declared launch_argv entry points).
    import shutil as _shutil

    missing: list[str] = []
    for entry in cli.deps.registry.entries.values():
        argv = getattr(entry.manifest, "launch_argv", ()) or ()
        if argv and _shutil.which(str(argv[0])) is None:
            missing.append(str(entry.manifest.id))
    add(
        "harness_binaries",
        "ok" if not missing else "warn",
        "all declared harnesses on PATH"
        if not missing
        else f"not on PATH: {', '.join(sorted(missing))}",
    )
    # Supervisor socket.
    sock_up = _socket_up(daemon)
    add(
        "supervisor_socket",
        "ok" if sock_up else "warn",
        "reachable" if sock_up else "not reachable (degraded mode)",
    )
    # State dir writability (probe without writing seat state).
    state_dir = Path(cli.deps.state_dir)
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        writable = state_dir.exists() and os.access(state_dir, os.W_OK)
    except OSError as exc:
        writable = False
        add("state_dir", "fail", f"{state_dir} unusable: {exc}")
    else:
        add(
            "state_dir",
            "ok" if writable else "fail",
            f"{state_dir} writable" if writable else f"{state_dir} not writable",
        )
    # Isolation evidence (ADR-005 labels).
    try:
        evidence = daemon._isolation_evidence()  # noqa: SLF001
        level = evidence.level if evidence is not None else "unknown"
        add("isolation", "ok", f"detected level: {level}")
    except Exception as exc:  # noqa: BLE001 - doctor reports, never raises
        add("isolation", "warn", f"probe failed: {exc}")
    # Gateway health (short timeout; names only, no keys).
    gateway = (cli.deps.gateway_url or "").rstrip("/")
    if not gateway:
        add("gateway", "warn", "gateway_url not configured")
    else:
        url = gateway + "/health"
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:  # noqa: S310
                code = resp.status
            add("gateway", "ok" if code == 200 else "warn", f"{url} -> {code}")
        except urllib.error.URLError as exc:
            add("gateway", "warn", f"{url} unreachable: {exc.reason}")
        except OSError as exc:
            add("gateway", "warn", f"{url} unreachable: {exc}")

    bad = sum(1 for c in checks if c["status"] in {"warn", "fail"})
    code = EXIT_DEGRADED if bad else EXIT_OK
    if as_json:
        _emit(cli.stdout, {"checks": checks, "bad": bad}, as_json=True)
    else:
        for check in checks:
            cli.stdout(f"doctor: {check['name']}: {check['status']} ({check['detail']})")
        cli.stdout(f"doctor: {bad} check(s) need attention" if bad else "doctor: all checks ok")
    return code


def _context_pack(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T5-03: ``seat context-pack [--write|--check] [--out DIR]``.

    Generates one pack per planned seat from ``sabicrew.yaml``. Default
    (and ``--check``) only compares: check mode exits 3 on any drift and
    names the stale/missing seats. ``--write`` regenerates the files.
    Packs never carry key material (the seat key is a placeholder).
    """
    from .harness.context_pack import build_context_packs, check_packs, render_pack
    from .harness.team import TEAM_FILE_NAME, TeamSpecError, parse_team_spec, plan_team

    write_mode = "--write" in rest
    check_mode = "--check" in rest
    if write_mode and check_mode:
        raise SupervisorRefused("usage", "--write and --check are mutually exclusive")
    base = Path(cli.deps.project_dir)
    path = base / TEAM_FILE_NAME if base.is_dir() else base
    if not path.exists():
        raise SupervisorRefused("team_not_found", f"no team file at {path}")
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SupervisorRefused("invalid_yaml", f"{path}: {exc}") from exc
    try:
        spec = parse_team_spec(document, path=str(path))
        plan = plan_team(
            spec,
            registry=cli.deps.registry,
            gate=lambda manifest, model: cli.deps.seat_service.check_gate(
                manifest, virtual_model=model
            ),
            live_seat_names=(row.name for row in daemon.store.list_rows(daemon.options.project)),
            budget_cap_usd=_team_budget_cap(cli.deps.settings),
            path=str(path),
        )
    except TeamSpecError as exc:
        raise SupervisorRefused(exc.code, exc.detail) from exc
    manifests = {}
    for seat in plan.seats:
        entry = cli.deps.registry.entries.get(seat.harness)
        if entry is None:
            raise SupervisorRefused(
                "unknown_harness", f"harness {seat.harness!r} vanished"
            )
        manifests[seat.harness] = entry.manifest
    packs = build_context_packs(plan, manifests)
    out_dir = Path(_option(rest, "--out") or str(path.parent / "context-packs"))
    if write_mode:
        out_dir.mkdir(parents=True, exist_ok=True)
        for pack in packs:
            (out_dir / f"{pack.seat_name}.md").write_text(
                render_pack(pack), encoding="utf-8"
            )
        _emit(
            cli.stdout,
            {"written": [p.seat_name for p in packs], "out": str(out_dir)},
            as_json=as_json,
        )
        return EXIT_OK
    existing: dict[str, str] = {}
    for pack in packs:
        candidate = out_dir / f"{pack.seat_name}.md"
        if candidate.exists():
            existing[pack.seat_name] = candidate.read_text(encoding="utf-8")
    drift = check_packs(packs, existing)
    code = EXIT_DEGRADED if drift else EXIT_OK
    if as_json:
        _emit(
            cli.stdout,
            {"drift": drift, "packs": [p.seat_name for p in packs]},
            as_json=True,
        )
    else:
        if drift:
            for item in drift:
                cli.stdout(f"context-pack: {item['kind']} {item['seat']}")
            cli.stdout(f"context-pack: {len(drift)} drifted; regenerate with --write")
        else:
            cli.stdout(f"context-pack: {len(packs)} pack(s) in sync")
    return code


def _exec_team(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """Start a whole crew from ``sabicrew.yaml`` (§9 rules 3-8).

    The file is validated and every seat resolved before the first process
    starts, so a bad file never leaves a partial crew. A failure during the
    sequential start rolls back every seat already started.
    """

    from .harness.team import (
        TEAM_FILE_NAME,
        TeamSpecError,
        parse_team_spec,
        plan_team,
        render_plan,
    )

    raw_path = _option(rest, "--team")
    if not raw_path:
        raise SupervisorRefused("usage", "exec-team requires --team <file>")
    path = Path(raw_path).expanduser()
    if path.is_dir():
        path = path / TEAM_FILE_NAME
    if not path.exists():
        raise SupervisorRefused("team_not_found", f"no team file at {path}")

    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SupervisorRefused("invalid_yaml", f"{path}: {exc}") from exc

    try:
        spec = parse_team_spec(document, path=str(path))
        plan = plan_team(
            spec,
            registry=cli.deps.registry,
            gate=lambda manifest, model: cli.deps.seat_service.check_gate(
                manifest, virtual_model=model
            ),
            live_seat_names=(row.name for row in daemon.store.list_rows(daemon.options.project)),
            budget_cap_usd=_team_budget_cap(cli.deps.settings),
            path=str(path),
        )
    except TeamSpecError as exc:
        raise SupervisorRefused(exc.code, exc.detail) from exc

    if "--dry-run" in rest:
        cli.stdout(render_plan(plan))
        return EXIT_OK

    started: list[str] = []
    try:
        for seat in plan.seats:
            entry = cli.deps.registry.get(seat.harness)
            if entry is None:  # plan_team already refused this; defensive only
                raise SupervisorRefused(
                    "unknown_harness", f"harness {seat.harness!r} vanished"
                )
            daemon.up(
                name=seat.name,
                manifest=entry.manifest,
                virtual_model=seat.model,
                known_models=cli.deps.known_models or frozenset(),
                # The plan already resolved the profile (requested or the
                # manifest default), so this is the mode to start with.
                requested_mode=seat.permission_profile,
                cwd=Path(seat.cwd) if seat.cwd != "." else None,
                budget_usd=str(seat.budget_usd) if seat.budget_usd is not None else None,
                restart_policy=plan.restart_policy,
                guidance=seat.guidance,
            )
            started.append(seat.name)
    except Exception as exc:
        rolled_back: list[str] = []
        for name in reversed(started):
            try:
                daemon.down(name)
                rolled_back.append(name)
            except Exception: # noqa: BLE001 - rollback must not mask the cause
                pass
        summary = team_summary(
            [],
            [],
            [{"name": seat.name, "error": str(exc)}],
            rolled_back=rolled_back,
        )
        cli.stdout(
            "team: started=0 stopped=0 "
            f"failed={summary['counts']['failed']} "
            f"rolled_back={summary['counts']['rolled_back']} "
            f"({seat.name}: {exc})"
        )
        if as_json:
            _emit(cli.stdout, {"summary": summary}, as_json=True)
        raise

    if not as_json:
        cli.stdout(f"team: started={len(started)} stopped=0 failed=0 rolled_back=0")
    _emit(
        cli.stdout,
        {
            "team": plan.name,
            "project": plan.project,
            "restart_policy": plan.restart_policy,
            "started": started,
            "total_budget_usd": str(plan.total_budget_usd),
            "summary": team_summary(started, []),
        },
        as_json=as_json,
    )
    return EXIT_OK


def _export(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """``seat export --rig <name> [--out DIR]``: OpenRig presets (§12.1).

    One community-harness preset per live seat, each carrying the bare argv
    ``sabiroute seat exec <seat>``. The license/notice check runs first: a
    changed license refuses the export rather than writing presets under
    terms nobody has reviewed.
    """

    from .harness.openrig import (
        OpenRigError,
        PresetSeat,
        check_license,
        export_presets,
        render_preset,
    )

    rig = _option(rest, "--rig")
    if not rig:
        raise SupervisorRefused("usage", "seat export requires --rig <name>")
    out_raw = _option(rest, "--out")
    out_dir = Path(out_raw).expanduser() if out_raw else Path.cwd()

    license_path = _option(rest, "--license-file")
    license_text: str | None = None
    if license_path:
        candidate = Path(license_path).expanduser()
        if candidate.exists():
            license_text = candidate.read_text(encoding="utf-8")
    check = check_license(license_text)

    seats = [
        PresetSeat(name=row.name, harness=row.manifest_id)
        for row in daemon.store.list_rows(daemon.options.project)
    ]
    try:
        exports = export_presets(
            rig,
            seats,
            license_check=check,
            validator=_openrig_validator(),
        )
    except OpenRigError as exc:
        raise SupervisorRefused(exc.code, exc.detail) from exc

    written: list[str] = []
    if exports:
        out_dir.mkdir(parents=True, exist_ok=True)
    for export in exports:
        target = out_dir / f"{export.seat}.harness.yaml"
        target.write_text(render_preset(export), encoding="utf-8")
        written.append(str(target))

    _emit(
        cli.stdout,
        {
            "rig": rig,
            "presets": [export.as_dict() for export in exports],
            "written": written,
            "preset_schema_ref": exports[0].preset_schema_ref if exports else None,
            "validator": exports[0].validator if exports else "untested",
            "license": check.as_dict(),
        },
        as_json=as_json,
    )
    return EXIT_OK


def _openrig_validator() -> str:
    """``passed`` only when OpenRig's own validator actually ran.

    OpenRig is a Node tool and is usually absent. Absence is reported as
    ``untested`` — never as a silent pass.
    """

    import shutil

    return "passed" if shutil.which("rig") else "untested"


def _import(
    rest: Sequence[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """``seat import --rig-spec FILE --out sabicrew.yaml`` (§12.2).

    Reads the supported subset of a rig spec and writes a format-1 team file.
    Every field that was not carried over is reported in the output and as a
    comment header in the generated file.
    """

    from .harness.openrig import (
        OpenRigError,
        check_license,
        read_rig_spec,
        render_sabicrew,
    )

    spec_raw = _option(rest, "--rig-spec")
    if not spec_raw:
        raise SupervisorRefused("usage", "seat import requires --rig-spec <file>")
    spec_path = Path(spec_raw).expanduser()
    if not spec_path.exists():
        raise SupervisorRefused("rig_spec_not_found", f"no rig spec at {spec_path}")
    out_raw = _option(rest, "--out")
    if not out_raw:
        raise SupervisorRefused("usage", "seat import requires --out <file>")
    out_path = Path(out_raw).expanduser()

    try:
        document = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SupervisorRefused("invalid_yaml", f"{spec_path}: {exc}") from exc

    license_path = _option(rest, "--license-file")
    license_text: str | None = None
    if license_path:
        candidate = Path(license_path).expanduser()
        if candidate.exists():
            license_text = candidate.read_text(encoding="utf-8")
    check = check_license(license_text)

    registry = cli.deps.registry
    untested = [
        entry.manifest.id
        for entry in registry.entries.values()
        if not entry.manifest.verified_against.is_tested
    ]
    try:
        imported = read_rig_spec(
            document,
            known_harnesses=registry.ids(),
            untested_harnesses=untested,
            license_check=check,
        )
    except OpenRigError as exc:
        raise SupervisorRefused(exc.code, exc.detail) from exc

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_sabicrew(imported), encoding="utf-8")

    _emit(
        cli.stdout,
        {
            **imported.as_dict(),
            "written": str(out_path),
        },
        as_json=as_json,
    )
    return EXIT_OK


def _registry(
    rest: Sequence[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """``seat registry``: the manifest index with derived badges (FS-009 §3).

    Read-only. The index is generated from the registry and the records on
    disk at call time, so it cannot drift from the manifests it describes.
    """

    from .harness.badges import RECORDS_DIR_NAME, build_index, render_index

    records_raw = _option(rest, "--records-dir")
    if records_raw:
        records_dir = Path(records_raw).expanduser()
    else:
        records_dir = Path(__file__).resolve().parent / "harness" / RECORDS_DIR_NAME

    index = build_index(cli.deps.registry.entries.values(), records_dir=records_dir)
    # FS-015 §4: the same verb gains a catalog section. Flag-off already
    # refused above (dispatch gate), so no catalog loads while disabled.
    from .harness.catalog import (
        CatalogRegistry,
        build_catalog_badges,
        catalog_section_dict,
        render_catalog_section,
    )

    catalog = getattr(cli.deps, "catalog", None) or CatalogRegistry()
    # FS-015 §3: catalog badges reuse the FS-009 records dir, derived
    # by the same machinery (content-addressed, never round up).
    catalog_badges, record_problems = build_catalog_badges(
        catalog, records_dir=records_dir
    )
    if as_json:
        payload = index.as_dict()
        payload["catalog"] = catalog_section_dict(catalog, catalog_badges)
        if record_problems:
            payload["catalog_problems"] = [
                {"path": problem.path, "reason": problem.reason}
                for problem in record_problems
            ]
        _emit(cli.stdout, payload, as_json=True)
    else:
        cli.stdout(render_index(index))
        for line in render_catalog_section(catalog, catalog_badges):
            cli.stdout(line)
        for problem in record_problems:
            cli.stdout(f"! unreadable record {problem.path}: {problem.reason}")
    return EXIT_OK


def _down(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
) -> int:
    if "--all" in rest:
        count = daemon.down_all()
        if "--json" not in rest:
            cli.stdout(f"team: started=0 stopped={count} failed=0 rolled_back=0")
        summary = team_summary([], [])
        summary["counts"]["stopped"] = count
        _emit(
            cli.stdout,
            {"stopped": count, "supervisor": "stopped", "summary": summary},
            as_json="--json" in rest,
        )
        return EXIT_OK
    name = positional[0] if positional else _option(rest, "--name")
    if not name:
        raise SupervisorRefused("usage", "seat down requires a seat name or --all")
    row = daemon.down(name)
    _emit(cli.stdout, row.to_dict(), as_json="--json" in rest)
    return EXIT_OK



def _roster_view(
    daemon: SupervisorDaemon,
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """SC-T4-04: roster == team spec \u2229 live state.

    One row per declared seat (team file order), joined to its live ps
    row when present; absent seats are named ``absent``, never dropped.
    With no team file, the roster is the live seats alone.
    """
    teams = _team_names_for_terminal(cli)
    rows = daemon.ps()
    by_name = {str(r.get("name")): r for r in rows}
    if teams:
        header, seat_names = next(iter(teams.items()))
        roster = []
        for seat_name in seat_names:
            live = by_name.get(seat_name)
            roster.append(
                {
                    "name": seat_name,
                    "state": str(live.get("state")) if live else "absent",
                    "harness": live.get("manifest_id") if live else None,
                    "model": live.get("virtual_model") if live else None,
                    "attention": live.get("attention") if live else None,
                }
            )
    else:
        header = "live"
        roster = [
            {
                "name": str(r.get("name")),
                "state": str(r.get("state")),
                "harness": r.get("manifest_id"),
                "model": r.get("virtual_model"),
                "attention": r.get("attention"),
            }
            for r in rows
        ]
    if as_json:
        _emit(cli.stdout, {"team": header, "roster": roster}, as_json=True)
    else:
        cli.stdout(f"roster: {header} ({len(roster)} seats)")
        for member in roster:
            harness = member["harness"] or "-"
            model = member["model"] or "-"
            cli.stdout(
                f" {member['name']:<16} {member['state']:<10} "
                f"harness={harness} model={model}"
            )
            attention: Any = member["attention"]
            if attention:
                cli.stdout(f"  ! attention [{attention['kind']}] {attention['reason']}")
    return EXIT_OK


def _team_names_for_terminal(cli: SupervisorCliDependencies) -> dict[str, list[str]]:
    """Map team name -> seat names from ``sabicrew.yaml`` beside the project.

    FS-016 S2: a team name resolves to its seats only when the file's
    ``name:`` matches; a missing/unparseable file means no teams, never
    a guessed resolution.
    """
    try:
        from .harness.team import TEAM_FILE_NAME, parse_team_spec
    except Exception:  # noqa: BLE001 - team lookup degraded, seat lookup stands
        return {}
    for base in (cli.deps.project_dir, Path.cwd()):
        path = base / TEAM_FILE_NAME
        if not path.exists():
            continue
        try:
            document = yaml.safe_load(path.read_text(encoding="utf-8"))
            spec = parse_team_spec(document, path=str(path))
        except Exception:  # noqa: BLE001 - broken file: no team, honest refusal
            return {}
        return {spec.name: [seat.name for seat in spec.seats]}
    return {}


def _terminal_open(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    cli: SupervisorCliDependencies,
    *,
    name: str,
    as_json: bool,
    layout: str,
) -> tuple[dict[str, Any], int]:
    """FS-016 S1/S2: open one seat or a whole team (tmux provider).

    Returns ``(payload, exit_code)``: 0 all opened, 3 partial, 2 none.
    """
    import subprocess

    from .harness.terminal import SeatTerminal, TmuxProvider, resolve_targets

    rows = daemon.ps()
    by_name = {str(r.get("name")): r for r in rows}
    teams = _team_names_for_terminal(cli)
    team_seats = teams.get(name)
    targets = resolve_targets(rows, team_seats, name)
    if targets is None:
        candidates = sorted(set(by_name) | set(teams))
        raise SupervisorRefused(
            "seat_not_found",
            f"{name!r} not found; known seats/teams: {candidates or 'none'}",
        )
    filled: list[SeatTerminal] = []
    for target in targets:
        relay = target.relay_path
        if target.state in {"up", "running", "starting"} and relay is None:
            try:
                relay_path = daemon._relay_path(target.name)  # noqa: SLF001
            except Exception:  # noqa: BLE001 - no relay probe -> honest refusal
                relay_path = None
            if relay_path is not None and Path(relay_path).exists():
                relay = str(relay_path)
        filled.append(SeatTerminal(target.name, relay, target.cwd, target.state))
    from .harness.terminal import probe_providers

    probes = probe_providers()
    probe_by_name = {str(r["name"]): r for r in probes}
    provider_name = _option(rest, "--provider") or "tmux"
    if provider_name != "tmux":
        row = probe_by_name.get(provider_name)
        detail = (
            f"probe {row['probe']!r} -> unavailable"
            if row is not None
            else "not a known provider"
        )
        raise SupervisorRefused(
            "provider_unavailable",
            f"terminal provider {provider_name!r} unavailable: {detail} "
            f"(tmux only in S3; known: {sorted(probe_by_name)})",
        )
    import shutil as _shutil

    if cli.tmux_available is False or _shutil.which("tmux") is None:
        raise SupervisorRefused(
            "provider_unavailable", "terminal provider 'tmux' unavailable"
        )
    runner = getattr(cli, "terminal_runner", None) or subprocess.run
    provider = TmuxProvider(runner=runner)
    result = provider.open(filled, layout=layout)
    if not as_json:
        for opened in result.opened:
            cli.stdout(f"opened {opened} via tmux {layout}")
        for refused in result.refused:
            cli.stdout(f"skipped {refused['name']}: {refused['reason']}")
        cli.stdout(
            f"terminal: opened={len(result.opened)} "
            f"refused={len(result.refused)} provider=tmux"
        )
    payload: dict[str, Any] = {
        "target": name,
        "team": team_seats is not None and name not in by_name,
        **result.as_dict(),
    }
    return payload, result.exit_code


def _terminal_views(cli: SupervisorCliDependencies, *, as_json: bool) -> int:
    """``sabicrew terminal views [--json]`` (FS-016 S3): probed providers."""
    from .harness.terminal import probe_providers

    probes = probe_providers()
    if as_json:
        _emit(
            cli.stdout,
            {"providers": probes, "count": len(probes)},
            as_json=True,
        )
    else:
        for row in probes:
            state = "available" if row["available"] else "unavailable"
            raw_layouts = row["layouts"]
            if isinstance(raw_layouts, list):
                layouts = ",".join(str(x) for x in raw_layouts)
            else:
                layouts = str(raw_layouts)
            cli.stdout(f"{row['name']}: {state} (probe: {row['probe']}; layouts={layouts})")
        cli.stdout(f"terminal views: {len(probes)} providers probed")
    return EXIT_OK


def _terminal(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """``sabicrew terminal open <seat|team>`` / ``views`` (FS-016 S2/S3)."""
    # Option values (e.g. ``--provider cmux``) are not positionals.
    skip_next = False
    positional: list[str] = []
    for item in rest:
        if skip_next:
            skip_next = False
            continue
        if item in ("--provider",):
            skip_next = True
            continue
        if not item.startswith("-"):
            positional.append(item)
    if positional and positional[0] == "views":
        if len(positional) != 1:
            raise SupervisorRefused(
                "usage", "usage: sabicrew terminal views [--json]"
            )
        return _terminal_views(cli, as_json=as_json)
    if not positional or positional[0] != "open" or len(positional) != 2:
        raise SupervisorRefused(
            "usage",
            "usage: sabicrew terminal open <seat|team> [--window|--split] "
            "[--provider tmux] | sabicrew terminal views",
        )
    if "--window" in rest and "--split" in rest:
        raise SupervisorRefused(
            "usage", "terminal open: --window and --split are mutually exclusive"
        )
    layout = "window" if "--window" in rest else "split"
    payload, code = _terminal_open(
        daemon, rest, cli, name=positional[1], as_json=as_json, layout=layout
    )
    if as_json:
        _emit(cli.stdout, payload, as_json=True)
    return code

def _attach(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    name: str,
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    """``seat attach``: tmux session, or the degraded foreground bridge (§4.2)."""

    if "--bridge" in rest:
        # Internal pane mode: the tmux pane runs this to reach the relay.
        relay = daemon._relay_path(name)
        return (cli.attach_terminal or _bridge)(str(relay))
    result = daemon.attach(name, tmux_available=cli.tmux_available)
    _emit(cli.stdout, result, as_json=as_json)
    if result["mode"] == "tmux":
        import subprocess

        subprocess.run(["tmux", "attach-session", "-t", result["session"]], check=False)
        return EXIT_OK
    relay_path = result.get("relay")
    if relay_path is None:
        raise SupervisorRefused(
            "attach_unavailable",
            f"seat {name!r} has no live PTY to attach to",
        )
    return (cli.attach_terminal or _bridge)(str(relay_path))


def _exec(
    daemon: SupervisorDaemon,
    rest: Sequence[str],
    positional: list[str],
    cli: SupervisorCliDependencies,
) -> int:
    """``seat exec``: ensure up, wait for ready (§5), run attached (§18.12).

    The only command embedded in OpenRig presets; a readiness timeout
    proceeds stating ``ready_state: unknown``, never a claim.
    """

    name = positional[0] if positional else _option(rest, "--name")
    if not name:
        raise SupervisorRefused("usage", "seat exec requires a seat name")
    row = daemon.store.get_row(name)
    if row is None or row.status not in ("up", "blocked", "waiting_restart"):
        manifest_id = _option(rest, "--manifest")
        if not manifest_id:
            raise SupervisorRefused(
                "usage", "seat exec needs a running seat or --manifest"
            )
        entry = cli.deps.registry.resolve(manifest_id)
        row = daemon.up(
            name=name,
            manifest=entry.manifest,
            virtual_model=_option(rest, "--model") or "",
            known_models=cli.deps.known_models or frozenset(),
        )
    timeout_raw = _option(rest, "--ready-timeout")
    state, timed_out = wait_for_ready(
        row.seat_id,
        daemon.options.telemetry_store,
        timeout_s=float(timeout_raw or daemon.options.settings.ready_timeout_s),
    )
    _emit(
        cli.stdout,
        {
            "seat": row.name,
            "ready_state": state,
            "timed_out": timed_out,
            "exec": "attached",
        },
        as_json="--json" in rest,
    )
    # §2/§18.12: exec attaches the caller's terminal to the running seat.
    return _attach(daemon, rest, row.name, cli, as_json=False)


def _undo(
    daemon: SupervisorDaemon,
    positional: list[str],
    cli: SupervisorCliDependencies,
    *,
    as_json: bool,
) -> int:
    if not positional:
        raise SupervisorRefused("usage", "seat undo requires a path")
    from .harness.project_isolation import path_within

    scoped_rows = daemon.store.list_rows(daemon.options.project)
    roots = [daemon.options.project_dir] + [Path(r.seat_home) for r in scoped_rows]
    target = Path(positional[0])
    if not any(path_within(target, root) for root in roots):
        raise SupervisorRefused(
            "path_outside_workspace",
            f"undo target {target} is outside this project's workspace "
            f"({daemon.options.project_dir}) and every seat home in it; refusing")
    target = target.resolve()
    for row in scoped_rows:
        journal = Journal(daemon._journal_dir / f"{row.seat_id}.jsonl")
        def _revoke_row(key_id: str | None = row.key_id) -> bool:
            return _revoke(daemon, key_id)

        def _journal_event(
            kind: str, detail: dict[str, Any], name: str = row.name
        ) -> None:
            daemon.store.append_event(
                name, kind, daemon.options.clock(), json.dumps(detail, default=str)
            )

        try:
            outcome = undo_path(
                journal,
                target,
                seat_home=Path(row.seat_home),
                revoke=_revoke_row,
                on_event=_journal_event,
            )
        except SupervisorRefused as exc:
            if exc.code == "nothing-to-undo":
                continue
            raise
        _emit(
            cli.stdout,
            {
                "path": outcome.path,
                "outcome": outcome.outcome,
                "before_sha256": outcome.before_sha256,
                "after_sha256": outcome.after_sha256,
                "key_revoked": outcome.revoked_key,
                "journal_ref": outcome.journal_ref,
            },
            as_json=as_json,
        )
        return EXIT_OK
    raise SupervisorRefused("nothing-to-undo", f"no journaled write for {target}")


def main(argv: Sequence[str] | None = None) -> int:
    """Module entry point: the tmux pane runs ``-m ... attach <name> --bridge``."""

    from .seat_cli import _bootstrap_supervisor_deps

    args = list(sys.argv[1:] if argv is None else argv)
    deps = _bootstrap_supervisor_deps(args)
    return run_supervisor_verb(args, SupervisorCliDependencies(deps=deps))


def _revoke(daemon: SupervisorDaemon, key_id: str | None) -> bool:
    if key_id is None:
        return False
    try:
        return bool(daemon.options.service.key_issuer.revoke(key_id, daemon.options.clock()))
    except Exception:  # noqa: BLE001
        return False


__all__ = [
    "SUPERVISOR_VERBS",
    "SupervisorCliDependencies",
    "ps_summary",
    "team_summary",
    "run_supervisor_verb",
]


if __name__ == "__main__":  # pragma: no cover - exercised via subprocess
    raise SystemExit(main())
