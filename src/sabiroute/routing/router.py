from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ..capabilities import Capability, RequestType
from ..evidence import CapabilityEvidence
from ..monitoring.latency import LatencyTracker
from ..providers.registry import ProviderRegistry
from ..security.keys import provider_allowed
from .health import HealthRegistry
from .policies import PolicyRegistry
from .scoring import CandidateScore, DeterministicScorer, ScoringSettings

# Strategies the router accepts. ``latency`` and ``cost`` exist so a benchmark
# can compare policies that must differ by construction; route files still
# validate against the narrower pair in ``policies.py``.
STRATEGIES: frozenset[str] = frozenset({"priority", "measured", "latency", "cost"})


@dataclass(frozen=True, slots=True)
class RouteExplanation:
    """Internal route eligibility and deterministic-selection explanation."""

    request_type: RequestType | None
    required_capabilities: tuple[Capability, ...]
    candidate_deployments: tuple[str, ...]
    capability_eligible_deployments: tuple[str, ...]
    capability_excluded_deployments: dict[str, tuple[str, ...]]
    unhealthy_deployments: tuple[str, ...]
    eligible_deployments: tuple[str, ...]
    ranked_candidates: tuple[str, ...]
    candidate_scores: tuple[CandidateScore, ...]
    scoring_policy_version: str
    scoring_weights: dict[str, float]
    scoring_fallback_reason: str | None
    scoring_as_of: datetime | None
    selected_deployment: str
    selection_reason: str


@dataclass(frozen=True, slots=True)
class SourceFilter:
    """C0: routing filter on declared deployment source identity.

    Disabled by default. When enabled, ``evaluate_candidates`` excludes a
    deployment whose declared ``source_type`` (absent means ``first_party``)
    is not in the route's allowed set, with reason ``source:<declared>``.
    It reads only the declared identity; an aggregator's real upstream is
    never inspected.
    """

    enabled: bool = False

@dataclass(frozen=True, slots=True)
class RouteDecision:
    """Selected deployment choice returned by the router."""

    deployment: str
    provider: str
    reason: str = "priority"
    priority: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)
    explanation: RouteExplanation | None = None


@dataclass(frozen=True, slots=True)
class CandidateEvaluation:
    """Ordered capability and health filtering result for one routing request."""

    candidate_deployments: tuple[str, ...]
    capability_eligible_deployments: tuple[str, ...]
    capability_excluded_deployments: dict[str, tuple[str, ...]]
    unhealthy_deployments: tuple[str, ...]
    remaining_deployments: tuple[str, ...]
    available_deployments: tuple[str, ...]


class NoCapableDeploymentError(ValueError):
    """No configured candidate has every required capability verified."""


class NoHealthyDeploymentError(ValueError):
    """Capable candidates exist, but all are unhealthy or cooling down."""


class NoRemainingDeploymentError(ValueError):
    """All capable candidates have already been attempted."""


