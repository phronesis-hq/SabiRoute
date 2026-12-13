"""Phase 60 acceptance: free-pool limiter + kill switch, off by default."""

from __future__ import annotations

from sabiroute.abuse import KillSwitch, RateLimiter
from sabiroute.config.models import SabiRouteConfig


def test_abuse_off_by_default() -> None:
    cfg = SabiRouteConfig()
    assert getattr(cfg, "free_pool", None) is None or cfg.free_pool.enabled is False


def test_rate_limiter_blocks_burst() -> None:
    limiter = RateLimiter(capacity=3, refill_per_second=0.0)
    assert [limiter.allow("t1") for _ in range(4)] == [True, True, True, False]
    assert limiter.allow("other") is True


def test_kill_switch_trips_on_errors_and_spend() -> None:
    switch = KillSwitch(max_error_ratio=0.5, max_spend_micro_usd=1000)
    for _ in range(10):
        switch.record(ok=False)
    assert switch.tripped is True
    switch.reset()
    assert switch.tripped is False
    switch.record(ok=True, spend_micro_usd=2000)
    assert switch.tripped is True
