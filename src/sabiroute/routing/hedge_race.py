"""P-5 (phase 53) slice 2: the parallel send, first-wins race and cancellation.

Slice 1 decided *whether* a hedge may be sent. This slice runs the race: the
primary is sent at once, the hedge branch after the planned delay, and the
first successful answer wins while the loser is cancelled.

The rules that make a race safe are all here, not in the caller:

* **The loser is always cancelled.** Whichever branch finishes first, the
  other task is cancelled and awaited, so no provider call outlives the
  request and no response is left half-read.
* **A failure is not a win.** A branch that raises does not end the race; the
  other branch may still answer. Only a successful result wins.
* **Both branches are reported.** The outcome carries every branch that was
  started, with its own outcome and latency, so metering (slice 3) can charge
  both and the request record can show both.
* **A cancelled branch is reported as cancelled**, never as a failure: the
  loser did nothing wrong, and counting it as a provider failure would rest a
  healthy deployment.
* **No hedge without a plan.** This module takes an armed ``HedgePlan``; it
  never decides eligibility itself, so the slice-1 refusals cannot be
  bypassed by calling the race directly.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Generic, TypeVar

from .hedging import HedgePlan

T = TypeVar("T")

#: A branch: an awaitable that performs one provider call and returns a result.
Branch = Callable[[], Awaitable[T]]


class BranchOutcome(StrEnum):
    """What happened to one branch of the race."""

    #: The branch returned a result and won the race.
    WON = "won"
    #: The branch returned a result after the other branch had already won.
    LOST = "lost"
    #: The branch was cancelled because the other branch won first.
    CANCELLED = "cancelled"
    #: The branch raised. It did not end the race.
    FAILED = "failed"


@dataclass(frozen=True)
class BranchReport:
    """One branch's outcome. Latency is measured, never estimated."""

    deployment: str
    outcome: BranchOutcome
    latency_ms: float | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "deployment": self.deployment,
            "outcome": self.outcome.value,
            "latency_ms": self.latency_ms,
            "error": self.error,
        }


@dataclass
class RaceResult(Generic[T]):
    """The winner's result plus every branch's report."""

    result: T | None
    winner: str | None
    branches: list[BranchReport] = field(default_factory=list)
    hedged: bool = False

    @property
    def won(self) -> bool:
        return self.winner is not None

    def as_dict(self) -> dict[str, Any]:
        return {
            "winner": self.winner,
            "hedged": self.hedged,
            "branches": [branch.as_dict() for branch in self.branches],
        }


async def _run_branch(
    deployment: str,
    branch: Branch[T],
    *,
    delay_ms: float,
    reports: dict[str, BranchReport],
) -> tuple[str, T | None, BaseException | None]:
    """Run one branch after its delay; return its result or its exception."""
    if delay_ms > 0:
        await asyncio.sleep(delay_ms / 1000.0)
    started = time.perf_counter()
    try:
        value = await branch()
    except asyncio.CancelledError:
        reports[deployment] = BranchReport(
            deployment=deployment,
            outcome=BranchOutcome.CANCELLED,
            latency_ms=(time.perf_counter() - started) * 1000,
        )
        raise
    except BaseException as exc:  # noqa: BLE001 - reported, never swallowed
        reports[deployment] = BranchReport(
            deployment=deployment,
            outcome=BranchOutcome.FAILED,
            latency_ms=(time.perf_counter() - started) * 1000,
            error=type(exc).__name__,
        )
        return deployment, None, exc
    reports[deployment] = BranchReport(
        deployment=deployment,
        outcome=BranchOutcome.WON,
        latency_ms=(time.perf_counter() - started) * 1000,
    )
    return deployment, value, None


async def run_hedged(
    plan: HedgePlan,
    *,
    primary: str,
    primary_branch: Branch[T],
    hedge_branch: Branch[T],
    durable_idempotent: bool = False,
) -> RaceResult[T]:
    """Race the primary against the hedge branch; the first success wins.

    ``plan`` must be armed and name a hedge deployment distinct from
    ``primary``. A refused plan raises ``ValueError`` rather than silently
    running unhedged: a caller that reached this function has already decided
    to hedge, and quietly sending one branch would hide that the decision was
    refused.
    """
    if durable_idempotent:
        raise ValueError("durable idempotent operations cannot enter a hedge race")
    if not plan.armed or plan.second_deployment is None:
        raise ValueError(f"hedge plan is not armed: {plan.reason.value}")
    if plan.second_deployment == primary:
        raise ValueError("hedge branch must differ from the primary")

    reports: dict[str, BranchReport] = {}
    primary_task = asyncio.ensure_future(
        _run_branch(primary, primary_branch, delay_ms=0.0, reports=reports)
    )
    hedge_task = asyncio.ensure_future(
        _run_branch(
            plan.second_deployment,
            hedge_branch,
            delay_ms=plan.delay_ms or 0.0,
            reports=reports,
        )
    )
    tasks: set[asyncio.Future[Any]] = {primary_task, hedge_task}
    winner: str | None = None
    result: T | None = None
    first_error: BaseException | None = None
    try:
        while tasks:
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            tasks = set(pending)
            for task in done:
                deployment, value, error = task.result()
                if error is not None:
                    if first_error is None:
                        first_error = error
                    continue
                if winner is None:
                    winner = deployment
                    result = value
                    # The loser is cancelled here, before anything else runs,
                    # so no provider call outlives the winning answer.
                    for other in tasks:
                        other.cancel()
                    if tasks:
                        await asyncio.gather(*tasks, return_exceptions=True)
                    tasks = set()
                    break
                reports[deployment] = BranchReport(
                    deployment=deployment,
                    outcome=BranchOutcome.LOST,
                    latency_ms=reports[deployment].latency_ms,
                )
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    if winner is None and first_error is not None:
        # Every branch failed: the caller sees the first failure, exactly as
        # an unhedged request would have.
        raise first_error

    ordered = [
        reports[name] for name in (primary, plan.second_deployment) if name in reports
    ]
    return RaceResult(
        result=result,
        winner=winner,
        branches=ordered,
        hedged=len(ordered) > 1,
    )


__all__ = [
    "Branch",
    "BranchOutcome",
    "BranchReport",
    "RaceResult",
    "run_hedged",
]
