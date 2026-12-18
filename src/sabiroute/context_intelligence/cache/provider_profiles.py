"""Per-provider prompt-cache capability profiles (SCIE-03, spec TE-2).

A profile says only what a provider's prompt cache *is*: whether breakpoints
are placed explicitly (``cache_control`` metadata) or automatic, the minimum
cacheable prefix, and the usage field names TE-1 already parses. Anything
outside the known set is an explicit unknown profile — alignment passes the
request through untouched rather than guessing provider behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CacheCapabilityProfile:
    provider: str
    #: ``explicit`` (cache_control breakpoints), ``automatic`` (prefix cached
    #: by the provider without metadata) or ``unknown`` (never aligned).
    breakpoint_mode: str
    supports_breakpoints: bool
    max_breakpoints: int | None
    min_cacheable_prefix_tokens: int | None
    cache_read_usage_field: str | None
    cache_write_usage_field: str | None


ANTHROPIC_PROFILE = CacheCapabilityProfile(
    provider="anthropic",
    breakpoint_mode="explicit",
    supports_breakpoints=True,
    max_breakpoints=4,
    min_cacheable_prefix_tokens=1024,
    cache_read_usage_field="cache_read_input_tokens",
    cache_write_usage_field="cache_creation_input_tokens",
)

OPENAI_PROFILE = CacheCapabilityProfile(
    provider="openai",
    breakpoint_mode="automatic",
    supports_breakpoints=False,
    max_breakpoints=None,
    min_cacheable_prefix_tokens=1024,
    cache_read_usage_field="prompt_tokens_details.cached_tokens",
    cache_write_usage_field=None,
)

GOOGLE_PROFILE = CacheCapabilityProfile(
    provider="google",
    breakpoint_mode="automatic",
    supports_breakpoints=False,
    max_breakpoints=None,
    min_cacheable_prefix_tokens=1024,
    cache_read_usage_field="cachedContentTokenCount",
    cache_write_usage_field=None,
)

UNKNOWN_PROFILE = CacheCapabilityProfile(
    provider="unknown",
    breakpoint_mode="unknown",
    supports_breakpoints=False,
    max_breakpoints=None,
    min_cacheable_prefix_tokens=None,
    cache_read_usage_field=None,
    cache_write_usage_field=None,
)

PROFILES: dict[str, CacheCapabilityProfile] = {
    "anthropic": ANTHROPIC_PROFILE,
    "openai": OPENAI_PROFILE,
    "azure": OPENAI_PROFILE,
    "azure_openai": OPENAI_PROFILE,
    "google": GOOGLE_PROFILE,
    "gemini": GOOGLE_PROFILE,
    "vertex_ai": GOOGLE_PROFILE,
}


def profile_for(provider: str | None) -> CacheCapabilityProfile:
    """The profile for one provider name; unknown/absent is ``UNKNOWN_PROFILE``."""
    if not isinstance(provider, str):
        return UNKNOWN_PROFILE
    return PROFILES.get(provider.strip().lower(), UNKNOWN_PROFILE)


def profiles_as_dict() -> dict[str, dict[str, object]]:
    """JSON-safe view for the admin status route."""
    return {
        name: {
            "provider": profile.provider,
            "breakpoint_mode": profile.breakpoint_mode,
            "supports_breakpoints": profile.supports_breakpoints,
            "max_breakpoints": profile.max_breakpoints,
            "min_cacheable_prefix_tokens": profile.min_cacheable_prefix_tokens,
            "cache_read_usage_field": profile.cache_read_usage_field,
            "cache_write_usage_field": profile.cache_write_usage_field,
        }
        for name, profile in sorted(PROFILES.items())
    }
