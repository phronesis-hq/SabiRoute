"""Policy engine (spec §4.1, §4.3). Pure functions; no I/O, unit-tested alone.

Selection rules, all deterministic:

- zero or one primary lossy transform per content segment;
- lossless stacking only when the descriptors prove non-conflicting;
- most-restrictive-wins when tenant/user policy conflicts with org policy.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .config import MODE_RESTRICTIVENESS, ContextIntelligenceSettings, ScieMode
from .contracts import LossClass, OptimizationContext, OptimizerDescriptor

#: Loss classes each mode is allowed to apply (§4.3), most permissive last.
MODE_ALLOWED_LOSS_CLASSES: dict[ScieMode, frozenset[LossClass]] = {
    ScieMode.OBSERVE: frozenset(),
    ScieMode.SAFE: frozenset({LossClass.LOSSLESS}),
    ScieMode.BALANCED: frozenset(
        {LossClass.LOSSLESS, LossClass.REVERSIBLE_LOSSY}
    ),
    ScieMode.AGGRESSIVE: frozenset(LossClass),
}


@dataclass(frozen=True)
class TenantPolicy:
    """A tenant- or user-level restriction layered under the org policy.

    A tenant can only tighten: every field either matches the org value or is
    more restrictive. It can never widen what the org allows (§4.3).
    """

    mode: ScieMode | None = None
    disallowed_loss_classes: frozenset[LossClass] = frozenset()


@dataclass(frozen=True)
class PolicyDecision:
    """The engine's output for one request segment."""

    mode: ScieMode
    #: The single primary lossy transform chosen, or None.
    primary_lossy: OptimizerDescriptor | None
    #: Lossless transforms proven non-conflicting, in stable order.
    lossless_stack: tuple[OptimizerDescriptor, ...]
    reasons: tuple[str, ...]


def _restrictive_mode(a: ScieMode, b: ScieMode) -> ScieMode:
    return a if MODE_RESTRICTIVENESS[a] <= MODE_RESTRICTIVENESS[b] else b


def effective_mode(
    settings: ContextIntelligenceSettings, tenant: TenantPolicy | None = None
) -> ScieMode:
    """Org mode capped by the tenant mode (most-restrictive-wins)."""

    if tenant is None or tenant.mode is None:
        return settings.mode
    return _restrictive_mode(settings.mode, tenant.mode)


def optimizer_enabled(settings: ContextIntelligenceSettings, name: str) -> bool:
    """Whether the ``optimizers`` block enables ``name``.

    Absent entry = not enabled (§4.2 default: optimizers are opt-in); an
    optimizer that was never named in the block never runs.
    """

    entry = settings.optimizers.get(name)
    return entry is not None and entry.enabled


def select(
    settings: ContextIntelligenceSettings,
    context: OptimizationContext,
    candidates: Iterable[OptimizerDescriptor],
    *,
    tenant: TenantPolicy | None = None,
) -> PolicyDecision:
    """Choose the transforms for one content segment. Pure function."""

    if not settings.enabled:
        # Review-r1 HIGH 3 on PR #284: disabled selects nothing, whatever
        # mode or optimizer entries the block carries.
        return PolicyDecision(
            mode=settings.mode,
            primary_lossy=None,
            lossless_stack=(),
            reasons=("scie disabled",),
        )

    mode = effective_mode(settings, tenant)
    allowed = MODE_ALLOWED_LOSS_CLASSES[mode]
    banned = tenant.disallowed_loss_classes if tenant else frozenset()
    reasons: list[str] = [f"mode={mode.value}"]

    eligible: list[OptimizerDescriptor] = []
    for d in candidates:
        entry = settings.optimizers.get(d.name)
        if entry is not None and d.loss_class is not entry.effective_loss_class():
            # One authority for loss classes (review-r1 HIGH on re-review):
            # config and descriptor must agree, otherwise the descriptor is
            # refused instead of overriding the config.
            reasons.append(
                f"{d.name} skipped: descriptor class {d.loss_class.value} "
                f"differs from config class {entry.effective_loss_class().value}"
            )
            continue
        if (
            d.loss_class in allowed
            and d.loss_class not in banned
            and context.content_type in d.supported_content_types
            and optimizer_enabled(settings, d.name)
        ):
            eligible.append(d)


    lossless = sorted(
        (d for d in eligible if d.loss_class is LossClass.LOSSLESS),
        key=lambda d: (d.name, d.version),
    )
    lossy = sorted(
        (d for d in eligible if d.loss_class is not LossClass.LOSSLESS),
        key=lambda d: (d.name, d.version),
    )

    # Lossless stacking only when proven non-conflicting: keep the longest
    # prefix of the stable order whose pairwise conflict sets are empty.
    stack: list[OptimizerDescriptor] = []
    stacked_names: set[str] = set()
    for d in lossless:
        # Conflicts are symmetric: declared in either direction blocks stacking.
        conflicting = any(
            other.name in d.conflicts_with or d.name in other.conflicts_with
            for other in stack
        )
        if conflicting:
            reasons.append(f"lossless {d.name} not stacked: conflict")
            continue
        stack.append(d)
        stacked_names.add(d.name)

    # At most one primary lossy transform per segment; the first in stable
    # order wins, and it must not conflict with a stacked lossless transform.
    primary: OptimizerDescriptor | None = None
    for d in lossy:
        conflicts_stack = any(
            other.name in d.conflicts_with or d.name in other.conflicts_with
            for other in stack
        )
        if not conflicts_stack:
            primary = d
            break
        reasons.append(f"lossy {d.name} skipped: conflicts with lossless stack")
    if primary is None and lossy:
        reasons.append("no lossy transform stacked without conflict")
    if primary is not None:
        reasons.append(f"primary lossy: {primary.name}@{primary.version}")
    return PolicyDecision(
        mode=mode,
        primary_lossy=primary,
        lossless_stack=tuple(stack),
        reasons=tuple(reasons),
    )


def cache_reuse_preferred(
    *,
    cached_prefix_tokens: int | None,
    estimated_savings_tokens: int,
    min_savings_tokens: int,
    prefer_cache_reuse: bool = True,
) -> bool:
    """TE-2 cache-aware decision: skip an optimizer to protect a live cache.

    Unknown usage (``None``) is never treated as a cache hit (TE-1 rule);
    only a provider-reported positive cached prefix counts. When the reuse
    preference is on and the optimizer's estimated saving is below the
    floor, cache reuse wins over the small saving.
    """
    if not prefer_cache_reuse:
        return False
    if cached_prefix_tokens is None or cached_prefix_tokens <= 0:
        return False
    return estimated_savings_tokens < min_savings_tokens


class PolicyEngine:
    """The plan-named engine (WAVE_A_B_BUILD_PLAN §3.3); pure delegation.

    The functions above are the implementation; the class exists so the
    plan's named entry point ``PolicyEngine`` is the one callers find.
    """

    def effective_mode(
        self, settings: ContextIntelligenceSettings, tenant: TenantPolicy | None = None
    ) -> ScieMode:
        return effective_mode(settings, tenant)

    def select(
        self,
        settings: ContextIntelligenceSettings,
        context: OptimizationContext,
        candidates: Iterable[OptimizerDescriptor],
        *,
        tenant: TenantPolicy | None = None,
    ) -> PolicyDecision:
        return select(settings, context, candidates, tenant=tenant)
