"""FS-008 S1: the per-project seat supervisor (spec sections 1-8).

A supervisor is one daemon process per project. It owns every seat PTY as a
direct child (``setsid``ed), answers a JSON-lines control protocol on a unix
socket, exits 60 seconds after the last seat stops, and falls back to
degraded direct operation when its socket cannot be reached.

Everything time- or process-shaped is injectable (``clock``, ``spawner``,
``scheduler``) so the acceptance tests stay local and deterministic. The
default spawner opens a real PTY per seat; the default clock is wall time.

Content rules (T10 / §13.3): no seat key plaintext, no rendered env values
and no canary strings ever reach the lock file, the supervisor store, an
event, or a PTY capture.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol, cast

from .errors import HarnessManifestError
from .guidance import apply_guidance
from .host import HarnessPlaneView, SeatKeyRateLimit
from .model import FULL_ACCESS_MODES, HarnessManifest
from .render import (
    Journal,
    RenderRefused,
    SeatContext,
    atomic_write,
    render_manifest,
    render_text,
    seat_environment,
)
from .seats import SeatBudget, SeatRefused, SeatService
from .skill_packs import SkillPackRefused, load_skill_payloads, project_skills
from .telemetry import TelemetryStore, infer_state

# --- exit codes (§2) -------------------------------------------------------

EXIT_OK = 0
EXIT_REFUSED = 2
EXIT_DEGRADED = 3
EXIT_INTERNAL = 4

# --- supervisor identity (§1) ----------------------------------------------

SABIROUTE_DIR = ".sabiroute"
LOCK_NAME = "supervisor.lock"
SOCKET_NAME = "supervisor.sock"
IDLE_EXIT_SECONDS = 60.0
SOCKET_WAIT_SECONDS = 5.0
DEGRADED_PREFIX = "[degraded: no supervisor]"

LIVE_STATUSES = frozenset({"up", "blocked", "waiting_restart"})

RESTART_BACKOFFS_S = (30, 60, 120)
RESTART_CUMULATIVE_CAP = 5
NO_RESTART_REASONS = frozenset({"key_revoked", "operator_stop", "operator_park"})

GATE_REFUSAL_CODES = frozenset(
    {
        "unknown_capability",
        "conflicting_capability",
        "expired_capability",
        "unsupported_capability",
        "protocol_disabled",
    }
)

QUARANTINE_FAILURES = 3
QUARANTINE_WINDOW = timedelta(hours=24)

_KEY_SHAPED = re.compile(r"sk-[A-Za-z0-9_\-]{8,}")


def redact_capture(text: str, canaries: Sequence[str] = ()) -> str:
    """Drop key-shaped tokens and registered canaries from a capture (§13.3)."""

    text = _KEY_SHAPED.sub("[redacted]", text)
    for canary in canaries:
        if canary:
            text = text.replace(canary, "[redacted]")
    return text


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class SupervisorRefused(Exception):
    """A supervisor operation was refused with a typed code (§2, exit 2)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


# --- seat row (§3 step 7, §18.3) -------------------------------------------


@dataclass(frozen=True)
class SupervisorSeatRow:
    """The supervisor's record of one live-or-stopped seat.

    Distinct from the H2 ``SeatRecord``: this row carries process facts
    (pid, PTY master, exit code and signal) that only the supervisor knows,
    and references the H2 seat by id.
    """

    name: str
    project: str
    seat_id: str
    manifest_id: str
    manifest_sha256: str | None
    virtual_model: str
    permission_profile: str
    escalation_reason: str | None
    pid: int | None
    pty_master_path: str | None
    cwd: str
    seat_home: str
    key_id: str | None
    started_at: datetime | None
    attach_tmux_session: str | None
    ready_state: str
    restart_count: int
    cumulative_restarts: int
    status: str
    exit_code: int | None = None
    terminating_signal: int | None = None
    stopped_at: datetime | None = None
    no_restart_reason: str | None = None
    budget_usd: str | None = None
    rate_limit: str | None = None
    restart_policy: str = "none"
    #: ADR-005: isolation declared by the manifest at launch.
    isolation_declared: str = "none"
    #: SC-T6-03: backend that enforced a declared ``sandbox`` wrap, if any.
    isolation_backend: str | None = None
    #: ADR-004 role tag used for role:<name> broadcast resolution.
    role: str | None = None
    #: SC-T6-07: automatic watchdog revivals already used on this row.
    #: The watchdog revives a killed seat exactly once (cap 1);
    #: a second kill quarantines instead of reviving again.
    watchdog_revivals: int = 0
    #: SC-T6-07: last heartbeat evidence for this seat (watchdog CLI
    #: stamps it; telemetry samples also count via the heartbeats map).
    last_heartbeat_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for item in self.__dataclass_fields__:
            value = getattr(self, item)
            payload[item] = value.isoformat() if isinstance(value, datetime) else value
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> SupervisorSeatRow:
        kwargs: dict[str, Any] = {}
        for item in cls.__dataclass_fields__:
            value = raw.get(item)
            if item in ("started_at", "stopped_at", "last_heartbeat_at") and isinstance(value, str):
                value = datetime.fromisoformat(value)
            kwargs[item] = value
        return cls(**kwargs)


# --- supervisor store -------------------------------------------------------


