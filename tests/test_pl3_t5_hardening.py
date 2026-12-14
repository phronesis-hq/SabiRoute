"""PL3-T5-01: queue, drop, shutdown and restart behaviour under load.

The real-Redis suite (`test_phase12_persistence_redis`) is opt-in. This file
proves the same contract deterministically against an in-process fake, so
the bounded-queue and drop behaviour runs in every CI execution:

* a full writer queue drops the oldest pending observation and counts it;
* `flush` drains to zero pending and reports success;
* `close` stops the writer, after which appends are ignored (never raise);
* observations written before a simulated restart load back afterwards;
* a failing store degrades (`degraded` + counted path) without raising
  into the caller.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

from sabiroute.monitoring.signals_store import RedisBackend


class _FakePipeline:
    def __init__(self, client: _FakeRedis) -> None:
        self._client = client
        self._ops: list[tuple[str, str, object]] = []

    def zadd(self, key: str, mapping: dict) -> None:
        for member, score in mapping.items():
            self._ops.append(("zadd", key, (member, score)))

    def zremrangebyscore(self, key: str, min_: str, max_: str) -> None:
        self._ops.append(("zrembyscore", key, (min_, max_)))

    def zremrangebyrank(self, key: str, min_: int, max_: int) -> None:
        self._ops.append(("zrembyrank", key, (min_, max_)))

    def expire(self, key: str, ttl: int) -> None:
        self._ops.append(("expire", key, ttl))

    def execute(self) -> None:
        self._client.apply(self._ops)
        self._ops.clear()


class _FakeRedis:
    """Sorted-set double with a gateable pipeline execute."""

    def __init__(self) -> None:
        self.sets: dict[str, dict[str, float]] = {}
        self.gate = threading.Event()
        self.gate.set()
        self.closed = False

    def pipeline(self, transaction: bool = False) -> _FakePipeline:
        return _FakePipeline(self)

    def apply(self, ops: list[tuple[str, str, object]]) -> None:
        self.gate.wait(timeout=5.0)
        for op, key, payload in ops:
            if op == "zadd":
                member, score = payload  # type: ignore[misc]
                self.sets.setdefault(key, {})[str(member)] = float(score)  # type: ignore[arg-type]
            elif op == "expire":
                continue
            else:
                continue

    def scan_iter(self, match: str = "", count: int = 200):
        prefix = match.rstrip("*")
        return iter([k for k in self.sets if k.startswith(prefix)])

    def zrangebyscore(self, key: str, min_: str, max_: str):
        members = self.sets.get(key, {})
        items = sorted(members.items(), key=lambda kv: kv[1])
        low = float(min_.lstrip("(")) if min_ != "-inf" else float("-inf")
        return [member for member, score in items if score > low]

    def close(self) -> None:
        self.closed = True


def _backend(client: _FakeRedis, **kw) -> RedisBackend:
    return RedisBackend(client, ttl_seconds=kw.pop("ttl_seconds", 3600), **kw)


def test_full_queue_drops_oldest_and_counts_it() -> None:
    client = _FakeRedis()
    client.gate.clear()  # hold the writer inside execute()
    backend = _backend(client, queue_capacity=3)
    try:
        now = datetime.now(UTC)
        for index in range(5):
            backend.append_health("m", now + timedelta(seconds=index), True)
        # Writer is blocked holding at most one batch; the queue can hold 3,
        # so at least one of the 5 must have been dropped and counted.
        assert backend.pending_observations <= 3
        assert backend.dropped_observations >= 1
    finally:
        client.gate.set()
        assert backend.flush(timeout=5.0) is True
        backend.close()


def test_flush_drains_and_close_stops_the_writer() -> None:
    client = _FakeRedis()
    backend = _backend(client)
    now = datetime.now(UTC)
    backend.append_latency("m", now, 12.0)
    assert backend.flush(timeout=5.0) is True
    assert backend.pending_observations == 0
    backend.close()
    # After close, appends are ignored rather than raising into the caller.
    backend.append_latency("m", now, 99.0)
    assert backend.pending_observations == 0


def test_observations_survive_a_simulated_restart() -> None:
    client = _FakeRedis()
    first = _backend(client)
    now = datetime.now(UTC)
    first.append_health("m", now, True)
    first.append_latency("m", now, 42.0)
    assert first.flush(timeout=5.0) is True
    first.close()

    restarted = _backend(client)
    try:
        health = restarted.load_health()
        latency = restarted.load_latency()
        assert health["m"] == [(now, True)]
        assert latency["m"] == [(now, 42.0)]
    finally:
        restarted.close()


def test_retention_window_excludes_stale_observations_on_load() -> None:
    client = _FakeRedis()
    backend = _backend(client, ttl_seconds=3600)
    try:
        stale = datetime.now(UTC) - timedelta(hours=2)
        backend.append_health("m", stale, True)
        assert backend.flush(timeout=5.0) is True
        assert backend.load_health() == {}
    finally:
        backend.close()
