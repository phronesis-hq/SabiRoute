"""SC-T8-05: intelligent harness/model matching (seat layer).

Proof bar: hard requirements eliminate named seats and never rank
them in; the winner is deterministic (score, then seat name); no
eligible seat refuses ``no_eligible_seat`` naming every
elimination; unknown budget headroom eliminates rather than
assuming eligibility; the CLI matches over an offers file and
over the live roster shape without assigning anything.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fs008_support import make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.harness.matching import (
    MatchingRefused,
    SeatOffer,
    WorkRequirements,
    explain_match,
    plan_match,
)
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

REQ = WorkRequirements(
    required_capabilities=("tools", "code"),
    required_harness="claude",
    min_permission="write",
    budget_usd=5.0,
)

def _offers() -> list[SeatOffer]:
    return [
        SeatOffer(seat="qa", harness="claude",
                  capabilities=("tools", "code"),
                  permission="write", budget_remaining_usd=9.0, load=2),
        SeatOffer(seat="dev", harness="claude",
                  capabilities=("tools", "code", "web"),
                  permission="exec", budget_remaining_usd=20.0, load=0),
        SeatOffer(seat="docs", harness="codex",
                  capabilities=("tools", "code"),
                  permission="write", budget_remaining_usd=9.0),
        SeatOffer(seat="tiny", harness="claude",
                  capabilities=("tools",),
                  permission="write", budget_remaining_usd=9.0),
    ]

# --- core ---------------------------------------------------------------------

def test_hard_requirements_eliminate_never_rank_in() -> None:
    decision = plan_match(_offers(), REQ)
    # dev: 2 hits (200) - 5 slack (exec vs write) + 15 headroom - 0 load
    # qa:  2 hits (200) - 0 slack + 4 headroom - 2 load
    assert decision.seat == "dev"
    eliminated = {r["seat"] for r in decision.as_dict()["eliminated"]}
    assert eliminated == {"docs", "tiny"}
    docs = next(r for r in decision.rows if r.seat == "docs")
    assert any("harness" in reason for reason in docs.reasons)
    tiny = next(r for r in decision.rows if r.seat == "tiny")
    assert any("missing capabilities" in reason for reason in tiny.reasons)

def test_no_eligible_seat_refuses_naming_eliminations() -> None:
    req = WorkRequirements(required_capabilities=("quantum",))
    with pytest.raises(MatchingRefused) as exc:
        plan_match(_offers(), req)
    assert exc.value.code == "no_eligible_seat"
    assert "qa" in exc.value.reason and "quantum" in exc.value.reason

def test_unknown_budget_headroom_eliminates() -> None:
    offer = SeatOffer(seat="mystery", harness="claude",
                      capabilities=("tools", "code"), permission="write",
                      budget_remaining_usd=None)
    row = explain_match(offer, REQ)
    assert not row.eligible
    assert any("unknown" in r for r in row.reasons)

def test_tie_breaks_on_seat_name_deterministically() -> None:
    offers = [
        SeatOffer(seat="zeta", harness="claude",
                  capabilities=("tools", "code"), permission="write",
                  budget_remaining_usd=9.0),
        SeatOffer(seat="alpha", harness="claude",
                  capabilities=("tools", "code"), permission="write",
                  budget_remaining_usd=9.0),
    ]
    assert plan_match(offers, REQ).seat == "alpha"
    assert plan_match(list(reversed(offers)), REQ).seat == "alpha"

def test_bad_permission_vocabulary_refuses() -> None:
    with pytest.raises(MatchingRefused) as exc:
        plan_match(_offers(), WorkRequirements(min_permission="root"))
    assert exc.value.code == "usage"

# --- CLI ----------------------------------------------------------------------

def _cli(h, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon)

def _run(h, tmp_path: Path, argv: list[str]) -> tuple[int, dict, list[str]]:
    lines: list[str] = []
    code = run_supervisor_verb(argv, _cli(h, tmp_path, lines))
    payload = json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {}
    return code, payload, lines

def _write_offers(tmp_path: Path) -> Path:
    path = tmp_path / "offers.json"
    path.write_text(json.dumps([o.as_dict() for o in _offers()]),
                    encoding="utf-8")
    return path

def test_cli_match_over_offers_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    offers = _write_offers(tmp_path)
    code, payload, _lines = _run(h, tmp_path, [
        "match", "--need", "tools", "--need", "code",
        "--harness", "claude", "--permission", "write",
        "--budget-usd", "5", "--offer", str(offers), "--json"])
    assert code == 0, payload
    assert payload["seat"] == "dev"
    assert {r["seat"] for r in payload["eliminated"]} == {"docs", "tiny"}

def test_cli_no_eligible_refuses_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    offers = _write_offers(tmp_path)
    code, _payload, lines = _run(h, tmp_path, [
        "match", "--need", "quantum", "--offer", str(offers)])
    assert code == 2
    assert lines[-1].startswith("no_eligible_seat:")
    assert "quantum" in lines[-1]