class SupervisorStore:
    """JSON-file store of supervisor rows and supervisor events.

    Never holds key material: rows carry ``key_id`` only.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"rows": {}, "events": []}
        return cast(dict[str, Any], json.loads(self.path.read_text(encoding="utf-8")))

    def _write(self, payload: dict[str, Any]) -> None:
        atomic_write(
            self.path,
            json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"),
            "0600",
        )

    @contextmanager
    def transaction(self) -> Iterator[dict[str, Any]]:
        """SC-T3-04: locked read-modify-write over the whole payload.

        Mission/task records live beside rows/events (no new tables);
        exits write atomically, exceptions leave the file untouched.
        """
        with self._lock:
            payload = self._read()
            yield payload
            self._write(payload)

    def save_row(self, row: SupervisorSeatRow) -> None:
        with self._lock:
            payload = self._read()
            payload["rows"][row.name] = row.to_dict()
            self._write(payload)

    def get_row(self, name: str) -> SupervisorSeatRow | None:
        raw = self._read()["rows"].get(name)
        return SupervisorSeatRow.from_dict(raw) if isinstance(raw, dict) else None

    def list_rows(self, project: str | None = None) -> list[SupervisorSeatRow]:
        rows = self._read()["rows"]
        out = [SupervisorSeatRow.from_dict(raw) for raw in rows.values()]
        if project is not None:
            out = [row for row in out if row.project == project]
        return out

    def append_event(
        self, name: str, kind: str, at: datetime, detail: str | None = None
    ) -> None:
        with self._lock:
            payload = self._read()
            payload["events"].append(
                {"name": name, "kind": kind, "at": at.isoformat(), "detail": detail}
            )
            self._write(payload)

    def events(self, name: str | None = None) -> list[dict[str, Any]]:
        events = cast(list[dict[str, Any]], self._read()["events"])
        if name is not None:
            events = [event for event in events if event.get("name") == name]
        return events


# --- lock and stale reclaim (§1) -------------------------------------------


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return pid > 0


def socket_probes(socket_path: Path, timeout: float = 1.0) -> bool:
    import socket as socket_module

    try:
        client = socket_module.socket(socket_module.AF_UNIX, socket_module.SOCK_STREAM)
        client.settimeout(timeout)
        client.connect(str(socket_path))
        client.sendall(b'{"op":"ping"}\n')
        client.settimeout(timeout)
        line = client.recv(4096)
        client.close()
        return b'"ok": true' in line or b'"ok":true' in line
    except OSError:
        return False


@dataclass(frozen=True)
class LockInfo:
    pid: int
    started_at: str
    socket: str


def acquire_lock(
    lock_path: Path,
    socket_path: Path,
    *,
    now: Callable[[], datetime],
    on_stale: Callable[[LockInfo], None] | None = None,
) -> tuple[str, LockInfo]:
    """Acquire the supervisor lock. Returns ("acquired"|"connected", info).

    An existing lock whose PID is alive and whose socket answers the health
    probe means another daemon owns this project: connect, never start a
    second one. A dead PID or a failed probe reclaims the stale lock and
    starts fresh; the reclaim is reported through ``on_stale`` so the caller
    can journal ``supervisor.stale_lock`` with the recorded PID.
    """

    info = LockInfo(os.getpid(), now().isoformat(), str(socket_path))
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        try:
            existing = LockInfo(**json.loads(lock_path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            existing = None
        if existing is not None and pid_alive(existing.pid):
            if socket_probes(Path(existing.socket)):
                return "connected", existing
        if existing is not None and on_stale is not None:
            on_stale(existing)
        lock_path.unlink(missing_ok=True)
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:  # lost a race to reclaim
            raise SupervisorRefused(
                "supervisor_race", f"lock {lock_path} was reclaimed by another process"
            ) from exc
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(vars(info), sort_keys=True))
    return "acquired", info


def release_lock(lock_path: Path, socket_path: Path) -> None:
    lock_path.unlink(missing_ok=True)
    socket_path.unlink(missing_ok=True)


# --- restart policy (§7, D-2) ----------------------------------------------


@dataclass(frozen=True)
class RestartDecision:
    action: str  # "restart" | "none" | "manual"
    delay_s: float
    reason: str


def decide_restart(
    row: SupervisorSeatRow,
    *,
    stop_reason: str | None,
    cap: int,
) -> RestartDecision:
    """Decide whether a crashed seat restarts, and when (§7).

    §7 default is ``none``: a seat that exits stays exited unless the seat
    was started with ``--on-failure``. An operator ``down`` or a key revoked
    for budget/security never restarts; the condition is recorded so
    ``seat ps`` can surface it.
    After 5 cumulative restarts the seat needs manual intervention.
    """

    if row.restart_policy != "on-failure":
        return RestartDecision("none", 0.0, "policy_none")
    if stop_reason in NO_RESTART_REASONS:
        return RestartDecision("none", 0.0, stop_reason or "suppressed")
    if row.cumulative_restarts >= RESTART_CUMULATIVE_CAP:
        return RestartDecision("manual", 0.0, "needs_manual_intervention")
    if row.restart_count >= cap:
        return RestartDecision("none", 0.0, "restart_cap_reached")
    index = min(row.restart_count, len(RESTART_BACKOFFS_S) - 1)
    return RestartDecision("restart", float(RESTART_BACKOFFS_S[index]), "on_failure")


# --- quarantine (§13.5, §3) -------------------------------------------------


@dataclass(frozen=True)
class QuarantineEntry:
    manifest_sha256: str
    quarantined_at: datetime
    reason: str
    cleared_by: str | None = None
    cleared_at: datetime | None = None


class QuarantineStore:
    """Manifest quarantine keyed by sha256, 3 gate failures per 24 h."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"failures": {}, "entries": {}}
        return cast(dict[str, Any], json.loads(self.path.read_text(encoding="utf-8")))

    def _write(self, payload: dict[str, Any]) -> None:
        atomic_write(
            self.path, json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"), "0600"
        )

    def record_gate_failure(self, manifest_sha256: str, *, now: datetime) -> bool:
        """Record one gate failure; True once the sha256 is quarantined."""

        with self._lock:
            payload = self._read()
            stamp = now.isoformat()
            failures = [
                item
                for item in payload["failures"].get(manifest_sha256, [])
                if datetime.fromisoformat(item) >= now - QUARANTINE_WINDOW
            ]
            failures.append(stamp)
            payload["failures"][manifest_sha256] = failures
            if len(failures) >= QUARANTINE_FAILURES:
                payload["entries"][manifest_sha256] = {
                    "manifest_sha256": manifest_sha256,
                    "quarantined_at": stamp,
                    "reason": f"{len(failures)} gate failures within 24 h",
                    "cleared_by": None,
                    "cleared_at": None,
                }
                self._write(payload)
                return True
            self._write(payload)
            return False

    def is_quarantined(self, manifest_sha256: str) -> bool:
        entry = self._read()["entries"].get(manifest_sha256)
        return bool(entry) and entry.get("cleared_at") is None

    def entry(self, manifest_sha256: str) -> QuarantineEntry | None:
        raw = self._read()["entries"].get(manifest_sha256)
        if not isinstance(raw, dict):
            return None
        return QuarantineEntry(
            manifest_sha256=raw["manifest_sha256"],
            quarantined_at=datetime.fromisoformat(raw["quarantined_at"]),
            reason=raw["reason"],
            cleared_by=raw.get("cleared_by"),
            cleared_at=(
                datetime.fromisoformat(raw["cleared_at"]) if raw.get("cleared_at") else None
            ),
        )

    def unquarantine(
        self, manifest_sha256: str, *, reason: str, cleared_by: str, now: datetime
    ) -> QuarantineEntry:
        with self._lock:
            payload = self._read()
            raw = payload["entries"].get(manifest_sha256)
            if not isinstance(raw, dict):
                raise SupervisorRefused(
                    "not_quarantined", f"{manifest_sha256} is not quarantined"
                )
            raw["cleared_by"] = cleared_by
            raw["cleared_at"] = now.isoformat()
            raw["clear_reason"] = reason
            self._write(payload)
            return QuarantineEntry(
                manifest_sha256=manifest_sha256,
                quarantined_at=datetime.fromisoformat(raw["quarantined_at"]),
                reason=raw["reason"],
                cleared_by=cleared_by,
                cleared_at=now,
            )


# --- journal pruning (§8.1, D-4) --------------------------------------------


@dataclass(frozen=True)
class PruneReport:
    journals: int
    rows_removed: int
    blobs_removed: int


