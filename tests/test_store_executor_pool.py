"""The bounded store executor reuses a fixed worker pool."""

from __future__ import annotations

import asyncio
import threading

import pytest

from sabiroute.security.store_executor import BoundedStoreExecutor


def test_sequential_calls_reuse_bounded_pool_threads() -> None:
    async def run() -> list[str]:
        executor = BoundedStoreExecutor(max_concurrency=4)
        try:
            return [
                await executor.run(lambda: threading.current_thread().name)
                for _ in range(20)
            ]
        finally:
            executor.shutdown(wait=True)

    names = asyncio.run(run())

    assert all(name.startswith("sabiroute-store") for name in names)
    assert len(set(names)) <= 4


def test_shutdown_rejects_new_work_without_leaking_capacity() -> None:
    executor = BoundedStoreExecutor(max_concurrency=1)
    executor.shutdown()

    with pytest.raises(RuntimeError):
        asyncio.run(executor.run(lambda: "never"))

    assert executor.in_use_count == 0


def test_shutdown_allows_an_in_flight_call_to_finish() -> None:
    async def run() -> str:
        executor = BoundedStoreExecutor(max_concurrency=1)
        entered = threading.Event()
        release = threading.Event()

        def work() -> str:
            entered.set()
            assert release.wait(timeout=5.0)
            return "finished"

        task = asyncio.create_task(executor.run(work))
        assert await asyncio.to_thread(entered.wait, 5.0)
        executor.shutdown()
        release.set()
        result = await task
        executor.shutdown(wait=True)
        return result

    assert asyncio.run(run()) == "finished"
