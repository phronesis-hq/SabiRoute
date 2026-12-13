"""PL-14 Tier 1 runner + Tier 3 reporting capture for routing benchmark packs.

This module is the *only* new execution surface of Tier 1: it replays one
:class:`~sabiroute.benchmarks.routing_packs.ScenarioFixture` through the
existing deterministic ``Router`` and converts the result into the T0
:class:`~sabiroute.benchmarks.routing_packs.ObservedOutcome` shape. It
implements no routing, scoring, health, or fallback logic of its own --
capability filtering, attempted-exclusion, cooldown, and priority selection
all stay in ``routing/router.py`` / ``routing/health.py``. There is no
provider client anywhere in this module: a scenario outcome is a routing
decision (or the router's typed refusal), never a model call.

Determinism/isolation (spec T5-02 shape, held from T1): every scenario gets
a fresh ``HealthRegistry`` seeded only from the fixture's declared health
inputs, and candidate evaluation runs with fresh health state,
so a scenario cannot observe cooldown expiry or state left by a previous
scenario. (Cooldown is seeded relative to the wall clock the
``HealthRegistry`` itself reads -- see ``_seed_health``.)

Health seeding boundary: ``HealthExpectation.in_cooldown=True`` arms the
deployment exactly as three consecutive failures would (the registry's own
failure threshold) -- i.e. ``healthy=False`` with a ``cooldown_until`` in the
future relative to the scenario clock. Fixtures may not assert
``healthy=False`` *without* cooldown (that state is unreachable through
``HealthRegistry.mark_failure`` alone), so the runner refuses it rather than
inventing a state the gateway cannot produce.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from ..capabilities import Capability
from ..providers.registry import ProviderRegistry
from ..routing.health import HealthRegistry, utc_now
from ..routing.router import (
    NoCapableDeploymentError,
    NoHealthyDeploymentError,
    NoRemainingDeploymentError,
    RouteDecision,
    Router,
)
from .routing_packs import (
    CAP_UNKNOWN,
    OUTCOME_EXHAUSTED,
    OUTCOME_MODEL_UNAVAILABLE,
    OUTCOME_ROUTE_UNAVAILABLE,
    OUTCOME_SELECTED,
    ObservedOutcome,
    PackError,
    PackManifest,
    PackVerdict,
    ScenarioFixture,
    verdict_for_pack,
)

#: Fixed scenario clock. Cooldown remaining is always computed against this
#: instant, never the wall clock, so replays are byte-identical.
SCENARIO_CLOCK = datetime(2026, 1, 1, tzinfo=UTC)
_COOLDOWN = timedelta(seconds=30)

#: PL14-T5-01: per-pack wall-clock budget for a full replay. Scenarios are
#: pure in-process routing decisions and take milliseconds; a pack that
#: exceeds the budget is refused (``limit``) rather than hanging CI.
#: The budget is checked between scenarios -- never mid-decision -- so a
#: refusal can never split a scenario's routing.
MAX_RUN_SECONDS = 60.0


def _seed_health(fixture: ScenarioFixture) -> HealthRegistry:
    health = HealthRegistry()
    for expectation in fixture.health:
        name = expectation.deployment
        health.register(name)
        record = health.deployments[name]
        record.healthy = expectation.healthy
        if expectation.in_cooldown:
            if expectation.healthy is not False:
                raise PackError(
                    "schema",
                    f"Scenario {fixture.id!r}: in_cooldown requires healthy=false "
                    f"for {name!r} (cooldown is entered from an unhealthy state).",
                )
            record.consecutive_failures = health.failure_threshold
            record.cooldown_until = utc_now() + _COOLDOWN
        elif expectation.healthy is False:
            raise PackError(
                "schema",
                f"Scenario {fixture.id!r}: healthy=false without in_cooldown is "
                f"unreachable via HealthRegistry for {name!r}; declare the "
                "cooldown state the gateway would actually be in.",
            )
    return health


def _capability_states(
    fixture: ScenarioFixture,
    registry: ProviderRegistry,
) -> tuple[tuple[str, str], ...]:
    """Declared three-state capability facts for the expected capabilities.

    Derived from the deployment declaration only (``DeploymentCapabilities``):
    ``verified`` here means *declared supported*. This runner configures no
    ``CapabilityEvidence``, so an ``unknown`` declaration stays ``unknown``
    and can never satisfy a required capability -- the verdict compares
    these facts against the fixture's expectations without upgrading any.
    """
    states: dict[str, str] = {}
    wanted = sorted(fixture.capability_expectations)
    for name in fixture.candidate_deployments:
        if not registry.has_deployment(name):
            continue
        profile = registry.get(name).capabilities
        for capability_name in wanted:
            capability = Capability(capability_name)
            if capability in profile.supported:
                state = "verified"
            elif capability in profile.unsupported:
                state = "unsupported"
            else:
                state = CAP_UNKNOWN
            prior = states.get(capability_name)
            if prior is None:
                states[capability_name] = state
            elif prior != state:
                # Deployments disagree about one capability: the pack-level
                # fact is not a single state. Report unknown rather than
                # picking a winner the gateway would never pick.
                states[capability_name] = CAP_UNKNOWN
    return tuple(sorted(states.items()))



def _explanation_dict(decision: RouteDecision) -> dict[str, Any]:
    """Serialise a RouteDecision's explanation to plain JSON data (T3-01/02).

    Scores, ranked order, exclusions and the fallback reason are copied
    from the router's own ``RouteExplanation`` verbatim -- reporting never
    re-scores or re-derives eligibility. Timestamps render as ISO strings
    or null (never invented).
    """
    explanation = decision.explanation
    if explanation is None:
        return {
            "selected": decision.deployment,
            "selection_reason": decision.metadata.get("selection_reason"),
            "refusal": None,
            "scoring_policy_version": decision.metadata.get("scoring_policy_version"),
            "scoring_fallback_reason": None,
            "scoring_as_of": None,
            "candidate_deployments": [],
            "capability_eligible_deployments": [],
            "capability_excluded_deployments": {},
            "unhealthy_deployments": [],
            "eligible_deployments": [],
            "ranked_candidates": list(decision.metadata.get("ranked_candidates", ())),
            "candidate_scores": [],
        }
    return {
        "selected": explanation.selected_deployment,
        "selection_reason": explanation.selection_reason,
        "refusal": None,
        "scoring_policy_version": explanation.scoring_policy_version,
        "scoring_fallback_reason": explanation.scoring_fallback_reason,
        "scoring_as_of": (
            explanation.scoring_as_of.isoformat() if explanation.scoring_as_of else None
        ),
        "candidate_deployments": list(explanation.candidate_deployments),
        "capability_eligible_deployments": list(explanation.capability_eligible_deployments),
        "capability_excluded_deployments": {
            name: list(reasons)
            for name, reasons in sorted(explanation.capability_excluded_deployments.items())
        },
        "unhealthy_deployments": list(explanation.unhealthy_deployments),
        "eligible_deployments": list(explanation.eligible_deployments),
        "ranked_candidates": list(explanation.ranked_candidates),
        "candidate_scores": [
            {
                "deployment": score.deployment,
                "score": score.score,
                "success_rate": score.success_rate,
                "reliability_samples": score.reliability_samples,
                "average_latency_ms": score.average_latency_ms,
                "latency_normalized": score.latency_normalized,
                "latency_samples": score.latency_samples,
            }
            for score in explanation.candidate_scores
        ],
    }


def _refusal_dict(
    fixture: ScenarioFixture, router: Router, required: tuple[Capability, ...],
    refusal: str, error: Exception,
) -> dict[str, Any]:
    """Explanation for a refused scenario, from the router's own evaluation.

    Re-runs ``evaluate_candidates`` (pure filtering, no selection) so the
    report can show *why* no route was chosen: capable-but-unhealthy,
    capable-but-attempted, or no capable candidate at all. Nothing is
    re-derived here.
    """
    candidates = tuple(fixture.candidate_deployments or fixture.eligible_deployments)
    evaluation = router.evaluate_candidates(
        candidates,
        required_capabilities=required,
        attempted=fixture.attempted_deployments or None,
    )
    return {
        "selected": None,
        "selection_reason": None,
        "refusal": refusal,
        "refusal_detail": str(error),
        "scoring_policy_version": None,
        "scoring_fallback_reason": None,
        "scoring_as_of": SCENARIO_CLOCK.isoformat(),
        "candidate_deployments": list(evaluation.candidate_deployments),
        "capability_eligible_deployments": list(evaluation.capability_eligible_deployments),
        "capability_excluded_deployments": {
            name: list(reasons)
            for name, reasons in sorted(evaluation.capability_excluded_deployments.items())
        },
        "unhealthy_deployments": list(evaluation.unhealthy_deployments),
        "eligible_deployments": list(evaluation.available_deployments),
        "ranked_candidates": [],
        "candidate_scores": [],
    }

def replay_one(fixture: ScenarioFixture, registry: ProviderRegistry) -> ObservedOutcome:
    """Replay one scenario through the real Router. No provider execution.

    PL14-T5-02 isolation: a fresh ``Router`` and fresh ``HealthRegistry``
    are built per scenario, candidate lists are copied out of the frozen
    fixture, and the shared ``ProviderRegistry`` is only read during
    replay (``validate_candidates``/``get`` do not mutate it). No state
    from one scenario -- cooldowns, attempts, or scores -- can alter
    another scenario's outcome, sequentially or interleaved.
    """
    health = _seed_health(fixture)
    router = Router(registry, health=health)
    capability_states = _capability_states(fixture, registry)
    required = tuple(Capability(name) for name in fixture.required_capabilities)
    candidates = tuple(fixture.candidate_deployments or fixture.eligible_deployments)
    if not candidates:
        raise PackError(
            "schema",
            f"Scenario {fixture.id!r} declares no candidate deployments to replay.",
        )
    try:
        decision = router.choose_deployment(
            candidates,
            attempted=fixture.attempted_deployments or None,
            required_capabilities=required,
            strategy="priority",
            scoring_as_of=SCENARIO_CLOCK,
        )
    except NoCapableDeploymentError as error:
        return ObservedOutcome(
            OUTCOME_MODEL_UNAVAILABLE,
            capability_states=capability_states,
            explanation=_refusal_dict(fixture, router, required, OUTCOME_MODEL_UNAVAILABLE, error),
        )
    except NoHealthyDeploymentError as error:
        return ObservedOutcome(
            OUTCOME_ROUTE_UNAVAILABLE,
            capability_states=capability_states,
            explanation=_refusal_dict(fixture, router, required, OUTCOME_ROUTE_UNAVAILABLE, error),
        )
    except NoRemainingDeploymentError as error:
        return ObservedOutcome(
            OUTCOME_EXHAUSTED,
            capability_states=capability_states,
            explanation=_refusal_dict(fixture, router, required, OUTCOME_EXHAUSTED, error),
        )
    return ObservedOutcome(
        OUTCOME_SELECTED,
        deployment=decision.deployment,
        capability_states=capability_states,
        explanation=_explanation_dict(decision),
    )


def run_pack(
    manifest: PackManifest,
    registry: ProviderRegistry,
    *,
    baseline_policy_version: str,
    computed_baseline_sha256_hex: str | None = None,
) -> PackVerdict:
    """Replay every scenario in declared order and verdict the pack.

    Baseline pinning is inherited from T0 ``verdict_for_pack``: an unpinned
    (or tampered) baseline refuses before any verdict is produced. The
    runner never computes a baseline digest itself -- digest inputs are a
    T2/T4 concern; T1 verifies the pin the caller supplies.
    """
    observed: dict[str, ObservedOutcome] = {}
    started = time.perf_counter()
    for fixture in manifest.scenarios:
        observed[fixture.id] = replay_one(fixture, registry)
        if time.perf_counter() - started > MAX_RUN_SECONDS:
            raise PackError(
                "limit",
                f"Pack run exceeded {MAX_RUN_SECONDS:.0f}s budget (PL14-T5-01); refused.",
            )
    return verdict_for_pack(
        manifest,
        baseline_policy_version=baseline_policy_version,
        observed=observed,
        computed_baseline_sha256_hex=computed_baseline_sha256_hex,
    )