def prune_journals(
    journal_paths: Sequence[Path],
    *,
    retention_days: int,
    now: datetime,
) -> PruneReport:
    """Delete journal rows older than the retention window and their blobs.

    Crash-safe order: rows go first, then the content-addressed blobs that no
    remaining row references. A crash between the two leaves orphan blobs
    only; the next run sweeps them, so re-running is idempotent and safe.
    """

    cutoff = now - timedelta(days=retention_days)
    rows_removed = 0
    blobs_removed = 0
    journals = 0
    for journal_path in journal_paths:
        journal_path = Path(journal_path)
        if not journal_path.exists():
            continue
        journals += 1
        blob_dir = journal_path.parent / "blobs"
        records = [
            json.loads(line)
            for line in journal_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        kept_lines: list[str] = []
        removed = 0
        for record in records:
            stamp = record.get("ts")
            if isinstance(stamp, str) and datetime.fromisoformat(stamp) < cutoff:
                removed += 1
                continue
            kept_lines.append(json.dumps(record, sort_keys=True))
        if removed:
            body = "".join(line + "\n" for line in kept_lines).encode("utf-8")
            tmp = journal_path.with_name(journal_path.name + ".prune.tmp")
            tmp.write_bytes(body)
            os.replace(tmp, journal_path)
            rows_removed += removed
        # Blob sweep: delete blobs no remaining row references.
        if blob_dir.is_dir():
            referenced = {
                json.loads(line).get("before_sha256") for line in kept_lines
            }
            referenced.discard(None)
            for blob in sorted(blob_dir.iterdir()):
                if blob.is_file() and blob.name not in referenced:
                    blob.unlink()
                    blobs_removed += 1
    return PruneReport(journals=journals, rows_removed=rows_removed, blobs_removed=blobs_removed)


# --- journal-backed undo (§8.3) ---------------------------------------------


@dataclass(frozen=True)
class UndoOutcome:
    path: str
    outcome: str  # "restored" | "deleted"
    before_sha256: str | None
    after_sha256: str | None
    revoked_key: bool
    # ADR-004: the message that caused this change, when known.
    journal_ref: str | None = None


def undo_path(
    journal: Journal,
    target: Path,
    *,
    seat_home: Path,
    revoke: Callable[[], bool] | None = None,
    on_event: Callable[[str, dict[str, Any]], None] | None = None,
) -> UndoOutcome:
    """Restore the latest journaled write for ``target`` (§8.3).

    Refuses with ``undo_unavailable`` when the backup blob is missing
    (pruned or backup failed): the journal entry is final, the hashes are
    printed, and nothing is written. A successful undo revokes the seat key
    bound to the seat, because a rolled-back file may carry a stale key
    reference.
    """

    from .render import resolve_target

    pending = [
        record
        for record in journal.records()
        if "after_sha256" in record and "undo_of" not in record
    ]
    matching = [
        record
        for record in pending
        if resolve_target(seat_home, record["relative_path"]) == target.resolve()
    ]
    if not matching:
        raise SupervisorRefused("nothing-to-undo", f"no journaled write for {target}")
    entry = matching[-1]
    before = entry.get("before_sha256")
    if before is None:
        target.unlink(missing_ok=True)
        outcome = "deleted"
    else:
        try:
            blob = journal.read_blob(before)
        except FileNotFoundError:
            raise SupervisorRefused(
                "undo_unavailable",
                f"backup for {entry['relative_path']} is missing "
                f"(before={str(before)[:12]}…, after={entry['after_sha256'][:12]}…); "
                "the journal entry is final",
            ) from None
        atomic_write(target, blob, entry.get("mode", "0600"))
        outcome = "restored"
    revoked = bool(revoke()) if revoke is not None else False
    journal_ref = entry.get("journal_ref")
    journal.record(
        {
            "undo_of": entry["seq"],
            "seat": entry.get("seat"),
            "relative_path": entry["relative_path"],
            "outcome": outcome,
            "restored_sha256": before,
            "key_revoked": revoked,
            "journal_ref": journal_ref,
        }
    )
    if on_event is not None:
        on_event(
            "seat.undone",
            {
                "path": entry["relative_path"],
                "before_sha256": before,
                "after_sha256": entry["after_sha256"],
                "key_revoked": revoked,
                "journal_ref": journal_ref,
            },
        )
    return UndoOutcome(
        path=str(target),
        outcome=outcome,
        before_sha256=before,
        after_sha256=entry["after_sha256"],
        revoked_key=revoked,
        journal_ref=journal_ref,
    )


# --- process spawn (§4.1, D-1) ----------------------------------------------


class SpawnHandle(Protocol):
    pid: int
    master_path: str

    def terminate(self, grace_s: float) -> tuple[int | None, int | None]: ...

    def output(self) -> str: ...


@dataclass
class PtySpawnHandle:
    """One seat process on its own PTY in its own process group."""

    pid: int
    master_path: str
    process: subprocess.Popen[bytes]
    master_fd: int
    log_path: Path
    canaries: tuple[str, ...] = ()
    subscribers: list[Any] = field(default_factory=list)
    _sub_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def subscribe(self, conn: Any) -> None:
        """Register an attached terminal; the mirror thread fans out to it."""

        with self._sub_lock:
            self.subscribers.append(conn)

    def unsubscribe(self, conn: Any) -> None:
        with self._sub_lock:
            try:
                self.subscribers.remove(conn)
            except ValueError:
                pass

    def broadcast(self, chunk: bytes) -> None:
        """Send one PTY chunk to every attached terminal (§4.2)."""

        with self._sub_lock:
            for conn in list(self.subscribers):
                try:
                    conn.sendall(chunk)
                except OSError:
                    self.subscribers.remove(conn)

    def signal_group(self, sig: int) -> None:
        """SC-T4-09: signal the seat's whole process group (park/unpark)."""
        try:
            os.killpg(self.pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            pass

    def terminate(self, grace_s: float) -> tuple[int | None, int | None]:
        try:
            os.killpg(self.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        deadline = time.monotonic() + grace_s
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                break
            time.sleep(0.05)
        sig: int | None = None
        code: int | None = None
        if self.process.poll() is None:
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:  # pragma: no cover - kernel backstop
                pass
        status = self.process.returncode
        if status is not None and status < 0:
            sig = -status
        else:
            code = status
        try:
            os.close(self.master_fd)
        except OSError:
            pass
        return code, sig

    def output(self) -> str:
        try:
            raw = self.log_path.read_bytes().decode("utf-8", errors="replace")
        except OSError:
            return ""
        return redact_capture(raw, self.canaries)


class PtySpawner:
    """The default spawner: PTY per seat, setsid, mirrored redacted log."""

    def __init__(self, canaries: Sequence[str] = ()) -> None:
        self.canaries = tuple(canaries)

    def spawn(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        environment: dict[str, str],
        log_path: Path,
    ) -> PtySpawnHandle:
        import pty

        master_fd, slave_fd = pty.openpty()
        log_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not log_path.exists():
            log_path.touch(mode=0o600)
        process = subprocess.Popen(
            list(argv),
            cwd=str(cwd),
            env=dict(environment),
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            start_new_session=True,
            close_fds=True,
        )
        os.close(slave_fd)
        try:
            tty_name = os.ttyname(master_fd)
        except (OSError, ValueError):  # pragma: no cover - platform backstop
            tty_name = f"pts-{master_fd}"
        handle = PtySpawnHandle(
            pid=process.pid,
            master_path=tty_name if tty_name.startswith("/dev/") else f"/dev/{tty_name}",
            process=process,
            master_fd=master_fd,
            log_path=log_path,
            canaries=self.canaries,
        )

        def mirror() -> None:
            try:
                while True:
                    chunk = os.read(master_fd, 4096)
                    if not chunk:
                        break
                    handle.broadcast(chunk)
                    with open(log_path, "ab") as stream:
                        stream.write(
                            redact_capture(
                                chunk.decode("utf-8", errors="replace"), self.canaries
                            ).encode("utf-8")
                        )
            except OSError:
                pass

        thread = threading.Thread(target=mirror, daemon=True)
        thread.start()
        return handle


class FakeSpawnHandle:
    """Test double: records teardown, reports a scripted exit."""

    def __init__(
        self,
        pid: int,
        master_path: str,
        *,
        exit_code: int | None = None,
        terminating_signal: int | None = None,
        output: str = "",
    ) -> None:
        self.pid = pid
        self.master_path = master_path
        self.exit_code = exit_code
        self.terminating_signal = terminating_signal
        self._output = output
        self.terminated = False
        self.terminate_calls: list[float] = []
        self.signals: list[int] = []

    def signal_group(self, sig: int) -> None:
        self.signals.append(sig)

    def terminate(self, grace_s: float) -> tuple[int | None, int | None]:
        self.terminate_calls.append(grace_s)
        self.terminated = True
        return self.exit_code, self.terminating_signal

    def output(self) -> str:
        return self._output


class ScriptedSpawner:
    """Test double for :class:`PtySpawner`."""

    def __init__(self) -> None:
        self.handles: list[FakeSpawnHandle] = []
        self.spawned: list[dict[str, Any]] = []
        self._next_pid = 4242
        self.fail_with: Exception | None = None

    def spawn(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        environment: dict[str, str],
        log_path: Path,
    ) -> FakeSpawnHandle:
        if self.fail_with is not None:
            raise self.fail_with
        self.spawned.append(
            {"argv": list(argv), "cwd": str(cwd), "environment": dict(environment)}
        )
        self._next_pid += 1
        handle = FakeSpawnHandle(self._next_pid, f"/dev/pts/{self._next_pid}")
        self.handles.append(handle)
        return handle


# --- ready inference (§5) ----------------------------------------------------


def ready_state(
    seat_id: str,
    telemetry_store: TelemetryStore,
    *,
    now: datetime,
    idle_after_seconds: int = 30,
    blocked_after_refusals: int = 3,
    process_alive: bool = True,
) -> str:
    """Derive the ready state from telemetry evidence only (§5).

    ``degraded`` when the harness process is not running; otherwise the H3
    inference. Never claims a state without evidence: no events → ``unknown``.
    """

    if not process_alive:
        return "degraded"
    inference = infer_state(
        seat_id,
        telemetry_store.events_for(seat_id),
        now=now,
        idle_after_seconds=idle_after_seconds,
        blocked_after_refusals=blocked_after_refusals,
    )
    return inference.state


def wait_for_ready(
    seat_id: str,
    telemetry_store: TelemetryStore,
    *,
    timeout_s: float,
    poll_s: float = 0.05,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    idle_after_seconds: int = 30,
    blocked_after_refusals: int = 3,
) -> tuple[str, bool]:
    """Wait for the first telemetry evidence; return (state, timed_out).

    A timeout expires to ``unknown`` and says so — never to a claim (§5,
    §18.5).
    """

    deadline = time.monotonic() + timeout_s
    while True:
        state = ready_state(
            seat_id,
            telemetry_store,
            now=now(),
            idle_after_seconds=idle_after_seconds,
            blocked_after_refusals=blocked_after_refusals,
        )
        if telemetry_store.events_for(seat_id):
            return state, False
        if time.monotonic() >= deadline:
            return "unknown", True
        sleep(poll_s)


# --- permission escalation (§6.2) -------------------------------------------


def resolve_permission(
    manifest: HarnessManifest,
    *,
    requested_mode: str | None,
    allow_full_access: bool,
    reason: str | None,
) -> str:
    """Resolve the permission profile, enforcing the escalation gate (§6.2).

    Full access needs BOTH ``--allow-full-access`` and a non-empty
    ``--reason``; either missing while requesting a full-access mode is the
    refusal ``escalation_incomplete``. The default is least privilege (D-11):
    the manifest's declared ``permissions.default``.
    """

    profile = requested_mode or manifest.permissions_default
    names = {item.name for item in manifest.permission_modes}
    if profile not in names:
        raise SupervisorRefused(
            "unknown_mode", f"permission mode {profile!r} is not declared"
        )
    if profile in FULL_ACCESS_MODES and not (allow_full_access and reason and reason.strip()):
        raise SupervisorRefused(
            "escalation_incomplete",
            f"full-access mode {profile!r} requires --allow-full-access and --reason",
        )
    return profile


def _seat_budget(raw: str | None) -> SeatBudget | None:
    """Parse ``--budget-usd`` into the seat-local daily ceiling (§6.3)."""

    if raw is None:
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise SupervisorRefused(
            "invalid_budget", f"--budget-usd {raw!r} is not a decimal number"
        ) from exc
    if value <= 0:
        raise SupervisorRefused("invalid_budget", "--budget-usd must be positive")
    return SeatBudget(daily_cost_usd=value)


def _rate_limit(raw: str | None) -> SeatKeyRateLimit | None:
    """Parse ``--rate-limit <rpm>[/<burst>]`` into the key rate limit (§6.3)."""

    if raw is None:
        return None
    parts = raw.split("/")
    try:
        rpm = int(parts[0])
        burst = int(parts[1]) if len(parts) > 1 else rpm
    except ValueError as exc:
        raise SupervisorRefused(
            "invalid_rate_limit",
            f"--rate-limit {raw!r} must be <requests-per-minute>[/<burst>]",
        ) from exc
    if rpm < 1 or burst < 1:
        raise SupervisorRefused(
            "invalid_rate_limit", "--rate-limit values must be positive"
        )
    return SeatKeyRateLimit(requests_per_minute=rpm, burst_capacity=burst)


# --- the daemon (§1) ---------------------------------------------------------


@dataclass
class DaemonOptions:
    project: str
    project_dir: Path
    state_dir: Path
    settings: Any  # HarnessPlaneView
    service: SeatService
    telemetry_store: TelemetryStore
    spawner: Any  # PtySpawner | ScriptedSpawner
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    scheduler: Callable[[float, Callable[[], None]], Any] | None = None
    canaries: Sequence[str] = ()
    tmux_runner: Callable[[Sequence[str]], Any] | None = None
    #: ADR-005: host isolation evidence source; defaults to the live probe.
    isolation_probe: Callable[[], Any] | None = None
    #: SC-T6-03: sandbox wrap seam; defaults to isolation.plan_wrap.
    sandbox_wrap: Callable[..., Any] | None = None
    #: SC-T5-01: FS-015 catalog (builtin + user) feeding skill projection.
    #: ``None`` is today's behaviour: no catalog, no skills projected.
    catalog: Any = None
    #: SC-T5-01: shipped skill payload root; defaults to the builtin packs.
    skill_pack_dir: Path | None = None


def _project_catalog_skills(
    catalog: Any,
    *,
    home: Path,
    harness_id: str,
    journal: Journal,
    seat_id: str,
    pack_dir: Path | None = None,
) -> tuple[dict[str, Any], ...]:
    """SC-T5-01: project shipped skill packs for this harness into the home.

    No catalog (the default) means no skills — byte-identical to prior
    behaviour. With a catalog, builtin skills are projected and user
    skills are disclosed in the returned records only via the caller;
    here they are simply not shipped (no payload), never an error.
    """
    if catalog is None:
        return ()
    payloads, _skipped_user = load_skill_payloads(catalog, pack_dir=pack_dir)
    if not payloads:
        return ()
    return project_skills(
        home, harness_id=harness_id, payloads=payloads, journal=journal, seat_id=seat_id
    )


def _write_guidance_block(
    home: Path, seat_name: str, guidance: str, journal: Journal
) -> None:
    """SC-T3-01(c): write team guidance into the seat home managed block.

    Default target is ``guidance.md`` inside the seat home (FS-008 §10).
    The content pointer/copied text lives inside the marked block only;
    outside bytes are never read or written. Journaled like render writes
    so ``undo`` restores the previous file. ``GuidanceRefused`` propagates
    and the caller rolls the seat back (key revoked).
    """
    from .render import _sha256_bytes

    target = home / "guidance.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        current = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        current = ""
    write = apply_guidance(current, guidance)
    data = write.text.encode("utf-8")
    before_bytes = current.encode("utf-8") if current else None
    before = journal.save_before(before_bytes) if before_bytes is not None else None
    atomic_write(target, data, "0600")
    journal.record(
        {
            "row_id": home.name,
            "kind": "guidance",
            "seat_name": seat_name,
            "relative_path": target.relative_to(home.resolve()).as_posix()
            if target.exists()
            else "guidance.md",
            "mode": "0600",
            "before_sha256": before,
            "after_sha256": _sha256_bytes(data),
            "begin_line": write.begin_line,
            "end_line": write.end_line,
            "marker_sha256": write.marker_sha256,
            "body_sha256": write.body_sha256,
        }
    )


# --- SC-T1-07: adopt/preflight for existing sessions -----------------------
# Discovery is read-only: tmux list-sessions and row/pid/PTY probes only.
# Nothing here sends input to any session. Adoption mutates only rows the
# daemon already owns (the adopt_orphans path); foreign or ambiguous
# sessions (no owning row, or several candidate rows) are refused by name.

def _preflight_row(row: SupervisorSeatRow) -> dict[str, Any]:
    """Classify one existing row for adoptability, with named reasons."""
    pid = row.pid
    alive = pid is not None and pid_alive(pid)
    pty_ok = bool(row.pty_master_path) and Path(str(row.pty_master_path)).exists()
    if row.status not in LIVE_STATUSES:
        verdict, reasons = "not_live", [f"status {row.status!r} is not live"]
    elif not alive:
        verdict, reasons = "dead", [f"pid {pid} is not alive"]
    elif not pty_ok:
        verdict, reasons = "pty_missing", ["PTY device path missing or gone"]
    else:
        verdict, reasons = "adoptable", ["live pid bound to its PTY"]
    if row.pty_master_path and not pty_ok and verdict == "adoptable":
        verdict, reasons = "pty_missing", ["PTY device path missing or gone"]
    return {
        "name": row.name,
        "seat_id": row.seat_id,
        "status": row.status,
        "pid": pid,
        "pid_alive": alive,
        "pty": row.pty_master_path,
        "pty_exists": pty_ok,
        "verdict": verdict,
        "reasons": reasons,
    }

def preflight_rows(rows: list[SupervisorSeatRow]) -> list[dict[str, Any]]:
    """Read-only classification of every stored row (never mutates)."""
    return [_preflight_row(r) for r in rows]

def discover_sessions(runner: Any, *, project: str) -> dict[str, Any]:
    """Read-only tmux session discovery (list-sessions only).

    Sends no input and creates nothing. A missing/unavailable tmux is
    an honest empty result with the reason named, never an exception
    into the CLI. Sessions are classified: ours (sabiroute-<project>-*
    prefix), foreign (anything else).
    """
    prefix = f"sabiroute-{project}-"
    try:
        result = runner(
            ["tmux", "list-sessions", "-F", "#{session_name}"],
            capture_output=True, text=True, timeout=10,
        )
    except Exception as exc:  # noqa: BLE001 - discovery down means unknown
        return {"tmux_available": False, "error_class": type(exc).__name__,
                "sessions": [], "ours": [], "foreign": []}
    if getattr(result, "returncode", 1) != 0:
        return {"tmux_available": False, "error_class": "tmux_unavailable",
                "sessions": [], "ours": [], "foreign": []}
    names = [ln.strip() for ln in str(getattr(result, "stdout", "")).splitlines() if ln.strip()]
    ours = [n for n in names if n.startswith(prefix)]
    foreign = [n for n in names if not n.startswith(prefix)]
    return {"tmux_available": True, "error_class": None,
            "sessions": names, "ours": ours, "foreign": foreign}

def verdict_for_session(name: str, discovery: dict[str, Any]) -> str:
    """Classify one requested session name against discovery evidence."""
    if not discovery.get("tmux_available"):
        return "unknown"
    if name in (discovery.get("ours") or []):
        return "ours"
    if name in (discovery.get("foreign") or []):
        return "foreign"
    return "absent"


def _attention_for(
    row: Any, state: str, inference: Any
) -> dict[str, Any] | None:
    """SC-T4-03: "needs you" roll-up for one ps row, or None.

    Reasons are evidence-derived only (row status, ready inference,
    restart count). An ``unknown`` state with no story is NOT attention:
    scripted/stub seats must not raise false alarms.
    """
    status = getattr(row, "status", None)
    if status == "blocked":
        reason = getattr(inference, "reason", None)
        if not reason:
            reason = (
                "seat reported Blocked and is waiting on input or permission; "
                "inspect logs"
            )
        return {"kind": "blocked", "reason": str(reason)}
    if status == "failed" or (status == "down" and row.restart_count > 0 and state != "up"):
        return {
            "kind": "failed",
            "reason": f"seat stopped after {row.restart_count} restart(s); inspect logs",
        }
    if status == "waiting_restart":
        return {"kind": "restarting", "reason": "seat is waiting to restart"}
    return None


class SupervisorDaemon:
    """Per-project daemon state machine; socket transport is pluggable."""

    def __init__(self, options: DaemonOptions) -> None:
        self.options = replace(options, settings=HarnessPlaneView.from_settings(options.settings))
        self.root = options.project_dir / SABIROUTE_DIR
        self.lock_path = self.root / LOCK_NAME
        self.socket_path = self.root / SOCKET_NAME
        self.store = SupervisorStore(options.state_dir / "supervisor" / "supervisor.json")
        self.quarantine = QuarantineStore(
            options.state_dir / "supervisor" / "quarantine.json"
        )
        self.handles: dict[str, Any] = {}
        self.monitors: dict[str, threading.Thread] = {}
        self._relays: dict[str, tuple[Any, threading.Event, threading.Thread]] = {}
        self.timers: list[Any] = []
        self._last_activity = options.clock()
        self._journal_dir = options.state_dir / "journals"
        self._stop_requested = False

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> str:
        def on_stale(info: LockInfo) -> None:
            self.store.append_event(
                "_supervisor",
                "supervisor.stale_lock",
                self.options.clock(),
                f"pid={info.pid}",
            )

        outcome, info = acquire_lock(
            self.lock_path,
            self.socket_path,
            now=self.options.clock,
            on_stale=on_stale,
        )
        self.store.append_event(
            "_supervisor", "supervisor.start", self.options.clock(), f"{outcome} pid={info.pid}"
        )
        self.adopt_orphans()
        return outcome

    def adopt_orphans(self) -> None:
        """Adopt a live process bound to its PTY; orphan and revoke the dead.

        §1: a supervisor restart must not kill healthy seats. A row whose PID
        is alive and whose PTY device still exists is adopted (the key stays
        valid); only a dead PID or a lost PTY is orphaned and revoked.
        """

        for row in self.store.list_rows(self.options.project):
            if row.status not in LIVE_STATUSES:
                continue
            if row.name in self.handles:
                continue  # already owned in-process
            if self._adoptable(row):
                self.store.append_event(
                    row.name,
                    "seat.adopted",
                    self.options.clock(),
                    f"pid={row.pid} pty={row.pty_master_path}",
                )
                continue
            self.store.save_row(replace(row, status="orphaned"))
            self._revoke(row)
            self.store.append_event(
                row.name, "seat.orphaned", self.options.clock(), f"pid={row.pid}"
            )

    @staticmethod
    def _adoptable(row: SupervisorSeatRow) -> bool:
        """A live PID bound to the expected PTY is adopted, never killed (§1)."""

        if row.pid is None or not pid_alive(row.pid):
            return False
        if not row.pty_master_path:
            return False
        return Path(row.pty_master_path).exists()

    def stop(self, reason: str = "supervisor shutdown") -> None:
        self._stop_requested = True
        for server, stop, _thread in self._relays.values():
            stop.set()
            try:
                server.close()
            except OSError:
                pass
        for name in list(self._relays):
            self._relay_path(name).unlink(missing_ok=True)
        self._relays.clear()
        for timer in self.timers:
            try:
                timer.cancel()
            except Exception:  # noqa: BLE001
                pass
        self.timers.clear()
        self.store.append_event(
            "_supervisor", "supervisor.exit", self.options.clock(), reason
        )
        release_lock(self.lock_path, self.socket_path)

    def idle_check(self) -> bool:
        """Exit when the last seat stopped 60 s ago (§1 idle exit)."""

        live = [
            row
            for row in self.store.list_rows(self.options.project)
            if row.status in LIVE_STATUSES
        ]
        if live:
            self._last_activity = self.options.clock()
            return False
        elapsed = (self.options.clock() - self._last_activity).total_seconds()
        if elapsed >= IDLE_EXIT_SECONDS:
            self.stop("idle exit")
            return True
        return False

    # -- control socket (§1) ------------------------------------------------

    def serve(self, *, ready_file: Path | None = None) -> int:
        """Bind the control socket and serve until stopped or idle (§1).

        Acquires the lock first (a second daemon for the project reports
        the ``connected`` outcome and exits without binding), binds
        ``.sabiroute/supervisor.sock`` at mode 0600, answers the
        JSON-lines control protocol (``ping`` for the health probe,
        ``stop`` for a clean shutdown), and exits via :meth:`idle_check`
        60 s after the last seat stops. The listening socket is what
        ``socket_probes`` checks: a live daemon answers ping, a dead
        one's socket file refuses connections and the lock reclaim has
        already unlinked it.
        """
        import socket as _socket
        import threading as _threading

        outcome = self.start()
        if outcome == "connected":
            if ready_file is not None:
                ready_file.parent.mkdir(parents=True, exist_ok=True)
                ready_file.write_text("connected\n", encoding="utf-8")
            return 0
        self.root.mkdir(parents=True, exist_ok=True)
        self.socket_path.unlink(missing_ok=True)
        server = _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM)
        try:
            server.bind(str(self.socket_path))
            os.chmod(self.socket_path, 0o600)
            server.listen(16)
            server.settimeout(0.5)
        except OSError:
            server.close()
            self.stop("socket bind failed")
            raise
        if ready_file is not None:
            ready_file.parent.mkdir(parents=True, exist_ok=True)
            ready_file.write_text("ready\n", encoding="utf-8")

        def handle(conn: _socket.socket) -> None:
            try:
                with conn:
                    data = b""
                    while b"\n" not in data and len(data) < 65536:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                    try:
                        request = json.loads(data or b"{}")
                    except ValueError:
                        request = {}
                    op = request.get("op") if isinstance(request, dict) else None
                    if op == "stop":
                        self._stop_via_socket = True
                        conn.sendall(b'{"ok": true, "op": "stop"}\n')
                    else:
                        conn.sendall(b'{"ok": true, "op": "ping"}\n')
            except OSError:
                pass

        self._stop_via_socket = False
        try:
            while not self._stop_requested and not self._stop_via_socket:
                try:
                    conn, _ = server.accept()
                except TimeoutError:
                    pass
                except OSError:
                    break
                else:
                    _threading.Thread(
                        target=handle, args=(conn,), daemon=True
                    ).start()
                if not self._stop_via_socket and self.idle_check():
                    break
        finally:
            try:
                server.close()
            except OSError:
                pass
            if not self._stop_requested:
                self.stop("serve loop exited")
        return 0

    # -- seat operations ------------------------------------------------------

    def _journals(self) -> list[Path]:
        if not self._journal_dir.exists():
            return []
        return sorted(self._journal_dir.glob("*.jsonl"))

    def prune_journal(self) -> PruneReport:
        return prune_journals(
            self._journals(),
            retention_days=self.options.settings.journal_retention_days,
            now=self.options.clock(),
        )

    def _revoke(self, row: SupervisorSeatRow) -> None:
        if row.key_id is None:
            return
        try:
            self.options.service.key_issuer.revoke(row.key_id, self.options.clock())
        except Exception:  # noqa: BLE001 - a failed revoke must not mask the outcome
            pass

    def up(
        self,
        *,
        name: str,
        manifest: HarnessManifest,
        virtual_model: str,
        known_models: frozenset[str],
        requested_mode: str | None = None,
        allow_full_access: bool = False,
        allow_unverified: bool = False,
        reason: str | None = None,
        cwd: Path | None = None,
        budget_usd: str | None = None,
        rate_limit: str | None = None,
        restart_policy: str = "none",
        role: str | None = None,
        guidance: str | None = None,
        restart_count: int = 0,
        cumulative_restarts: int = 0,
        watchdog_revivals: int = 0,
    ) -> SupervisorSeatRow:
        """All-or-nothing ``up`` (§3): any step failure rolls back and revokes
        the issued key before returning."""

        if not self.options.settings.enabled:
            raise SupervisorRefused(
                "harness_plane_disabled",
                "harness_plane.enabled is false; run: config set harness_plane.enabled true",
            )
        existing = self.store.get_row(name)
        if existing is not None and existing.status in LIVE_STATUSES:
            raise SupervisorRefused("seat_exists", f"seat {name!r} is already up")
        sha = manifest.sha256
        if sha is not None and self.quarantine.is_quarantined(sha):
            raise SupervisorRefused(
                "manifest_quarantined", f"manifest {sha[:12]}… is quarantined"
            )
        if known_models and virtual_model not in known_models:
            raise SupervisorRefused(
                "model_unknown", f"virtual model {virtual_model!r} is unknown"
            )
        # ADR-005 launch gate: refuse only when the declaration exceeds the
        # evidence this host provides. Runs before any key or process exists.
        from .isolation import IsolationLevel
        from .isolation import check as isolation_check
        from .isolation import probe as isolation_probe

        declared_isolation = getattr(manifest, "isolation", "none") or "none"
        evidence = (
            self.options.isolation_probe()
            if self.options.isolation_probe is not None
            else isolation_probe()
        )
        decision = isolation_check(
            cast(IsolationLevel, declared_isolation), evidence
        )
        if not decision.allowed:
            raise SupervisorRefused(
                "isolation_exceeded",
                f"seat {name!r}: declared isolation {declared_isolation!r} "
                f"exceeds detected {evidence.level!r}; "
                f"evidence: {'; '.join(evidence.evidence)}",
            )
        # SC-T6-03: a declared ``sandbox`` must be *wrapped* by a delegate
        # backend (ADR-005 Option C). plan_wrap is computed at spawn time
        # (needs home/cwd); here we only prove one is available.
        if declared_isolation == "sandbox":
            from .isolation import SandboxRefused, plan_wrap

            try:
                _probe_wrap = (
                    self.options.sandbox_wrap(
                        ["/bin/true"],
                        declared="sandbox",
                        home=self.root / "seats" / name,
                        cwd=(cwd or self.options.project_dir),
                    )
                    if self.options.sandbox_wrap is not None
                    else plan_wrap(
                        ["/bin/true"],
                        declared="sandbox",
                        home=self.root / "seats" / name,
                        cwd=(cwd or self.options.project_dir),
                    )
                )
            except SandboxRefused as exc:
                raise SupervisorRefused("sandbox_unavailable", str(exc)) from exc
            _ = _probe_wrap  # availability proof only; real wrap at spawn
        profile = resolve_permission(
            manifest,
            requested_mode=requested_mode,
            allow_full_access=allow_full_access,
            reason=reason,
        )
        work_dir = (cwd or self.options.project_dir).resolve()
        home = self.root / "seats" / name  # D-3

        budget = _seat_budget(budget_usd)
        rate = _rate_limit(rate_limit)
        try:
            seat, plaintext = self.options.service.create_seat(
                manifest,
                project_id=self.options.project,
                virtual_model=virtual_model,
                home_path=str(home),
                created_by="sabiroute seat up",
                permission_profile=profile,
                escalation_reason=reason,
                budget=budget,
                rate_limit=rate,
                allow_unverified=allow_unverified,
            )
        except SeatRefused as exc:
            if sha is not None and exc.code in GATE_REFUSAL_CODES:
                if self.quarantine.record_gate_failure(sha, now=self.options.clock()):
                    self.store.append_event(
                        name,
                        "manifest.quarantined",
                        self.options.clock(),
                        f"sha256={sha}",
                    )
            raise SupervisorRefused(exc.code, exc.reason) from exc

        try:
            home.mkdir(parents=True, exist_ok=True, mode=0o700)
            gateway = os.environ.get(
                "SABIROUTE_GATEWAY_URL", "http://127.0.0.1:8000"
            ).rstrip("/")
            context = SeatContext(
                id=seat.id,
                name=name,
                home=home,
                cwd=work_dir,
                model=virtual_model,
                gateway_base_url=gateway,
                gateway_openai_base_url=gateway + "/v1",
                seat_key=plaintext,
            )
            journal = Journal(self._journal_dir / f"{seat.id}.jsonl")
            rendered = render_manifest(manifest, context, journal)
            # PL-15 closure (ADR-003 test 6): a rendered config naming an
            # MCP server directly bypasses the controlled proxy. Warn at
            # seat-up (names only); the seat still starts.
            if rendered.unproxied_servers:
                journal.record(
                    {
                        "kind": "warning",
                        "code": "mcp_unproxied",
                        "seat_id": seat.id,
                        "servers": list(rendered.unproxied_servers),
                    }
                )
            if guidance:
                _write_guidance_block(home, name, guidance, journal)
            skills_projected = _project_catalog_skills(
                self.options.catalog,
                home=home,
                harness_id=manifest.id,
                journal=journal,
                seat_id=seat.id,
                pack_dir=self.options.skill_pack_dir,
            )

            argv = list(manifest.launch_argv)
            isolation_backend: str | None = None
            if declared_isolation == "sandbox":
                from .isolation import SandboxRefused, plan_wrap

                try:
                    wrap = (
                        self.options.sandbox_wrap(
                            argv, declared="sandbox", home=home, cwd=work_dir
                        )
                        if self.options.sandbox_wrap is not None
                        else plan_wrap(
                            argv, declared="sandbox", home=home, cwd=work_dir
                        )
                    )
                except SandboxRefused as exc:
                    self._revoke_from_seat(seat)
                    raise SupervisorRefused(
                        "sandbox_unavailable", str(exc)
                    ) from exc
                if wrap is not None:
                    argv = list(wrap.argv)
                    isolation_backend = wrap.backend
            mode = manifest.mode(profile)
            if mode is not None:
                argv.extend(render_text(item, context) for item in mode.argv_append)
            environment = dict(seat_environment(manifest, context))
            environment["PATH"] = os.environ.get("PATH") or os.defpath
            # ADR-004: supervisor-stamped process identity for send attribution.
            environment["SABIROUTE_SEAT_NAME"] = name
            environment["SABIROUTE_SEAT_ID"] = seat.id
            handle = self.options.spawner.spawn(
                argv,
                cwd=work_dir,
                environment=environment,
                log_path=home / "pty.log",
            )
        except (HarnessManifestError, RenderRefused, OSError) as exc:
            self._revoke_from_seat(seat)
            raise SupervisorRefused(
                "spawn_failed", f"up step failed, rolled back: {exc}"
            ) from exc
        except SkillPackRefused as exc:
            self._revoke_from_seat(seat)
            raise SupervisorRefused(exc.code, exc.message) from exc

        now = self.options.clock()
        row = SupervisorSeatRow(
            name=name,
            project=self.options.project,
            seat_id=seat.id,
            manifest_id=manifest.id,
            manifest_sha256=sha,
            virtual_model=virtual_model,
            permission_profile=profile,
            escalation_reason=reason,
            pid=handle.pid,
            pty_master_path=handle.master_path,
            cwd=str(work_dir),
            seat_home=str(home),
            key_id=seat.key_id,
            started_at=now,
            attach_tmux_session=None,
            ready_state="unknown",
            restart_count=restart_count,
            cumulative_restarts=cumulative_restarts,
            status="up",
            budget_usd=budget_usd,
            rate_limit=rate_limit,
            restart_policy=restart_policy,
            watchdog_revivals=watchdog_revivals,
            isolation_declared=declared_isolation,
            isolation_backend=isolation_backend,
            role=role,
        )
        self.handles[name] = handle
        self.store.save_row(row)
        if skills_projected:
            self.store.append_event(
                name,
                "seat.skills_projected",
                self.options.clock(),
                ", ".join(
                    f"{rec['skill_id']}@{rec['relative_path']}"
                    for rec in skills_projected
                ),
            )
        # Start watching only after the row exists: a fast crash must find
        # its row, or the restart policy would silently miss it.
        self._start_exit_monitor(name, handle)
        # The relay lives as long as the seat: a separate CLI process can
        # then attach without owning the PTY master (§4.2).
        self._ensure_relay(name)
        self.store.append_event(
            name,
            "seat.started",
            now,
            f"pid={handle.pid} pty={handle.master_path} manifest={sha} key={seat.key_id} "
            f"profile={profile}" + (f" reason={reason}" if reason else ""),
        )
        self._last_activity = now
        return row

    def _revoke_from_seat(self, seat: Any) -> None:
        if seat is not None and getattr(seat, "key_id", None) is not None:
            try:
                self.options.service.close_seat(seat.id, reason="up rollback")
            except Exception:  # noqa: BLE001
                pass

    def _start_exit_monitor(self, name: str, handle: Any) -> None:
        """Watch the child and feed its exit into the restart policy (§7).

        Without this the policy is unreachable: nothing else observes a seat
        process dying. The monitor only acts while its handle is still the
        current one, so an operator ``down`` never looks like a crash.
        """

        process = getattr(handle, "process", None)
        if process is None:
            return

        def watch() -> None:
            try:
                status = process.wait()
            except Exception:  # noqa: BLE001 - a dead child is not an error
                return
            if self.handles.get(name) is not handle:
                return  # downed or replaced; not a crash
            sig = -status if status is not None and status < 0 else None
            code = None if sig is not None else status
            try:
                self.seat_exit(name, code, sig)
            except SupervisorRefused:
                pass

        thread = threading.Thread(target=watch, daemon=True)
        thread.start()
        self.monitors[name] = thread

    def _close_relay(self, name: str) -> None:
        entry = self._relays.pop(name, None)
        if entry is None:
            return
        server, stop, _thread = entry
        stop.set()
        try:
            server.close()
        except OSError:
            pass
        self._relay_path(name).unlink(missing_ok=True)

    def down(self, name: str, *, operator: bool = True) -> SupervisorSeatRow:
        """SIGTERM the process group, 10 s, SIGKILL; revoke; journal (§2)."""

        row = self.store.get_row(name)
        if row is None or row.status not in LIVE_STATUSES | {"parked"}:
            raise SupervisorRefused("seat_not_running", f"seat {name!r} is not up")
        handle = self.handles.pop(name, None)
        self._close_relay(name)
        exit_code: int | None = None
        sig: int | None = None
        if handle is not None:
            exit_code, sig = handle.terminate(10.0)
        else:
            # Degraded: no live handle in this process; the record still closes.
            exit_code = None
            sig = None
        self._revoke(row)
        now = self.options.clock()
        stop_reason = "operator_stop" if operator else "crash"
        if exit_code is None and sig is None and operator:
            sig = int(signal.SIGTERM)
        closed = replace(
            row,
            status="down",
            exit_code=exit_code,
            terminating_signal=sig,
            stopped_at=now,
            no_restart_reason=stop_reason if operator else row.no_restart_reason,
        )
        self.store.save_row(closed)
        self.store.append_event(
            name, "seat.stopped", now, f"exit={exit_code} signal={sig} reason={stop_reason}"
        )
        home = Path(row.seat_home)
        if home.exists():
            shutil.rmtree(home, ignore_errors=True)
        return closed

    def progress(self, name: str) -> dict[str, Any]:
        """SC-T1-08: one seat's progress from its journal+events+mailbox.

        Reads the seat's file journal and event stream and counts
        unconsumed inbox mail; unknown seats refuse seat_not_found.
        A seat with no evidence reports empty slices, never a score.
        """
        from .progress import seat_progress

        row = self.store.get_row(name)
        if row is None:
            raise SupervisorRefused("seat_not_found", f"seat {name!r} is unknown")
        if row.project != self.options.project:
            # SC-T6-05: progress is project-scoped; a foreign row is
            # refused by name, never read across the boundary.
            raise SupervisorRefused(
                "cross_project_access",
                f"seat {name!r} belongs to project {row.project!r}; this "
                f"daemon serves project {self.options.project!r}")
        from .render import Journal

        journal_path = self._journal_dir / f"{row.seat_id}.jsonl"
        records: tuple[dict[str, Any], ...] = ()
        if journal_path.is_file():
            records = Journal(journal_path).records()
        inbox_count: int | None = None
        try:
            from .messaging import FileTransport
            from .project_isolation import project_state_dir

            # SC-T6-05: the scoped mailbox (state/<project>/mailbox),
            # same root _transport writes to — never the shared root.
            transport = FileTransport(
                project_state_dir(self.options.state_dir, self.options.project)
                / "mailbox")
            inbox_count = len(transport.inbox(row.seat_id, consume=False))
        except Exception:  # noqa: BLE001 - mail unreadable means unknown
            inbox_count = None
        return seat_progress(
            row=row.to_dict(),
            journal_records=records,
            events=self.store.events(name),
            inbox_count=inbox_count,
            now=self.options.clock(),
        )

    def preflight(self) -> dict[str, Any]:
        """SC-T1-07: read-only adoptability report for every stored row."""
        rows = preflight_rows(self.store.list_rows(self.options.project))
        summary = {"adoptable": 0, "dead": 0, "pty_missing": 0, "not_live": 0}
        for r in rows:
            if r["verdict"] in summary:
                summary[r["verdict"]] += 1
        return {"rows": rows, "summary": summary}

    def adopt(self, name: str) -> dict[str, Any]:
        """SC-T1-07: adopt one owned live row (refuses foreign/ambiguous).

        Wraps the existing adopt_orphans path for a single named row:
        the row must exist, be live, alive and PTY-bound. Foreign
        sessions (no owning row) and ambiguous requests (several rows
        share the name — impossible in the store keyed by name, so this
        guards the no-name/empty case) refuse with a named reason.
        """
        if not name:
            raise SupervisorRefused("usage", "seat adopt requires a seat name")
        matches = [r for r in self.store.list_rows(self.options.project)
                   if r.name == name]
        if not matches:
            raise SupervisorRefused(
                "adopt_foreign",
                f"session {name!r} has no owning seat row; refusing to adopt "
                "a foreign session",
            )
        if len(matches) > 1:
            raise SupervisorRefused(
                "adopt_ambiguous",
                f"session {name!r} matches {len(matches)} rows; ambiguous",
            )
        row = matches[0]
        report = _preflight_row(row)
        if report["verdict"] != "adoptable":
            raise SupervisorRefused(
                "adopt_not_adoptable",
                f"seat {name!r} is {report['verdict']}: "
                + "; ".join(report["reasons"]),
            )
        before = {e.get("kind") for e in self.store.events(name)}
        self.adopt_orphans()
        after = {e.get("kind") for e in self.store.events(name)}
        return {
            "name": name,
            "verdict": "adoptable",
            "adopted_now": "seat.adopted" in (after - before),
            "row": report,
        }

    def park(self, name: str, *, reason: str = "operator_park") -> SupervisorSeatRow:
        """SC-T4-09: freeze a live seat in place (SIGSTOP the group).

        Same pid/handle/journal/key — unpark resumes with context
        intact. Status ``parked`` is outside LIVE_STATUSES, so the
        seat claims no queue work and no restart policy revives it.
        """
        row = self.store.get_row(name)
        if row is None:
            raise SupervisorRefused("seat_not_found", f"seat {name!r} is unknown")
        if row.status != "up":
            raise SupervisorRefused(
                "park_unsupported",
                f"seat {name!r} status {row.status!r} cannot be parked; "
                "park requires a running seat",
            )
        handle = self.handles.get(name)
        if handle is None or not hasattr(handle, "signal_group"):
            raise SupervisorRefused(
                "park_unsupported",
                f"seat {name!r} has no signalable process group; "
                "provider cannot park by name",
            )
        try:
            handle.signal_group(signal.SIGSTOP)
        except Exception as exc:  # noqa: BLE001 - typed refusal, never a lie
            raise SupervisorRefused(
                "park_unsupported", f"seat {name!r} cannot be parked: {exc}"
            ) from exc
        now = self.options.clock()
        parked = replace(row, status="parked", no_restart_reason=reason)
        self.store.save_row(parked)
        self.store.append_event(name, "seat.parked", now, f"pid={row.pid} reason={reason}")
        return parked

    def unpark(self, name: str) -> SupervisorSeatRow:
        """SC-T4-09: resume a parked seat (SIGCONT); context intact."""
        row = self.store.get_row(name)
        if row is None:
            raise SupervisorRefused("seat_not_found", f"seat {name!r} is unknown")
        if row.status != "parked":
            raise SupervisorRefused(
                "seat_not_parked", f"seat {name!r} is not parked (status {row.status!r})"
            )
        handle = self.handles.get(name)
        if handle is None or not hasattr(handle, "signal_group"):
            raise SupervisorRefused(
                "park_unsupported",
                f"seat {name!r} has no signalable process group; cannot unpark",
            )
        try:
            handle.signal_group(signal.SIGCONT)
        except Exception as exc:  # noqa: BLE001
            raise SupervisorRefused(
                "park_unsupported", f"seat {name!r} cannot be unparked: {exc}"
            ) from exc
        now = self.options.clock()
        resumed = replace(row, status="up", no_restart_reason=None)
        self.store.save_row(resumed)
        self.store.append_event(name, "seat.unparked", now, f"pid={row.pid}")
        return resumed

    def down_all(self) -> int:
        """Stop every seat of the project AND the supervisor (§2, §7)."""

        count = 0
        for row in self.store.list_rows(self.options.project):
            if row.status in LIVE_STATUSES:
                self.down(row.name)
                count += 1
        self.stop("down --all")
        return count

    def seat_exit(
        self, name: str, exit_code: int | None, sig: int | None
    ) -> RestartDecision:
        """Record a seat's own exit and apply the restart policy (§7)."""

        row = self.store.get_row(name)
        if row is None:
            raise SupervisorRefused("seat_not_found", f"seat {name!r} is unknown")
        now = self.options.clock()
        cap = min(self.options.settings.restart_cap, 5)
        stop_reason = row.no_restart_reason
        if stop_reason is None and row.key_id is not None:
            binding = self.options.service.store.get_key_binding(row.key_id)
            if binding is not None and binding.revoked_at is not None:
                stop_reason = "key_revoked"
        decision = decide_restart(row, stop_reason=stop_reason, cap=cap)
        if row.status == "parked":
            decision = RestartDecision("none", 0.0, "operator_park")
        self.handles.pop(name, None)
        self._close_relay(name)
        if decision.action == "restart":
            updated = replace(
                row,
                status="waiting_restart",
                exit_code=exit_code,
                terminating_signal=sig,
                restart_count=row.restart_count + 1,
                cumulative_restarts=row.cumulative_restarts + 1,
            )
            self.store.save_row(updated)
            self.store.append_event(
                name,
                "seat.restarted",
                now,
                f"attempt={updated.restart_count} backoff={decision.delay_s}s",
            )

            def fire() -> None:
                self._restart_now(updated)

            if self.options.scheduler is not None:
                self.options.scheduler(decision.delay_s, fire)
            else:
                timer = threading.Timer(decision.delay_s, fire)
                timer.daemon = True
                timer.start()
                self.timers.append(timer)
        elif decision.action == "manual":
            updated = replace(
                row,
                status="needs_manual_intervention",
                exit_code=exit_code,
                terminating_signal=sig,
            )
            self.store.save_row(updated)
        else:
            updated = replace(
                row,
                status="parked" if row.status == "parked" else "down",
                exit_code=exit_code,
                terminating_signal=sig,
                no_restart_reason=decision.reason,
            )
            self.store.save_row(updated)
        self.store.append_event(
            name,
            "seat.exited",
            now,
            f"exit={exit_code} signal={sig} action={decision.action}",
        )
        self._last_activity = now
        return decision

    def _restart_now(self, row: SupervisorSeatRow) -> None:
        """Fresh key per restart (D-12): revoke old, issue new, respawn."""

        self._revoke(row)
        manifest = self._manifest_for(row)
        if manifest is None:
            self.store.save_row(replace(row, status="needs_manual_intervention"))
            self.store.append_event(
                row.name,
                "seat.restart_refused",
                self.options.clock(),
                "manifest unavailable",
            )
            return
        try:
            # Carry the restart counters across: ``seat_exit`` already
            # incremented them on the dying row; ``up`` starts a fresh row.
            self.store.save_row(replace(row, status="down"))
            self.up(
                name=row.name,
                manifest=manifest,
                virtual_model=row.virtual_model,
                known_models=frozenset(),
                cwd=Path(row.cwd),
                restart_count=row.restart_count,
                cumulative_restarts=row.cumulative_restarts,
            )
        except SupervisorRefused as exc:
            self.store.save_row(replace(row, status="needs_manual_intervention"))
            self.store.append_event(
                row.name, "seat.restart_refused", self.options.clock(), exc.code
            )

    def _manifest_for(self, row: SupervisorSeatRow) -> HarnessManifest | None:
        from .loader import load_registry

        try:
            registry = load_registry(self.options.settings.registry_paths)
            entry = registry.resolve(row.manifest_id)
            return entry.manifest
        except Exception:  # noqa: BLE001
            return None

    def restart(self, name: str) -> SupervisorSeatRow:
        """Operator restart: fresh key; resume rules apply only per §18.8."""

        row = self.store.get_row(name)
        if row is None:
            raise SupervisorRefused("seat_not_found", f"seat {name!r} is unknown")
        # Resume eligibility is judged BEFORE ``down`` revokes the key:
        # a valid key is one of the three resume conditions (§18.8).
        resumed = self.resume_eligible(row)
        if row.status in LIVE_STATUSES:
            self.down(name)
        if resumed:
            self.store.append_event(
                row.name,
                "seat.resumed",
                self.options.clock(),
                "resume.supported with intact journal and valid key",
            )
        else:
            self.store.append_event(
                row.name,
                "seat restarted fresh after crash",
                self.options.clock(),
                row.stopped_at.isoformat() if row.stopped_at else "no timestamp",
            )
        return self.up(
            name=row.name,
            manifest=self._require_manifest(row),
            virtual_model=row.virtual_model,
            known_models=frozenset(),
            # SC-T6-07: a restart is not a fresh seat — the watchdog
            # revival count and the seat's restart policy carry over.
            restart_policy=row.restart_policy,
            watchdog_revivals=row.watchdog_revivals,
            cwd=Path(row.cwd),
            # A fresh (non-resumed) start carries the counter forward and
            # increments it (§18.8: "restart_count +1").
            restart_count=row.restart_count + 1 if not resumed else row.restart_count,
            cumulative_restarts=(
                row.cumulative_restarts + 1 if not resumed else row.cumulative_restarts
            ),
        )

    def _require_manifest(self, row: SupervisorSeatRow) -> HarnessManifest:
        manifest = self._manifest_for(row)
        if manifest is None:
            raise SupervisorRefused(
                "seat_not_found", f"manifest {row.manifest_id!r} is unavailable"
            )
        return manifest

    def resume_eligible(self, row: SupervisorSeatRow) -> bool:
        """Resume only with supported flag AND intact journal AND valid key (§18.8)."""

        manifest = self._manifest_for(row)
        # A manifest declares resume support by declaring a ``resume`` block
        # (RESUME_FIELDS = kind/harness_version/protocols_tested; the
        # validator only allows it on ``tested`` manifests).
        if manifest is None or not manifest.resume:
            return False
        journal = Journal(self._journal_dir / f"{row.seat_id}.jsonl")
        try:
            journal.load()
        except Exception:  # noqa: BLE001 - corrupt journal is not intact
            self.store.append_event(
                row.name, "seat.resume_refused", self.options.clock(), "journal broken"
            )
            return False
        if row.key_id is None:
            self.store.append_event(
                row.name, "seat.resume_refused", self.options.clock(), "key not valid"
            )
            return False
        binding = self.options.service.store.get_key_binding(row.key_id)
        if binding is None or binding.revoked_at is not None:
            self.store.append_event(
                row.name, "seat.resume_refused", self.options.clock(), "key not valid"
            )
            return False
        return True

    def _isolation_evidence(self) -> Any:
        """ADR-005: current host isolation evidence, or None if probing fails."""

        try:
            from .isolation import probe as isolation_probe

            return (
                self.options.isolation_probe()
                if self.options.isolation_probe is not None
                else isolation_probe()
            )
        except Exception:  # noqa: BLE001 - ps must not fail on the probe
            return None

    def ps(self) -> list[dict[str, Any]]:
        from .isolation import isolation_label

        evidence = self._isolation_evidence()
        out: list[dict[str, Any]] = []
        for row in self.store.list_rows(self.options.project):
            state = row.ready_state
            inference: Any = None
            if row.status in LIVE_STATUSES:
                state = ready_state(
                    row.seat_id,
                    self.options.telemetry_store,
                    now=self.options.clock(),
                    process_alive=row.pid is not None and row.name in self.handles,
                    idle_after_seconds=self.options.settings.ready_idle_window_s,
                    blocked_after_refusals=self.options.settings.ready_blocked_refusals,
                )
                inference = infer_state(
                    row.seat_id,
                    self.options.telemetry_store.events_for(row.seat_id),
                    now=self.options.clock(),
                    idle_after_seconds=self.options.settings.ready_idle_window_s,
                    blocked_after_refusals=self.options.settings.ready_blocked_refusals,
                )
            uptime_s: int | None = None
            if row.started_at is not None:
                try:
                    uptime_s = max(
                        0, int((self.options.clock() - row.started_at).total_seconds())
                    )
                except Exception: # noqa: BLE001 - ps must not fail on clock skew
                    uptime_s = None
            out.append(
                {
                    "name": row.name,
                    "state": state,
                    "attention": _attention_for(row, state, inference),
                    "pid": row.pid,
                    "started_at": row.started_at.isoformat()
                    if row.started_at is not None
                    else None,
                    "uptime_s": uptime_s,
                    "virtual_model": row.virtual_model,
                    "manifest_id": row.manifest_id,
                    "role": row.role,
                    "seat_home": row.seat_home,
                    "budget_usd": row.budget_usd,
                    "last_activity": None,
                    "restart_count": row.restart_count,
                    "no_restart_reason": row.no_restart_reason,
                    "exit_code": row.exit_code,
                    "status": row.status,
                    # ADR-005: declared + detected, with the honest label.
                    "isolation_declared": isolation_label(
                        getattr(row, "isolation_declared", "none") or "none"
                    ),
                    "isolation_detected": isolation_label(evidence.level)
                    if evidence is not None
                    else "unknown",
                    "isolation_backend": getattr(row, "isolation_backend", None),
                    "isolation_evidence": list(evidence.evidence)
                    if evidence is not None
                    else [],
                }
            )
        return out

    def logs(self, name: str, *, tail: int | None = None) -> str:
        row = self.store.get_row(name)
        if row is None:
            raise SupervisorRefused("seat_not_found", f"seat {name!r} is unknown")
        handle = self.handles.get(name)
        text = handle.output() if handle is not None else ""
        if not text:
            log_path = Path(row.seat_home) / "pty.log"
            if log_path.exists():
                text = redact_capture(
                    log_path.read_text(encoding="utf-8", errors="replace"),
                    self.options.canaries,
                )
        if tail is not None:
            lines = text.splitlines()
            text = "\n".join(lines[-tail:])
        return text

    def _relay_path(self, name: str) -> Path:
        """A short, stable socket path: AF_UNIX caps paths at ~104 bytes."""

        digest = hashlib.sha256(
            f"{self.options.project}\0{name}".encode()
        ).hexdigest()[:16]
        return Path(tempfile.gettempdir()) / f"sabiroute-attach-{digest}.sock"

    def _ensure_relay(self, name: str) -> Path | None:
        """Start (once) the socket relay bridging the seat PTY (§4.2).

        The supervisor owns the PTY master, so a human terminal cannot open
        it directly. The relay accepts one client at a time on a 0600 unix
        socket: client bytes go to the master, and the mirror thread fans
        PTY output out to every attached client.
        """

        handle = self.handles.get(name)
        master_fd = getattr(handle, "master_fd", None)
        if handle is None or master_fd is None:
            return None
        path = self._relay_path(name)
        if name in self._relays:
            return path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.unlink(missing_ok=True)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(path))
        os.chmod(path, 0o600)
        server.listen(1)
        stop = threading.Event()

        def serve() -> None:
            while not stop.is_set():
                try:
                    conn, _ = server.accept()
                except OSError:
                    break
                handle.subscribe(conn)
                try:
                    while not stop.is_set():
                        data = conn.recv(4096)
                        if not data:
                            break
                        os.write(master_fd, data)
                except OSError:
                    pass
                finally:
                    handle.unsubscribe(conn)
                    try:
                        conn.close()
                    except OSError:
                        pass

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        self._relays[name] = (server, stop, thread)
        return path

    def _bridge_command(self, name: str) -> list[str]:
        """The pane command that connects a terminal to the relay (§4.2)."""

        return [
            sys.executable,
            "-m",
            "sabiroute.seat_supervisor_cli",
            "attach",
            name,
            "--bridge",
        ]

    def attach(self, name: str, *, tmux_available: bool | None = None) -> dict[str, Any]:
        """Attach a human terminal (§4.2): tmux session, or degraded foreground."""

        row = self.store.get_row(name)
        if row is None or row.status not in LIVE_STATUSES:
            raise SupervisorRefused("seat_not_running", f"seat {name!r} is not up")
        if tmux_available is None:
            tmux_available = shutil.which("tmux") is not None
        relay_path = self._relay_path(name)
        relay = relay_path if relay_path.exists() else None
        session = f"sabiroute-{self.options.project}-{name}"
        if tmux_available:
            runner = self.options.tmux_runner or subprocess.run
            try:
                runner(
                    [
                        "tmux",
                        "new-session",
                        "-d",
                        "-s",
                        session,
                        *self._bridge_command(name),
                    ]
                )
            except (OSError, subprocess.CalledProcessError):
                tmux_available = False
            else:
                updated = replace(row, attach_tmux_session=session)
                self.store.save_row(updated)
                return {
                    "mode": "tmux",
                    "session": session,
                    "relay": str(relay) if relay is not None else None,
                    "detail": f"tmux attach -t {session}; detach with Ctrl-b d",
                }
        return {
            "mode": "foreground",
            "session": None,
            "relay": str(relay) if relay is not None else None,
            "detail": "[degraded attach: no tmux; detach with Ctrl-]",
        }


__all__ = [
    "DaemonOptions",
    "DEGRADED_PREFIX",
    "EXIT_DEGRADED",
    "EXIT_INTERNAL",
    "EXIT_OK",
    "EXIT_REFUSED",
    "FakeSpawnHandle",
    "IDLE_EXIT_SECONDS",
    "LockInfo",
    "PruneReport",
    "PtySpawner",
    "QuarantineEntry",
    "QuarantineStore",
    "RESTART_BACKOFFS_S",
    "RestartDecision",
    "ScriptedSpawner",
    "SupervisorDaemon",
    "SupervisorRefused",
    "SupervisorSeatRow",
    "SupervisorStore",
    "UndoOutcome",
    "acquire_lock",
    "decide_restart",
    "prune_journals",
    "ready_state",
    "preflight_rows",
    "discover_sessions",
    "verdict_for_session",
    "redact_capture",
    "release_lock",
    "resolve_permission",
    "socket_probes",
    "undo_path",
    "wait_for_ready",
]
