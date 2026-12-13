"""SC-T6-07: watchdog + heartbeat supervisor.

Proof bar: a killed seat is revived exactly once; a second kill
quarantines it (needs_manual_intervention) instead of reviving
again; owner-stopped and parked seats are never revived; policy
``none``/``manual`` seats always skip; a seat with no heartbeat
evidence is reported ``ok``/``skip`` honestly, never revived on
absent evidence. All on the injected harness fakes.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fs008_support import Harness, make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.harness.watchdog import (
    heartbeat_age_s,
    plan_watchdog,
)
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def _row(name: str, **overrides: object) -> dict:
    row: dict = {
        "name": name,
        "status": "up",
        "restart_policy": "on-failure",
        "watchdog_revivals": 0,
        "no_restart_reason": None,
    }
    row.update(overrides)
    return row


# --- core --------------------------------------------------------------------


def test_ok_and_stale_missed() -> None:
    rows = [
        _row("fresh", last_heartbeat_at=(NOW - timedelta(seconds=60)).isoformat()),
        _row("stale", last_heartbeat_at=(NOW - timedelta(seconds=3600)).isoformat()),
        _row("silent"),  # no evidence at all
    ]
    verdicts = {v["seat"]: v for v in plan_watchdog(rows, now=NOW)}
    assert verdicts["fresh"]["action"] == "ok"
    assert verdicts["stale"]["action"] == "missed"
    assert verdicts["stale"]["heartbeat_age_s"] == pytest.approx(3600, abs=2)
    assert verdicts["silent"]["action"] == "ok"
    assert verdicts["silent"]["heartbeat_age_s"] is None


def test_dead_revives_once_then_quarantines() -> None:
    dead = _row("dev", status="down")
    v = plan_watchdog([dead], now=NOW)[0]
    assert v["action"] == "revive" and v["revivals"] == 0
    dead2 = _row("dev", status="down", watchdog_revivals=1)
    v2 = plan_watchdog([dead2], now=NOW)[0]
    assert v2["action"] == "quarantine"
    assert "exhausted" in v2["reason"]


def test_owner_stopped_and_parked_never_revived() -> None:
    rows = [
        _row("owned", status="down", no_restart_reason="operator_stop"),
        _row("parked", status="parked"),
        _row("polnone", status="down", restart_policy="none"),
        _row("polman", status="down", restart_policy="manual"),
    ]
    verdicts = {v["seat"]: v["action"] for v in plan_watchdog(rows, now=NOW)}
    assert set(verdicts.values()) == {"skip"}


def test_heartbeat_age_sources() -> None:
    row = _row("dev", last_heartbeat_at=(NOW - timedelta(minutes=5)).isoformat())
    assert heartbeat_age_s(row, None, now=NOW) == pytest.approx(300, abs=2)
    # explicit map wins over the row stamp
    beats = {"dev": (NOW - timedelta(minutes=1)).isoformat()}
    assert heartbeat_age_s(row, beats, now=NOW) == pytest.approx(60, abs=2)
    assert heartbeat_age_s(_row("ghost"), None, now=NOW) is None


# --- CLI ---------------------------------------------------------------------


def _cli(h: Harness, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )


def _up_on_failure(h: Harness, name: str) -> None:
    up_default(h, name=name, restart_policy="on-failure")


def test_killed_seat_revived_once_then_quarantined(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    _up_on_failure(h, "dev")
    # simulate an external kill: row down, policy allows revive
    from dataclasses import replace

    row = h.daemon.store.get_row("dev")
    h.daemon.store.save_row(replace(row, status="down"))

    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(["watchdog", "check", "--json"], cli) == 0
    verdicts = json.loads(lines[-1])["verdicts"]
    assert verdicts[0]["action"] == "revive"

    lines.clear()
    assert run_supervisor_verb(["watchdog", "tick", "--json"], cli) == 0
    payload = json.loads(lines[-1])
    assert [a["seat"] for a in payload["acted"]] == ["dev"]
    after = h.daemon.store.get_row("dev")
    assert after.watchdog_revivals == 1
    assert after.status == "up"
    kinds = [e["kind"] for e in h.daemon.store._read()["events"]]
    assert "seat.watchdog_revived" in kinds

    # second kill: quarantine, never a second revive
    h.daemon.store.save_row(replace(after, status="down"))
    lines.clear()
    assert run_supervisor_verb(["watchdog", "tick", "--json"], cli) == 0
    payload = json.loads(lines[-1])
    assert payload["acted"][0]["action"] == "quarantine"
    final = h.daemon.store.get_row("dev")
    assert final.status == "needs_manual_intervention"
    assert final.no_restart_reason == "watchdog_quarantine"
    assert final.watchdog_revivals == 1
    kinds = [e["kind"] for e in h.daemon.store._read()["events"]]
    assert "seat.watchdog_quarantined" in kinds


def test_owner_stopped_never_revived_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    _up_on_failure(h, "dev")
    h.daemon.down("dev")  # operator stop
    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(["watchdog", "tick", "--json"], cli) == 0
    payload = json.loads(lines[-1])
    assert payload["acted"] == []
    row = h.daemon.store.get_row("dev")
    assert row.status in ("down", "stopped")
    assert row.watchdog_revivals == 0


def test_heartbeat_stamps_and_refreshes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    _up_on_failure(h, "dev")
    lines: list[str] = []
    cli = _cli(h, tmp_path, lines)
    assert run_supervisor_verb(
        ["watchdog", "heartbeat", "dev", "--json"], cli
    ) == 0
    payload = json.loads(lines[-1])
    assert payload["seat"] == "dev" and payload["last_heartbeat_at"]
    row = h.daemon.store.get_row("dev")
    assert row.last_heartbeat_at is not None
    # round-trips through the store as a datetime
    assert isinstance(row.last_heartbeat_at, datetime)
    lines.clear()
    assert run_supervisor_verb(["watchdog", "check", "--json"], cli) == 0
    verdict = json.loads(lines[-1])["verdicts"][0]
    assert verdict["action"] == "ok"
    assert verdict["heartbeat_age_s"] is not None
    assert verdict["heartbeat_age_s"] < 60
    # unknown seat refused by name
    lines.clear()
    assert run_supervisor_verb(["watchdog", "heartbeat", "ghost"], cli) == 2
    assert lines[-1].startswith("seat_not_found:")
