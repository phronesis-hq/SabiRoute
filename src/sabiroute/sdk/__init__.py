"""PL-12 — typed Python client for the frozen SabiRoute HTTP wire contract.

The SDK is a client of the gateway, never a parallel router: it performs no
local routing decisions, no provider calls, and no fallback of its own. Chat
POSTs are never retried without an explicit idempotency key (PL12-T2-03).
"""

from __future__ import annotations

from .client import SabiRouteClient
from .errors import (
    SabiRouteAPIError,
    SabiRouteAuthenticationError,
    SabiRouteConnectionError,
    SabiRouteError,
    SabiRouteRateLimitError,
    SabiRouteTimeoutError,
)
from .models import ChatCompletion, ChatCompletionChunk, Model, QuotaUsage

__all__ = [
    "ChatCompletion",
    "ChatCompletionChunk",
    "Model",
    "QuotaUsage",
    "SabiRouteAPIError",
    "SabiRouteAuthenticationError",
    "SabiRouteClient",
    "SabiRouteConnectionError",
    "SabiRouteError",
    "SabiRouteRateLimitError",
    "SabiRouteTimeoutError",
]
