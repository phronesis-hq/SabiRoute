"""SCIE-02 token accounting: estimators and the provider-usage parser.

Rules (spec §9 SCIE-02, TE-1):

- Zero new dependencies. The conservative estimator wraps the existing
  ``security.budgets.estimate_input_tokens``; its fail-closed behaviour for
  unsupported (multimodal) requests is preserved, not relaxed.
- Provider-reported cache numbers are read from the provider's own usage
  object only. A missing field is ``None`` — never ``0``. A cache hit is
  never inferred from a hash, latency or prompt equality.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from ..security.budgets import estimate_input_tokens

#: Provider names TE-1 recognises in a usage object.
CACHE_SOURCES: frozenset[str] = frozenset(
    {"anthropic", "openai", "google", "none", "unknown"}
)

_PROVIDERS: frozenset[str] = frozenset({"anthropic", "openai", "google"})


def _count(value: Any) -> int | None:
    """A non-negative int, or None. Anything else is unknown, never zero."""

    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


@dataclass(frozen=True)
class CacheUsage:
    """What one provider usage object says about cache, nothing more.

    ``cache_source`` names the provider whose fields were present
    (``anthropic``/``openai``/``google``), ``"none"`` when the provider
    reported usage without any cache fields, or ``"unknown"`` when nothing
    recognizable was present. Counts stay ``None`` when the provider did not
    report them.
    """

    cached_tokens: int | None
    cache_write_tokens: int | None
    cache_source: str


def parse_provider_cache_usage(usage: dict[str, Any] | None) -> CacheUsage | None:
    """Parse one provider ``usage`` object. ``None`` when there is no usage."""

    if not isinstance(usage, dict):
        return None
    anthropic_read = _count(usage.get("cache_read_input_tokens"))
    anthropic_write = _count(usage.get("cache_creation_input_tokens"))
    if anthropic_read is not None or anthropic_write is not None:
        return CacheUsage(anthropic_read, anthropic_write, "anthropic")
    details = usage.get("prompt_tokens_details")
    if isinstance(details, dict) and "cached_tokens" in details:
        return CacheUsage(_count(details.get("cached_tokens")), None, "openai")
    if "cachedContentTokenCount" in usage:
        return CacheUsage(_count(usage.get("cachedContentTokenCount")), None, "google")
    return CacheUsage(None, None, "none")


def summarize_cache_usage(
    parts: list[CacheUsage], *, allowed_sources: frozenset[str] | None = None
) -> CacheUsage:
    """Aggregate per-attempt cache usage into one record.

    Sums only known counts (at least one non-null); a segment with no known
    count stays ``None`` — never zero. The source is the recognized provider
    among parts that reported counts; all-``none`` stays ``none``; nothing
    recognizable is ``unknown``. Providers outside ``allowed_sources`` (the
    TE-1 config block) count as not reported.
    """

    if not parts:
        return CacheUsage(None, None, "unknown")
    usable = [
        p
        for p in parts
        if p.cache_source in _PROVIDERS
        and (allowed_sources is None or p.cache_source in allowed_sources)
    ]
    if not usable:
        # A recognized provider whose numbers were filtered by policy counts
        # as not reported ⇒ "none"; nothing recognizable at all ⇒ "unknown".
        saw_reporting = any(
            p.cache_source in _PROVIDERS or p.cache_source == "none" for p in parts
        )
        return CacheUsage(None, None, "none" if saw_reporting else "unknown")
    with_counts = [
        p
        for p in usable
        if p.cached_tokens is not None or p.cache_write_tokens is not None
    ]
    cached_values = [p.cached_tokens for p in with_counts if p.cached_tokens is not None]
    write_values = [
        p.cache_write_tokens for p in with_counts if p.cache_write_tokens is not None
    ]
    source = sorted(p.cache_source for p in with_counts)
    return CacheUsage(
        cached_tokens=sum(cached_values) if cached_values else None,
        cache_write_tokens=sum(write_values) if write_values else None,
        cache_source=source[0] if source else "none",
    )


class TokenEstimator(Protocol):
    """Estimate the input token count of a message list (§9 SCIE-02)."""

    def estimate(self, messages: list[dict[str, Any]]) -> int: ...


class ConservativeTokenEstimator:
    """Fallback estimator wrapping the existing budget estimator.

    Fail-closed is preserved: ``UnsupportedBudgetRequest`` (multimodal and
    other unsupported shapes) propagates unchanged — an estimate that cannot
    be made is an error, never a number.
    """

    def estimate(self, messages: list[dict[str, Any]]) -> int:
        return estimate_input_tokens(messages)
