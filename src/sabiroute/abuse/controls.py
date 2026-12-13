"""Phase 60 — token buckets + aggregator kill switch (all in-memory)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


@dataclass
class TokenBucket:
    capacity: int
    refill_per_second: float
    tokens: float = 0.0
    updated_at: float = field(default_factory=time.monotonic)

    def __post_init__(self) -> None:
        self.tokens = float(self.capacity)

    def allow(self, cost: int = 1, *, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        elapsed = max(0.0, moment - self.updated_at)
        self.tokens = min(float(self.capacity), self.tokens + elapsed * self.refill_per_second)
        self.updated_at = moment
        if self.tokens >= cost:
            self.tokens -= cost
            return True
        return False


class RateLimiter:
    """Per-tenant token buckets for the free pool."""

    def __init__(self, *, capacity: int = 60, refill_per_second: float = 1.0) -> None:
        self._capacity = capacity
        self._refill = refill_per_second
        self._buckets: dict[str, TokenBucket] = {}
        self._lock = threading.Lock()

    def allow(self, tenant: str, cost: int = 1) -> bool:
        with self._lock:
            bucket = self._buckets.get(tenant)
            if bucket is None:
                bucket = TokenBucket(self._capacity, self._refill)
                self._buckets[tenant] = bucket
            return bucket.allow(cost)


class KillSwitch:
    """Aggregator monitor: trips when error ratio or spend crosses limits."""

    def __init__(self, *, max_error_ratio: float = 0.5, max_spend_micro_usd: int = 0) -> None:
        self.max_error_ratio = max_error_ratio
        self.max_spend_micro_usd = max_spend_micro_usd
        self._tripped = False
        self._requests = 0
        self._errors = 0
        self._spend = 0
        self._lock = threading.Lock()

    def record(self, *, ok: bool, spend_micro_usd: int = 0) -> bool:
        """Record one upstream outcome. Returns True when tripped."""
        with self._lock:
            self._requests += 1
            if not ok:
                self._errors += 1
            self._spend += spend_micro_usd
            if self._requests >= 10 and (self._errors / self._requests) > self.max_error_ratio:
                self._tripped = True
            if self.max_spend_micro_usd > 0 and self._spend > self.max_spend_micro_usd:
                self._tripped = True
            return self._tripped

    @property
    def tripped(self) -> bool:
        return self._tripped

    def reset(self) -> None:
        with self._lock:
            self._tripped = False
            self._requests = 0
            self._errors = 0
            self._spend = 0
