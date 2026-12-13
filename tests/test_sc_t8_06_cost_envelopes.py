"""SC-T8-06 (enforcement slice): task-level cost envelopes + budget breaker.

Proof bar: a positive estimate stamps an envelope; spend evidence
judges it ok/warn/trip; no evidence is ``unknown`` (never ok, never
trip); tick parks a tripped seat and ledgers the trip; an envelope
without an estimate refuses fail-closed.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fs008_support import Harness, make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.harness.cost_envelopes import (
    EnvelopeRefused,
    judge_envelope,
    plan_breaker,
    plan_envelope,
)
from sabiroute.seat_cli import UsageSample
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

# --- core ---------------------------------------------------------------------

def test_envelope_stamps_estimate_cap_and_reserve() -> None:
    env = plan_envelope(
        mission_id="m1", task_id="t1", seat="dev",
        estimate_usd="2.50", now=NOW)
    assert env.estimate_micro_usd == 2_500_000
    assert env.cap_micro_usd == 2_500_000  # cap defaults to estimate
    assert env.reserve_micro_usd == 2_500_000
    assert env.envelope_id == "env:m1/t1"

def test_envelope_refuses_without_estimate_fail_closed() -> None:
    for bad in (None, "", "0", "-1"):
        with pytest.raises(EnvelopeRefused) as refused:
            plan_envelope(
                mission_id="m1", task_id="t1", seat="dev",
                estimate_usd=bad, now=NOW)
        assert refused.value.code == "usage"

def test_judge_verdicts_and_unknown_evidence() -> None:
    env = plan_envelope(
        mission_id="m1", task_id="t1", seat="dev",
        estimate_usd="1.00", cap_usd="1.00", now=NOW)
    assert judge_envelope(env, spend_micro_usd=100).verdict == "ok"
    assert judge_envelope(env, spend_micro_usd=800_000).verdict == "warn"
    tripped = judge_envelope(env, spend_micro_usd=1_000_000)
    assert tripped.verdict == "trip"
    unknown = judge_envelope(env, spend_micro_usd=None)
    assert unknown.verdict == "unknown"
    assert unknown.spend_micro_usd is None

def test_plan_breaker_only_judges_open_envelopes() -> None:
    env = plan_envelope(
        mission_id="m1", task_id="t1", seat="dev",
        estimate_usd="1.00", now=NOW)
    closed = plan_envelope(
        mission_id="m1", task_id="t2", seat="dev",
        estimate_usd="1.00", now=NOW)
    closed_rows = closed.as_dict() | {"status": "closed"}
    from sabiroute.harness.cost_envelopes import CostEnvelope

    verdicts = plan_breaker(
        [env, CostEnvelope.from_dict(closed_rows)],
        spend_by_seat={"dev": 2_000_000})
    assert [v.envelope_id for v in verdicts] == [env.envelope_id]
    assert verdicts[0].verdict == "trip"

# --- CLI ----------------------------------------------------------------------

def _cli(h: Harness, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon)

def _run(h: Harness, tmp_path: Path, argv: list[str]) -> tuple[int, dict, list[str]]:
    lines: list[str] = []
    code = run_supervisor_verb(argv, _cli(h, tmp_path, lines))
    payload = json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {}
    return code, payload, lines

def _telemetry(h: Harness) -> object:
    from sabiroute.seat_cli import JsonlTelemetryStore

    return JsonlTelemetryStore(h.daemon.options.state_dir / "telemetry")

def test_envelope_check_unknown_without_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    code, env_row, _lines = _run(h, tmp_path, [
        "budget", "envelope", "m1", "t1", "--seat", "dev",
        "--estimate", "1.00", "--json"])
    assert code == 0, env_row
    assert env_row["cap_micro_usd"] == 1_000_000

    code, payload, _lines = _run(h, tmp_path, ["budget", "check", "--json"])
    assert code == 0
    assert payload["verdicts"][0]["verdict"] == "unknown"

    with h.daemon.store.transaction() as payload_store:
        kinds = [e["kind"] for e in payload_store.get("mission_events") or []]
    assert "budget.envelope" in kinds

def test_tick_trips_and_parks_over_cap_seat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    row = up_default(h, name="dev")
    store = _telemetry(h)
    store.record_sample(UsageSample(
        seat_id=row.seat_id, request_id="r1", at=NOW,
        prompt_tokens=10, completion_tokens=5,
        cost_source="estimate", cost_usd=Decimal("1.50")))

    code, _env_row, _lines = _run(h, tmp_path, [
        "budget", "envelope", "m1", "t1", "--seat", "dev",
        "--estimate", "1.00", "--json"])
    assert code == 0

    code, payload, _lines = _run(h, tmp_path, ["budget", "tick", "--json"])
    assert code == 0, payload
    assert payload["verdicts"][0]["verdict"] == "trip"
    assert payload["verdicts"][0]["spend_micro_usd"] == 1_500_000
    assert len(payload["acted"]) == 1

    parked = h.daemon.store.get_row("dev")
    assert parked is not None
    assert parked.status == "parked"

    with h.daemon.store.transaction() as payload_store:
        kinds = [e["kind"] for e in payload_store.get("mission_events") or []]
    assert "budget.tripped" in kinds

def test_envelope_without_estimate_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    code, _payload, lines = _run(h, tmp_path, [
        "budget", "envelope", "m1", "t1", "--seat", "dev", "--estimate", "0"])
    assert code == 64  # EXIT_USAGE
    assert lines[-1].startswith("usage:")

# --- reservation accounting (second half) -------------------------------------

from sabiroute.harness.cost_envelopes import (  # noqa: E402
    plan_draw,
    plan_hold,
    plan_release,
    plan_settle,
    reservation_account,
)


def _env(**kw) -> object:
    base = dict(mission_id="m1", task_id="t1", seat="dev",
                estimate_usd="10.00", reserve_usd="4.00", now=NOW)
    base.update(kw)
    return plan_envelope(**base)

def test_hold_draw_release_accounting_invariants() -> None:
    env = _env()
    held = plan_hold(env, amount_usd="1.50")
    assert held.held_micro_usd == 1_500_000
    assert held.available_micro_usd() == 2_500_000
    assert held.status == "held"
    drawn = plan_draw(held, amount_usd="0.50")
    assert drawn.drawn_micro_usd == 500_000
    assert drawn.held_micro_usd == 1_000_000
    assert drawn.available_micro_usd() == 2_500_000
    released = plan_release(drawn, amount_usd="1.00")
    assert released.held_micro_usd == 0
    assert released.status == "open"
    assert released.available_micro_usd() == 3_500_000

def test_hold_beyond_reserve_refuses() -> None:
    env = _env()
    with pytest.raises(EnvelopeRefused) as refused:
        plan_hold(env, amount_usd="4.01")
    assert refused.value.code == "insufficient_reserve"

def test_draw_and_release_beyond_hold_refuse() -> None:
    env = _env()
    with pytest.raises(EnvelopeRefused) as draw_refused:
        plan_draw(env, amount_usd="0.01")
    assert draw_refused.value.code == "draw_exceeds_hold"
    held = plan_hold(env, amount_usd="1.00")
    with pytest.raises(EnvelopeRefused) as rel_refused:
        plan_release(held, amount_usd="1.01")
    assert rel_refused.value.code == "release_exceeds_hold"

def test_settle_is_terminal_and_zeroes_hold() -> None:
    env = _env()
    held = plan_hold(env, amount_usd="1.00")
    drawn = plan_draw(held, amount_usd="0.25")
    settled = plan_settle(drawn)
    assert settled.status == "settled"
    assert settled.held_micro_usd == 0
    assert settled.drawn_micro_usd == 250_000
    with pytest.raises(EnvelopeRefused) as refused:
        plan_hold(settled, amount_usd="0.01")
    assert refused.value.code == "envelope_settled"

def test_reservation_account_rollup() -> None:
    env = _env()
    held = plan_hold(env, amount_usd="1.00")
    other = plan_envelope(mission_id="m1", task_id="t2", seat="dev",
                          estimate_usd="2.00", reserve_usd="2.00", now=NOW)
    account = reservation_account([held, other])
    assert account["reserve_micro_usd"] == 6_000_000
    assert account["held_micro_usd"] == 1_000_000
    assert account["available_micro_usd"] == 5_000_000
    settled = plan_settle(other)
    account2 = reservation_account([held, settled])
    assert account2["settled_envelopes"] == 1
    assert account2["reserve_micro_usd"] == 4_000_000

def test_cli_hold_draw_release_settle_flow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    code, env_row, _lines = _run(h, tmp_path, [
        "budget", "envelope", "m1", "t1", "--seat", "dev",
        "--estimate", "10.00", "--reserve", "4.00", "--json"])
    assert code == 0, env_row
    assert env_row["held_micro_usd"] == 0
    assert env_row["available_micro_usd"] == 4_000_000

    code, held, _lines = _run(h, tmp_path, [
        "budget", "hold", "m1", "t1", "--amount", "1.50", "--json"])
    assert code == 0, held
    assert held["held_micro_usd"] == 1_500_000

    code, _row, lines = _run(h, tmp_path, [
        "budget", "hold", "m1", "t1", "--amount", "3.00"])
    assert code == 2
    assert lines[-1].startswith("insufficient_reserve:")

    code, drawn, _lines = _run(h, tmp_path, [
        "budget", "draw", "m1", "t1", "--amount", "0.50", "--json"])
    assert code == 0, drawn
    assert drawn["drawn_micro_usd"] == 500_000

    code, settled, _lines = _run(h, tmp_path, [
        "budget", "settle", "m1", "t1", "--json"])
    assert code == 0, settled
    assert settled["status"] == "settled"
    assert settled["held_micro_usd"] == 0

    code, _row, lines = _run(h, tmp_path, [
        "budget", "hold", "m1", "t1", "--amount", "0.01"])
    assert code == 2
    assert lines[-1].startswith("envelope_settled:")

    code, account, _lines = _run(h, tmp_path, ["budget", "account", "--json"])
    assert code == 0, account
    assert account["settled_envelopes"] == 1
    assert account["settled_drawn_micro_usd"] == 500_000

    with h.daemon.store.transaction() as payload_store:
        kinds = [e["kind"] for e in payload_store.get("mission_events") or []]
    assert "budget.hold" in kinds and "budget.settle" in kinds
