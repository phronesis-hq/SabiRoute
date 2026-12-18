"""SCIE-03 / TE-2 prompt-cache alignment package.

Exports the public surface: config block, alignment pass, prefix helpers
(``protected_prefix_end`` shared with R6.4 compression), provider profiles
and the drift registry. See ``cache_policy.py`` for the consumer list.
"""

from __future__ import annotations

from .cache_policy import (
    DRIFT_REGISTRY,
    AlignmentResult,
    CacheAlignmentConfig,
    DriftRecord,
    DriftRegistry,
    PrefixImmutabilityViolation,
    align,
    classify_drift,
    guard_prefix_immutability,
    recent_drift,
    reset_drift_cache,
)
from .prefix import (
    CANONICAL_ORDER,
    PrefixSnapshot,
    attach_breakpoint,
    canonicalize_order,
    canonicalize_order_with_map,
    has_cache_control,
    prefix_snapshot,
    protected_prefix_end,
    stable_block_ends,
    strip_breakpoints,
    tool_breakpoint_count,
)
from .provider_profiles import (
    ANTHROPIC_PROFILE,
    GOOGLE_PROFILE,
    OPENAI_PROFILE,
    UNKNOWN_PROFILE,
    CacheCapabilityProfile,
    profile_for,
    profiles_as_dict,
)

__all__ = [
    "ANTHROPIC_PROFILE",
    "CANONICAL_ORDER",
    "DRIFT_REGISTRY",
    "GOOGLE_PROFILE",
    "OPENAI_PROFILE",
    "UNKNOWN_PROFILE",
    "AlignmentResult",
    "CacheAlignmentConfig",
    "CacheCapabilityProfile",
    "DriftRecord",
    "DriftRegistry",
    "PrefixImmutabilityViolation",
    "PrefixSnapshot",
    "align",
    "attach_breakpoint",
    "canonicalize_order",
    "canonicalize_order_with_map",
    "classify_drift",
    "guard_prefix_immutability",
    "has_cache_control",
    "prefix_snapshot",
    "profile_for",
    "profiles_as_dict",
    "protected_prefix_end",
    "recent_drift",
    "reset_drift_cache",
    "stable_block_ends",
    "strip_breakpoints",
    "tool_breakpoint_count",
]
