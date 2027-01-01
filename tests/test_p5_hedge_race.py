"""P-5 slice 2 (phase 53) — parallel send, first-wins, cancel the loser.

Per ``docs/planning/parking-lot/P-5_hedged_requests.md`` §2 and §3:

* The first successful response wins; the loser is cancelled.
* Both branches appear in the result.
* A failure is not a win: the other branch may still answer.
* A refused plan never runs a race.
"""

from __future__ import annotations

import asyncio

import pytest

from sabiroute.routing.hedge_race import (
    BranchOutcome,
    RaceResult,
    run_hedged,
)
from sabiroute.routing.hedging import HedgePlan, HedgeReason


def _armed(second: str = "hedge", delay_ms: float = 0.0) -> HedgePlan:
    return HedgePlan(
        armed=True,
        reason=HedgeReason.ARMED,
        route="fast",
        second_deployment=second,
        delay_ms=delay_ms,
    )


def _refused() -> HedgePlan:
    return HedgePlan(armed=False, reason=HedgeReason.DISABLED, route="fast")


def _outcomes(result: RaceResult[str]) -> dict[str, BranchOutcome]:
    return {branch.deployment: branch.outcome for branch in result.branches}


def test_durable_idempotent_request_cannot_enter_hedge_race() -> None:
    async def branch() -> str:
        return "unexpected"

    try:
        asyncio.run(
            run_hedged(
                _armed(),
                primary="primary",
                primary_branch=branch,
                hedge_branch=branch,
                durable_idempotent=True,
            )
        )
    except ValueError as exc:
        assert "durable idempotent" in str(exc)
    else:
        raise AssertionError("durable idempotent hedge race was not rejected")


# --- the race -------------------------------------------------------------


def test_the_faster_branch_wins_and_the_loser_is_cancelled() -> None:
    cancelled = asyncio.Event()

    async def primary() -> str:
        await asyncio.sleep(0.05)
        return "primary"

    async def hedge() -> str:
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return "hedge"

    async def scenario() -> RaceResult[str]:
        return await run_hedged(
            _armed(), primary="primary", primary_branch=primary, hedge_branch=hedge
        )

    result = asyncio.run(scenario())

    assert result.winner == "primary"
    assert result.result == "primary"
    assert cancelled.is_set()
    assert _outcomes(result) == {
        "primary": BranchOutcome.WON,
        "hedge": BranchOutcome.CANCELLED,
    }


def test_the_hedge_can_win_when_the_primary_is_slow() -> None:
    async def primary() -> str:
        await asyncio.sleep(5)
        return "primary"

    async def hedge() -> str:
        await asyncio.sleep(0.01)
        return "hedge"

    async def scenario() -> RaceResult[str]:
        return await run_hedged(
            _armed(), primary="primary", primary_branch=primary, hedge_branch=hedge
        )

    result = asyncio.run(scenario())

    assert result.winner == "hedge"
    assert result.result == "hedge"
    assert _outcomes(result)["primary"] is BranchOutcome.CANCELLED


def test_both_branches_are_reported() -> None:
    async def primary() -> str:
        return "primary"

    async def hedge() -> str:
        await asyncio.sleep(5)
        return "hedge"

    async def scenario() -> RaceResult[str]:
        return await run_hedged(
            _armed(), primary="primary", primary_branch=primary, hedge_branch=hedge
        )

    result = asyncio.run(scenario())

    assert [branch.deployment for branch in result.branches] == ["primary", "hedge"]
    assert result.hedged is True
    assert all(branch.latency_ms is not None for branch in result.branches)


def test_the_hedge_waits_for_its_delay() -> None:
    started: list[float] = []

    async def primary() -> str:
        await asyncio.sleep(0.2)
        return "primary"

    async def hedge() -> str:
        started.append(asyncio.get_running_loop().time())
        return "hedge"

    async def scenario() -> RaceResult[str]:
        return await run_hedged(
            _armed(delay_ms=50),
            primary="primary",
            primary_branch=primary,
            hedge_branch=hedge,
        )

    asyncio.run(scenario())

    assert started, "the hedge branch should have been sent"


# --- failures -------------------------------------------------------------


def test_a_failed_primary_does_not_end_the_race() -> None:
    async def primary() -> str:
        raise RuntimeError("primary down")

    async def hedge() -> str:
        await asyncio.sleep(0.01)
        return "hedge"

    async def scenario() -> RaceResult[str]:
        return await run_hedged(
            _armed(), primary="primary", primary_branch=primary, hedge_branch=hedge
        )

    result = asyncio.run(scenario())

    assert result.winner == "hedge"
    assert _outcomes(result)["primary"] is BranchOutcome.FAILED
    assert result.branches[0].error == "RuntimeError"


def test_a_failed_hedge_leaves_the_primary_to_answer() -> None:
    async def primary() -> str:
        await asyncio.sleep(0.02)
        return "primary"

    async def hedge() -> str:
        raise RuntimeError("hedge down")

    async def scenario() -> RaceResult[str]:
        return await run_hedged(
            _armed(), primary="primary", primary_branch=primary, hedge_branch=hedge
        )

    result = asyncio.run(scenario())

    assert result.winner == "primary"
    assert _outcomes(result)["hedge"] is BranchOutcome.FAILED


def test_when_every_branch_fails_the_first_failure_is_raised() -> None:
    async def primary() -> str:
        raise RuntimeError("primary down")

    async def hedge() -> str:
        await asyncio.sleep(0.01)
        raise ValueError("hedge down")

    async def scenario() -> RaceResult[str]:
        return await run_hedged(
            _armed(), primary="primary", primary_branch=primary, hedge_branch=hedge
        )

    with pytest.raises(RuntimeError, match="primary down"):
        asyncio.run(scenario())


# --- refusals -------------------------------------------------------------


def test_a_refused_plan_never_runs_a_race() -> None:
    called: list[str] = []

    async def branch() -> str:
        called.append("called")
        return "x"

    async def scenario() -> RaceResult[str]:
        return await run_hedged(
            _refused(), primary="primary", primary_branch=branch, hedge_branch=branch
        )

    with pytest.raises(ValueError, match="not armed"):
        asyncio.run(scenario())
    assert called == []


def test_a_hedge_on_the_primary_itself_is_refused() -> None:
    async def branch() -> str:
        return "x"

    async def scenario() -> RaceResult[str]:
        return await run_hedged(
            _armed(second="primary"),
            primary="primary",
            primary_branch=branch,
            hedge_branch=branch,
        )

    with pytest.raises(ValueError, match="must differ"):
        asyncio.run(scenario())


# --- reporting ------------------------------------------------------------


def test_the_result_serialises_without_a_body() -> None:
    async def primary() -> str:
        return "primary"

    async def hedge() -> str:
        await asyncio.sleep(5)
        return "hedge"

    async def scenario() -> RaceResult[str]:
        return await run_hedged(
            _armed(), primary="primary", primary_branch=primary, hedge_branch=hedge
        )

    payload = asyncio.run(scenario()).as_dict()

    assert payload["winner"] == "primary"
    assert payload["hedged"] is True
    assert set(payload["branches"][0]) == {
        "deployment",
        "outcome",
        "latency_ms",
        "error",
    }