class Router:
    """Simple routing layer used by SabiRoute before LiteLLM proxy execution."""

    def __init__(
        self,
        registry: ProviderRegistry,
        health: HealthRegistry | None = None,
        policies: PolicyRegistry | None = None,
        scoring_settings: ScoringSettings | None = None,
        latency: LatencyTracker | None = None,
        evidence: CapabilityEvidence | None = None,
        source_filter: SourceFilter | None = None,
    ) -> None:
        self.registry = registry
        self.health = health or HealthRegistry()
        self.policies = policies or PolicyRegistry()
        self.scorer = DeterministicScorer(scoring_settings)
        self.latency = latency or LatencyTracker()
        # FS-002. An empty set means "evidence layer not configured", which
        # leaves the capability filter exactly as it was: declarations only.
        # Configuring any evidence switches required capabilities onto the
        # stricter rule (declaration AND live evidence).
        self.evidence = evidence or CapabilityEvidence()
        # C0: off unless an enabled filter is injected.
        self.source_filter = source_filter or SourceFilter()

    def choose_deployment(
        self,
        candidates: Iterable[str],
        *,
        policy_name: str | None = None,
        attempted: Iterable[str] | None = None,
        required_capabilities: Iterable[Capability] = (),
        request_type: RequestType | None = None,
        strategy: str = "priority",
        scoring_as_of: datetime | None = None,
        allowed_source_types: Iterable[str] | None = None,
        allowed_providers: Iterable[str] | None = None,
    ) -> RouteDecision:
        evaluation = self.evaluate_candidates(
            candidates,
            required_capabilities=required_capabilities,
            attempted=attempted,
            allowed_source_types=allowed_source_types,
            allowed_providers=allowed_providers,
        )
        if not evaluation.capability_eligible_deployments:
            raise NoCapableDeploymentError(
                "No configured deployment satisfies the required capabilities."
            )
        if not evaluation.remaining_deployments:
            raise NoRemainingDeploymentError(
                "Every capable deployment has already been attempted."
            )
        if not evaluation.available_deployments:
            raise NoHealthyDeploymentError(
                "No healthy deployment satisfies the required capabilities."
            )

        if strategy not in STRATEGIES:
            raise ValueError(f"Unsupported routing strategy: {strategy}")
        ranking = None
        as_of = None
        ordered = evaluation.available_deployments
        simple_fallback: str | None = None
        if strategy == "measured":
            as_of = scoring_as_of if scoring_as_of is not None else datetime.now(UTC)
            ranking = self.scorer.rank(
                evaluation.available_deployments,
                reliability=self.health,
                latency=self.latency,
                now=as_of,
            )
        elif strategy == "latency":
            ordered, simple_fallback = self._rank_by_latency(ordered)
        elif strategy == "cost":
            ordered, simple_fallback = self._rank_by_cost(ordered)
        ranked_candidates = ranking.ranked_candidates if ranking is not None else ordered
        chosen = ranked_candidates[0]
        deployment = self.registry.get(chosen)
        required = tuple(sorted(set(required_capabilities), key=lambda item: item.value))
        if strategy == "latency":
            selection_reason = (
                "lowest observed average latency; configured order breaks ties"
                if simple_fallback is None
                else "configured priority order (no latency observation yet)"
            )
        elif strategy == "cost":
            selection_reason = (
                "lowest declared price per million tokens; configured order breaks ties"
                if simple_fallback is None
                else "configured priority order (prices are not declared for every "
                "candidate, so cost cannot rank them)"
            )
        else:
            selection_reason = (
                "highest measured deterministic score; configured order breaks ties"
                if ranking is not None and ranking.fallback_reason is None
                else "configured priority order (cold start, stale telemetry, or priority strategy)"
            )
        scoring_policy_version = (
            ranking.policy_version
            if ranking is not None
            else {"latency": "latency-v1", "cost": "cost-v1"}.get(strategy, "priority-v1")
        )
        explanation = RouteExplanation(
            request_type=request_type,
            required_capabilities=required,
            candidate_deployments=evaluation.candidate_deployments,
            capability_eligible_deployments=evaluation.capability_eligible_deployments,
            capability_excluded_deployments=evaluation.capability_excluded_deployments,
            unhealthy_deployments=evaluation.unhealthy_deployments,
            eligible_deployments=evaluation.available_deployments,
            ranked_candidates=ranked_candidates,
            candidate_scores=ranking.candidate_scores if ranking else (),
            scoring_policy_version=scoring_policy_version,
            scoring_weights=ranking.weights if ranking else {},
            scoring_fallback_reason=(
                ranking.fallback_reason
                if ranking is not None
                else simple_fallback
                if strategy in {"latency", "cost"}
                else "priority_strategy"
            ),
            scoring_as_of=as_of,
            selected_deployment=chosen,
            selection_reason=selection_reason,
        )

        return RouteDecision(
            deployment=chosen,
            provider=deployment.provider,
            reason=f"policy:{policy_name or 'default'}",
            priority=0,
            metadata={
                "policy": policy_name or "default",
                "selection_reason": explanation.selection_reason,
                "scoring_policy_version": explanation.scoring_policy_version,
                "ranked_candidates": explanation.ranked_candidates,
            },
            explanation=explanation,
        )

    def _rank_by_latency(self, names: tuple[str, ...]) -> tuple[tuple[str, ...], str | None]:
        """Order by observed average latency; unobserved candidates go last.

        A deployment with no sample cannot be called fast or slow, so it keeps
        its configured position behind every measured candidate. When nothing
        has been observed the order is the configured one and the caller is told
        so, rather than being shown a ranking that does not exist.
        """
        averages = {name: self.latency.average(name) for name in names}
        if all(value is None for value in averages.values()):
            return names, "latency_unobserved"
        order = {name: index for index, name in enumerate(names)}
        return (
            tuple(
                sorted(
                    names,
                    key=lambda name: (
                        averages[name] is None,
                        averages[name] if averages[name] is not None else 0.0,
                        order[name],
                    ),
                )
            ),
            None,
        )

    def _rank_by_cost(self, names: tuple[str, ...]) -> tuple[tuple[str, ...], str | None]:
        """Order by declared price per million tokens (input + output).

        Prices are optional metadata. A candidate that does not declare both
        cannot be compared, so the whole ordering falls back to configured order
        and says why: ranking only the priced half would silently prefer a
        deployment because its price is missing.
        """
        totals: dict[str, float] = {}
        for name in names:
            configured = self.registry.get(name)
            inbound = getattr(configured, "input_cost_per_million_tokens", None)
            outbound = getattr(configured, "output_cost_per_million_tokens", None)
            if inbound is None or outbound is None:
                return names, "cost_undeclared"
            totals[name] = float(inbound) + float(outbound)
        order = {name: index for index, name in enumerate(names)}
        return (
            tuple(sorted(names, key=lambda name: (totals[name], order[name]))),
            None,
        )

    def evaluate_candidates(
        self,
        candidates: Iterable[str],
        *,
        required_capabilities: Iterable[Capability] = (),
        attempted: Iterable[str] | None = None,
        evidence_now: datetime | None = None,
        allowed_source_types: Iterable[str] | None = None,
        allowed_providers: Iterable[str] | None = None,
    ) -> CandidateEvaluation:
        """Filter in order: explicit capabilities, then health, then attempts.

        FS-002 adds a second condition to the capability filter and nothing
        else. When evidence is configured, a required capability must be both
        declared supported *and* backed by a live evidence row; a declaration
        alone is no longer sufficient. When no evidence is configured the
        filter is byte-for-byte the previous behaviour.
        """
        candidate_list = list(candidates)
        if not candidate_list:
            raise ValueError("At least one routing candidate is required.")
        validated = self.registry.validate_candidates(candidate_list)
        required = frozenset(required_capabilities)
        attempted_set = {
            item.strip() for item in (attempted or ()) if item and item.strip()
        }
        provider_tokens = (
            tuple(allowed_providers) if allowed_providers is not None else None
        )
        # C0: only an injected, enabled filter consults source identity. With
        # the default disabled filter this set is empty and nothing changes.
        allowed_sources = (
            frozenset(allowed_source_types or ())
            if self.source_filter.enabled
            else frozenset()
        )

        capability_eligible: list[str] = []
        excluded: dict[str, tuple[str, ...]] = {}
        for name in validated:
            deployment = self.registry.get(name)
            if allowed_sources:
                declared = getattr(deployment, "source_type", None) or "first_party"
                if declared not in allowed_sources:
                    excluded[name] = (f"source:{declared}",)
                    continue
            # S2 (P-S2-07/08/09): fail-closed declared-provider allowlist.
            # Evaluated before health and selection, independent of the C0
            # source-typing flag. ``None`` leaves every existing decision
            # byte-identical.
            if provider_tokens is not None and not provider_allowed(
                provider_tokens, deployment
            ):
                declared_provider = (
                    getattr(deployment, "aggregator", None)
                    or getattr(deployment, "source_type", None)
                    or "first_party"
                )
                excluded[name] = (f"provider:{declared_provider}",)
                continue
            profile = deployment.capabilities
            unsupported, unknown = profile.missing_requirements(required)
            if unsupported or unknown:
                reasons = [
                    f"unsupported:{item.value}"
                    for item in sorted(unsupported, key=lambda capability: capability.value)
                ]
                reasons.extend(
                    f"unknown:{item.value}"
                    for item in sorted(unknown, key=lambda capability: capability.value)
                )
                excluded[name] = tuple(reasons)
            else:
                # Declared: now require evidence for each required capability.
                evidence_reasons = self._evidence_exclusions(
                    name, required, evidence_now
                )
                if evidence_reasons:
                    excluded[name] = evidence_reasons
                else:
                    capability_eligible.append(name)

        unhealthy: list[str] = []
        available: list[str] = []
        remaining: list[str] = []
        for name in capability_eligible:
            if name in attempted_set:
                continue
            remaining.append(name)
            if self.health.available(name):
                available.append(name)
            else:
                unhealthy.append(name)

        return CandidateEvaluation(
            candidate_deployments=tuple(validated),
            capability_eligible_deployments=tuple(capability_eligible),
            capability_excluded_deployments=excluded,
            unhealthy_deployments=tuple(unhealthy),
            remaining_deployments=tuple(remaining),
            available_deployments=tuple(available),
        )

    def _evidence_exclusions(
        self,
        name: str,
        required: frozenset[Capability],
        evidence_now: datetime | None,
    ) -> tuple[str, ...]:
        """Reason codes for required capabilities lacking live evidence.

        Returns an empty tuple when evidence is unconfigured, which is what
        keeps legacy behaviour intact. ``evidence_missing`` is used for both
        "no row" and "row with no expiry", matching ``evidence.py``: the
        operator-visible fact is the same in both cases.
        """
        if not self.evidence or not required:
            return ()
        reasons: list[str] = []
        for capability in sorted(required, key=lambda item: item.value):
            resolution = self.evidence.resolve(
                name, capability.value, now=evidence_now
            )
            if resolution.status == "verified":
                continue
            if resolution.status == "unsupported":
                # Already covered by a declaration path, but an explicit
                # evidence denial is evidence too and must not be dropped.
                reasons.append(f"unsupported:{capability.value}")
                continue
            reasons.append(resolution.reason_code)
        # Distinct codes in a stable order: two capabilities blocked for the
        # same reason are one fact about the deployment, not two.
        return tuple(dict.fromkeys(reasons))

    def route(
        self,
        candidates: Iterable[str],
        *,
        policy_name: str | None = None,
        attempted: Iterable[str] | None = None,
        required_capabilities: Iterable[Capability] = (),
        request_type: RequestType | None = None,
        strategy: str = "priority",
        allowed_source_types: Iterable[str] | None = None,
        allowed_providers: Iterable[str] | None = None,
    ) -> RouteDecision:
        return self.choose_deployment(
            candidates,
            policy_name=policy_name,
            attempted=attempted,
            required_capabilities=required_capabilities,
            request_type=request_type,
            strategy=strategy,
            allowed_source_types=allowed_source_types,
            allowed_providers=allowed_providers,
        )


__all__ = [
    "CandidateEvaluation",
    "SourceFilter",
    "NoCapableDeploymentError",
    "NoHealthyDeploymentError",
    "NoRemainingDeploymentError",
    "RouteDecision",
    "RouteExplanation",
    "Router",
]
