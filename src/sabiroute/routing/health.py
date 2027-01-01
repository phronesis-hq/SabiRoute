from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from ..monitoring.signals_store import InMemoryBackend, SignalsBackend


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class DeploymentHealth:
    model_name: str
    # None means "never measured". A cold start registers each deployment in
    # this unobserved state; the console must render it unknown, not healthy.
    healthy: bool | None = None
    consecutive_failures: int = 0
    total_successes: int = 0
    total_failures: int = 0
    last_success: datetime | None = None
    last_failure: datetime | None = None
    # A4: the classified reason for the most recent failure (CLAUDE.md §7
    # vocabulary: timeout, transport, auth, rate_limit, server, client,
    # provider_unavailable). None means either no failure or an unclassified
    # one; the console renders both as "unclassified", never as a guess.
    last_failure_class: str | None = None
    cooldown_until: datetime | None = None
    scoring_events: list[tuple[datetime, bool]] = field(default_factory=list, repr=False)

    def is_available(self) -> bool:
        # None (never measured) is available: routing must not refuse a
        # deployment merely because it has not been tried yet. Only an explicit
        # False (a tripped health gate) can make it unavailable.
        if self.healthy is False:
            if self.cooldown_until is None:
                return False

            if utc_now() < self.cooldown_until:
                return False

        return True


@dataclass
class HealthRegistry:
    deployments: dict[str, DeploymentHealth] = field(default_factory=dict)
    failure_threshold: int = 3
    cooldown_seconds: int = 30
    state_scope_id: str = field(default_factory=lambda: str(uuid4()))
    backend: SignalsBackend = field(
        default_factory=InMemoryBackend, repr=False, compare=False
    )
    # FS-002: notified once per cooldown *entry*, never once per failed
    # request. Edge-triggered, so a deployment that keeps failing in cooldown
    # does not emit one webhook per attempt.
    on_cooldown: Callable[[str, str | None], None] | None = field(
        default=None, repr=False, compare=False
    )

    _NON_PROVIDER_FAILURE_CLASSES = frozenset(
        {
            "client",
            "auth",
            "client_cancelled",
            "deadline_exceeded",
        }
    )

    def __post_init__(self) -> None:
        # Hydrate observations that survived a restart. Cooldown state
        # (healthy / consecutive_failures / cooldown_until) is deliberately not
        # restored: a restart still grants one fresh failure budget, exactly as
        # it did before signals were persisted.
        for model_name, events in self.backend.load_health().items():
            if not events:
                continue
            health = self.deployments.setdefault(
                model_name,
                DeploymentHealth(model_name=model_name),
            )
            health.scoring_events.extend(events)
            health.scoring_events.sort(key=lambda item: item[0])
            successes = sum(1 for _, success in events if success)
            health.total_successes += successes
            health.total_failures += len(events) - successes
            success_times = [
                observed_at for observed_at, success in events if success
            ]
            failure_times = [
                observed_at for observed_at, success in events if not success
            ]
            if success_times:
                health.last_success = max(success_times)
            if failure_times:
                health.last_failure = max(failure_times)

    def register(self, model_name: str) -> None:
        self.deployments.setdefault(
            model_name,
            DeploymentHealth(model_name=model_name),
        )

    def mark_success(self, model_name: str) -> None:
        self.register(model_name)

        health = self.deployments[model_name]

        health.healthy = True
        health.consecutive_failures = 0
        health.total_successes += 1
        observed_at = utc_now()
        health.last_success = observed_at
        health.scoring_events.append((observed_at, True))
        health.cooldown_until = None
        self.backend.append_health(model_name, observed_at, True)

    def mark_failure(self, model_name: str, failure_class: str | None = None) -> None:
        if failure_class in self._NON_PROVIDER_FAILURE_CLASSES:
            return

        self.register(model_name)

        health = self.deployments[model_name]

        health.total_failures += 1
        health.consecutive_failures += 1
        observed_at = utc_now()
        health.last_failure = observed_at
        if failure_class:
            health.last_failure_class = failure_class
        health.scoring_events.append((observed_at, False))
        self.backend.append_health(model_name, observed_at, False)

        if health.consecutive_failures >= self.failure_threshold:
            entering = health.healthy is not False
            health.healthy = False
            health.cooldown_until = utc_now() + timedelta(seconds=self.cooldown_seconds)
            if entering and self.on_cooldown is not None:
                # FS-002 edge trigger: only the transition into cooldown.
                self.on_cooldown(model_name, health.last_failure_class)

    def available(self, model_name: str) -> bool:
        self.register(model_name)

        health = self.deployments[model_name]

        if not health.is_available():
            return False

        if health.healthy is False:
            # Cooldown expired: enter half-open state and grant a fresh
            # failure budget instead of re-tripping on the first error.
            health.healthy = True
            health.consecutive_failures = 0
            health.cooldown_until = None

        return True

    def scoring_observation(
        self, model_name: str, as_of: datetime | None = None
    ) -> tuple[int, int, datetime | None]:
        health = self.deployments.get(model_name)
        if health is None:
            return 0, 0, None
        events = health.scoring_events
        if as_of is not None:
            events = [event for event in events if event[0] <= as_of]
        successes = sum(1 for _, success in events if success)
        failures = len(events) - successes
        observed = [timestamp for timestamp, _ in events]
        return (
            successes,
            failures,
            max(observed) if observed else None,
        )

    def snapshot(self) -> dict[str, dict[str, bool | int | float | str | datetime | None]]:
        # `observed` is the honesty bit: false means no success or failure has
        # ever been recorded for this deployment, so `healthy` is None (unknown)
        # rather than a claim. The console renders unobserved entries as
        # unknown, never "up".
        out: dict[str, dict[str, bool | int | float | str | datetime | None]] = {}
        now = utc_now()
        for name, health in self.deployments.items():
            observed = bool(health.total_successes or health.total_failures)
            remaining: float | None = None
            if health.cooldown_until is not None:
                remaining = max(0.0, (health.cooldown_until - now).total_seconds())
            out[name] = {
                "healthy": health.healthy,
                "observed": observed,
                "available": health.is_available(),
                "consecutive_failures": health.consecutive_failures,
                "total_successes": health.total_successes,
                "total_failures": health.total_failures,
                "last_success": health.last_success,
                "last_failure": health.last_failure,
                "last_failure_class": health.last_failure_class,
                "cooldown_until": health.cooldown_until,
                "cooldown_remaining_seconds": remaining,
            }
        return out
