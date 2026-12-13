"""Phase 61 acceptance: load drill counts; backup/restore round-trip."""

from __future__ import annotations

import asyncio
import sqlite3

from sabiroute.readiness import backup_restore_drill, run_load_drill


def test_load_drill_all_succeed() -> None:
    async def probe() -> bool:
        return True

    report = asyncio.run(run_load_drill(probe, requests=20, concurrency=5))
    assert report.passed()
    assert report.as_dict()["total"] == 20
    assert report.p95_s >= 0.0


def test_load_drill_counts_failures() -> None:
    calls = 0

    async def probe() -> bool:
        nonlocal calls
        calls += 1
        return calls % 2 == 0

    report = asyncio.run(run_load_drill(probe, requests=10, concurrency=1))
    assert report.succeeded == 5 and report.failed == 5
    assert not report.passed()


def test_backup_restore_round_trip(tmp_path) -> None:
    db = tmp_path / "q.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    conn.execute("INSERT INTO t VALUES (1, 'ok')")
    conn.commit()
    conn.close()
    assert backup_restore_drill(db) is True
