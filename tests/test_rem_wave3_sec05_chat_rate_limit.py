"""SEC-05: the SabiChat limiter is shared across workers when Redis is set.

Two limiter instances stand in for two worker processes. With the in-process
limiter each admits the full rate, so the effective limit doubles. With the
Redis limiter the counter is shared and the configured rate holds.

The Redis cases skip without ``SABIROUTE_TEST_REDIS_URL``; the in-process case
always runs and pins the documented single-process behaviour.
"""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest

from sabiroute.api.chat import FixedWindowLimiter, RedisFixedWindowLimiter

REDIS_URL_ENV = "SABIROUTE_TEST_REDIS_URL"


def test_in_process_limiter_is_per_instance() -> None:
    """The documented limit: two instances do not share a counter."""
    first = FixedWindowLimiter(2, 60.0)
    second = FixedWindowLimiter(2, 60.0)

    async def run() -> tuple[list[float | None], list[float | None]]:
        return (
            [await first.check("k") for _ in range(3)],
            [await second.check("k") for _ in range(3)],
        )

    first_results, second_results = asyncio.run(run())
    assert first_results[:2] == [None, None]
    assert first_results[2] is not None
    # The second worker starts with a full window of its own.
    assert second_results[:2] == [None, None]


def _redis_client() -> object:
    url = os.environ.get(REDIS_URL_ENV)
    if not url:
        pytest.skip(f"{REDIS_URL_ENV} is not set; Redis rate-limit tests skipped")
    from redis.asyncio import Redis

    return Redis.from_url(url, decode_responses=True)


def test_redis_limiter_is_shared_across_workers() -> None:
    client = _redis_client()
    prefix = f"sabiroute:test:sec05:{uuid.uuid4().hex}"
    first = RedisFixedWindowLimiter(client, 2, 60.0, key_prefix=prefix)
    second = RedisFixedWindowLimiter(client, 2, 60.0, key_prefix=prefix)

    async def run() -> list[float | None]:
        try:
            return [
                await first.check("k"),
                await second.check("k"),
                await first.check("k"),
            ]
        finally:
            await client.aclose()

    results = asyncio.run(run())
    assert results[0] is None
    assert results[1] is None
    # The third request is over the shared limit, whichever worker sends it.
    assert results[2] is not None
    assert results[2] >= 1.0


def test_redis_limiter_reports_a_retry_after_inside_the_window() -> None:
    client = _redis_client()
    prefix = f"sabiroute:test:sec05:{uuid.uuid4().hex}"
    limiter = RedisFixedWindowLimiter(client, 1, 60.0, key_prefix=prefix)

    async def run() -> float | None:
        try:
            assert await limiter.check("k") is None
            return await limiter.check("k")
        finally:
            await client.aclose()

    retry_after = asyncio.run(run())
    assert retry_after is not None
    assert 1.0 <= retry_after <= 60.0
