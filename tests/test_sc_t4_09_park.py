"""SC-T4-09: park/unpark — freeze an idle seat, resume with context.

Proof bar: a parked stub seat resumes with the same pid/handle (context
intact, journal/key untouched); an unsupported provider (no signalable
handle, or a seat that is not up) refuses park by name; a parked seat
is outside LIVE_STATUSES so it claims no queue work and no restart
policy revives it.
"""

from __future__ import annotations

import signal
from pathlib import Path

import pytest
from fs008_support import make_harness, up_default

from sabiroute.harness.supervisor import (
    LIVE_STATUSES,
    SupervisorRefused,
)


def test_park_freezes_and_unpark_resumes_same_seat(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    row = up_default(h, "dev")
    assert row.status == "up"
    handle = h.spawner.handles[-1]

    parked = h.daemon.park("dev")
    assert parked.status == "parked"
    assert parked.pid == row.pid  # same process: context intact
    assert parked.seat_id == row.seat_id
    assert parked.key_id == row.key_id  # key NOT revoked (unlike down)
    assert signal.SIGSTOP in handle.signals
    assert handle.terminated is False
    # Parked claims no work: outside the live set restart policy reads.
    assert "parked" not in LIVE_STATUSES
    assert "parked" not in {r.status for r in h.daemon.store.list_rows()
                            if r.status in LIVE_STATUSES}

    events = [e["kind"] for e in h.daemon.store.events("dev")]
    assert "seat.parked" in events

    resumed = h.daemon.unpark("dev")
    assert resumed.status == "up"
    assert resumed.pid == row.pid
    assert resumed.no_restart_reason is None
    assert signal.SIGCONT in handle.signals
    events = [e["kind"] for e in h.daemon.store.events("dev")]
    assert "seat.unparked" in events


def test_park_unsupported_provider_refuses_by_name(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    # Provider whose handle cannot be signaled: drop the live handle.
    h.daemon.handles.pop("dev", None)
    with pytest.raises(SupervisorRefused) as excinfo:
        h.daemon.park("dev")
    assert excinfo.value.code == "park_unsupported"
    assert "dev" in excinfo.value.message


def test_park_non_up_seat_refuses(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    h.daemon.down("dev")
    with pytest.raises(SupervisorRefused) as excinfo:
        h.daemon.park("dev")
    assert excinfo.value.code == "park_unsupported"


def test_unpark_unparked_seat_refuses(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    with pytest.raises(SupervisorRefused) as excinfo:
        h.daemon.unpark("dev")
    assert excinfo.value.code == "seat_not_parked"


def test_park_unknown_seat_refuses(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    with pytest.raises(SupervisorRefused) as excinfo:
        h.daemon.park("ghost")
    assert excinfo.value.code == "seat_not_found"
    with pytest.raises(SupervisorRefused) as excinfo:
        h.daemon.unpark("ghost")
    assert excinfo.value.code == "seat_not_found"


def test_down_still_stops_a_parked_seat(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    h.daemon.park("dev")
    closed = h.daemon.down("dev")
    assert closed.status == "down"
    assert h.spawner.handles[-1].terminated is True


def test_parked_seat_not_restart_revived(tmp_path: Path) -> None:
    """A parked seat's exit watch must not look like a crash restart."""
    h = make_harness(tmp_path)
    up_default(h, "dev")
    h.daemon.park("dev")
    decision = h.daemon.seat_exit("dev", 1, None)
    row = h.daemon.store.get_row("dev")
    assert row is not None
    assert row.no_restart_reason == "operator_park"
    assert decision.action == "none"
    assert decision.reason == "operator_park"
    assert row.status == "parked"  # never waiting_restart
