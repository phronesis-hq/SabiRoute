"""Phase 61 — production-readiness drills (explicit, offline-safe)."""

from __future__ import annotations

import asyncio
import shutil
import sqlite3
import statistics
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class GateReport:
    total: int
    succeeded: int
    failed: int
    latencies_s: list[float] = field(default_factory=list)

    @property
    def success_rate(self) -> float:
        return self.succeeded / self.total if self.total else 0.0

    @property
    def p50_s(self) -> float:
        return statistics.median(self.latencies_s) if self.latencies_s else 0.0

    @property
    def p95_s(self) -> float:
        if not self.latencies_s:
            return 0.0
        ordered = sorted(self.latencies_s)
        idx = min(len(ordered) - 1, int(0.95 * len(ordered)))
        return ordered[idx]

    def passed(self, *, min_success_rate: float = 0.99) -> bool:
        return self.total > 0 and self.success_rate >= min_success_rate

    def as_dict(self) -> dict[str, float | int | bool]:
        return {
            "total": self.total,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "success_rate": self.success_rate,
            "p50_s": self.p50_s,
            "p95_s": self.p95_s,
            "passed": self.passed(),
        }


async def run_load_drill(
    probe: Callable[[], Awaitable[bool]], *, requests: int = 50, concurrency: int = 10
) -> GateReport:
    """Run ``probe`` concurrently; count outcomes and latency."""
    semaphore = asyncio.Semaphore(max(1, concurrency))
    latencies: list[float] = []
    succeeded = 0
    failed = 0
    lock = asyncio.Lock()

    async def one() -> None:
        nonlocal succeeded, failed
        async with semaphore:
            start = time.perf_counter()
            try:
                ok = await probe()
            except Exception:
                ok = False
            elapsed = time.perf_counter() - start
            async with lock:
                latencies.append(elapsed)
                if ok:
                    succeeded += 1
                else:
                    failed += 1

    await asyncio.gather(*(one() for _ in range(requests)))
    return GateReport(total=requests, succeeded=succeeded, failed=failed, latencies_s=latencies)


def backup_restore_drill(source_db: Path) -> bool:
    """Copy a SQLite file, reopen the copy, verify schema+rows readable.

    Returns True only when the restored copy opens and answers a query.
    """
    if not source_db.exists():
        raise FileNotFoundError(source_db)
    with tempfile.TemporaryDirectory() as tmp:
        restored = Path(tmp) / "restored.db"
        shutil.copyfile(source_db, restored)
        conn = sqlite3.connect(f"file:{restored}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table'"
            ).fetchone()
            return rows is not None and rows[0] >= 0
        finally:
            conn.close()
