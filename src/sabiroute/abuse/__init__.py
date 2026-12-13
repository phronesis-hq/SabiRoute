"""Phase 60 (D13 free-pool abuse controls + aggregator monitor).

Off by default. When enabled: per-tenant token-bucket rate limits on the
free pool and an aggregator monitor that trips a kill switch when an
upstream aggregator's error/spend signals cross configured thresholds.
"""

from .controls import KillSwitch, RateLimiter, TokenBucket

__all__ = ["KillSwitch", "RateLimiter", "TokenBucket"]
