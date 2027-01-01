"""P-7 (phase 55) slice 2: the scheduler with bounded concurrency.

Slice 1 put a job model over the FS-013 queue. This slice runs it: pending
jobs are replayed by a bounded pool, so concurrency is a hard cap rather
than a hope.

Rules: cap is absolute (semaphore acquired before executor); one scope's
slow jobs don't block other scopes beyond cap; paused/cancelled never
picked (store.drain owns eligibility); per-job budget/health checks run
before executor; every outcome reported. No second queue store.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from .eligibility import is_origin_provenance_eligible
from .jobs import JobFacade
from .provenance_wiring import current_provenance_wiring
from .store import QueueEntry

Executor = Callable[[QueueEntry], bool]


@dataclass(frozen=True)
class SchedulerConfig:
    max_concurrency: int = 4
    max_jobs_per_run: int | None = None
    max_cost_per_job_usd: Decimal | None = None

    def __post_init__(self) -> None:
        if self.max_concurrency < 1:
            raise ValueError("max_concurrency must be >= 1")
        if self.max_jobs_per_run is not None and self.max_jobs_per_run < 1:
            raise ValueError("max_jobs_per_run must be >= 1")
        if self.max_cost_per_job_usd is not None and self.max_cost_per_job_usd < 0:
            raise ValueError("max_cost_per_job_usd must be >= 0")


@dataclass
class RunReport:
    attempted: int = 0
    delivered: int = 0
    failed: int = 0
    refused: list[str] = field(default_factory=list)
    job_ids: list[str] = field(default_factory=list)
    max_in_flight_observed: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {"attempted": self.attempted, "delivered": self.delivered,
                "failed": self.failed, "refused": list(self.refused),
                "job_ids": list(self.job_ids),
                "max_in_flight_observed": self.max_in_flight_observed}


class BatchScheduler:
    """Runs pending FS-013 jobs through an injected executor, capped."""

    def __init__(self, facade: JobFacade, *, config: SchedulerConfig | None = None,
                 cost_of: Callable[[QueueEntry], Decimal | None] | None = None,
                 healthy: Callable[[QueueEntry], bool] | None = None) -> None:
        self._facade = facade
        self._config = config or SchedulerConfig()
        self._cost_of = cost_of
        self._healthy = healthy
        self._semaphore = threading.BoundedSemaphore(self._config.max_concurrency)
        self._lock = threading.Lock()
        self._in_flight = 0
        self._peak = 0

    @property
    def config(self) -> SchedulerConfig:
        return self._config

    def _run_one(self, entry: QueueEntry, executor: Executor) -> bool:
        with self._semaphore:
            with self._lock:
                self._in_flight += 1
                self._peak = max(self._peak, self._in_flight)
            try:
                if entry.execution_scope in ("ordinary", "admin_unkeyed"):
                    # Phase 2 gap closure: the scheduler drain path supplies
                    # the installed wiring's per-row resolving verifier,
                    # exactly like the CLI drain site, so a row is never
                    # claimed or state-mutated without provenance
                    # verification. With no wiring installed this stays None
                    # and behaviour is unchanged.
                    _wiring = current_provenance_wiring()
                    state = self._facade._store.drain_one(
                        entry.queue_id,
                        executor,
                        now=datetime.now(UTC),
                        provenance_verifier=(
                            _wiring.call_site_verifier
                            if _wiring is not None
                            else None
                        ),
                    )
                    return state == "delivered"
                return bool(executor(entry))
            finally:
                with self._lock:
                    self._in_flight -= 1

    def run_pending(self, executor: Executor, *, now: datetime | None = None) -> RunReport:
        store = self._facade._store
        pending = store.entries(state="pending")
        if self._config.max_jobs_per_run is not None:
            pending = pending[: self._config.max_jobs_per_run]
        report = RunReport()
        eligible: list[QueueEntry] = []
        for entry in pending:
            if entry.state != "pending" or not is_origin_provenance_eligible(entry):
                report.refused.append(entry.queue_id)
                continue
            if self._healthy is not None and not self._healthy(entry):
                report.refused.append(entry.queue_id)
                continue
            if self._config.max_cost_per_job_usd is not None and self._cost_of is not None:
                cost = self._cost_of(entry)
                if cost is not None and cost > self._config.max_cost_per_job_usd:
                    report.refused.append(entry.queue_id)
                    continue
            eligible.append(entry)
        if not eligible:
            report.max_in_flight_observed = self._peak
            return report
        with ThreadPoolExecutor(max_workers=self._config.max_concurrency) as pool:
            futures = {pool.submit(self._run_one, e, executor): e for e in eligible}
            for fut in as_completed(futures):
                entry = futures[fut]
                report.attempted += 1
                report.job_ids.append(entry.queue_id)
                try:
                    ok = fut.result()
                except Exception:  # noqa: BLE001 - one job's failure is not the run's
                    ok = False
                if ok:
                    report.delivered += 1
                else:
                    report.failed += 1
        report.max_in_flight_observed = self._peak
        return report

    def pending_count(self) -> int:
        return len(self._facade._store.entries(state="pending"))


__all__ = ["BatchScheduler", "Executor", "RunReport", "SchedulerConfig"]
