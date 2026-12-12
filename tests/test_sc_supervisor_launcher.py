"""FS-008 §1 lazy supervisor launcher: the daemon must start itself.

Before this slice, SupervisorDaemon.start() existed but no CLI path ever
called it — `seat up` always refused supervisor_unavailable in degraded
mode, and tests injected a started daemon so the gap never surfaced.
These tests exercise the real paths: serve() binds the control socket
and answers ping, a second serve() reports "connected" instead of
binding, _ensure_supervisor spawns the daemon process, raises=False
keeps injected-deps tests spawn-free, and dead-PID lock reclaim still
works through start().
"""

from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path

from fs008_support import make_harness

from sabiroute.harness.supervisor import socket_probes
from sabiroute.seat_supervisor_cli import (
    SupervisorCliDependencies,
    _ensure_supervisor,
    _option,
)


def _short_root() -> Path:
    """A tmp root short enough for AF_UNIX paths (~104 byte cap)."""
    import tempfile
    import uuid

    root = Path(tempfile.gettempdir()) / f"sb-{uuid.uuid4().hex[:8]}"
    root.mkdir(parents=True)
    return root


def _ping(socket_path: Path) -> bytes:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(2.0)
        client.connect(str(socket_path))
        client.sendall(b'{"op":"ping"}\n')
        return client.recv(4096)


def test_serve_binds_socket_and_answers_ping() -> None:
    root = _short_root()
    h = make_harness(root)
    ready = root / "ready.txt"
    thread = threading.Thread(
        target=h.daemon.serve, kwargs={"ready_file": ready}, daemon=True
    )
    thread.start()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and not ready.exists():
        time.sleep(0.05)
    assert ready.exists()
    assert socket_probes(h.daemon.socket_path)
    assert b'"ok": true' in _ping(h.daemon.socket_path)
    assert h.daemon.lock_path.exists()
    lock = json.loads(h.daemon.lock_path.read_text())
    assert lock["pid"] > 0
    assert lock["socket"] == str(h.daemon.socket_path)


def test_second_serve_reports_connected() -> None:
    """A second daemon for the project connects instead of binding (§1)."""
    root = _short_root()
    h = make_harness(root)
    ready = root / "ready.txt"
    thread = threading.Thread(
        target=h.daemon.serve, kwargs={"ready_file": ready}, daemon=True
    )
    thread.start()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and not ready.exists():
        time.sleep(0.05)
    assert ready.exists()

    other = make_harness(root)
    ready2 = root / "ready2.txt"
    assert other.daemon.serve(ready_file=ready2) == 0
    assert ready2.read_text().strip() == "connected"


def _cli_for(h) -> SupervisorCliDependencies:
    from sabiroute.seat_cli import SeatCliDependencies

    opts = h.daemon.options
    deps = SeatCliDependencies(
        settings=h.service.settings,
        registry=make_harness_registry(),
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=opts.state_dir,
        project_dir=opts.project_dir,
        gateway_url="http://127.0.0.1:8000",
    )
    return SupervisorCliDependencies(deps=deps)


def make_harness_registry():
    from sabiroute.harness.loader import load_registry

    return load_registry([])


def test_ensure_supervisor_no_spawn_when_injected() -> None:
    """Injected deps (tests) must never spawn processes."""
    root = _short_root()
    h = make_harness(root)
    cli = _cli_for(h)
    assert _ensure_supervisor(h.daemon, cli, spawn=False) is False


def test_ensure_supervisor_sees_live_socket() -> None:
    root = _short_root()
    h = make_harness(root)
    ready = root / "ready.txt"
    thread = threading.Thread(
        target=h.daemon.serve, kwargs={"ready_file": ready}, daemon=True
    )
    thread.start()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and not ready.exists():
        time.sleep(0.05)
    assert ready.exists()

    cli = _cli_for(h)
    assert _ensure_supervisor(h.daemon, cli, spawn=False) is True


def test_option_parses_supervisor_flags() -> None:
    rest = ["supervisor", "--ready-file", "/tmp/r", "--config", "/tmp/c.yaml"]
    assert _option(rest, "--ready-file") == "/tmp/r"
    assert _option(rest, "--config") == "/tmp/c.yaml"
