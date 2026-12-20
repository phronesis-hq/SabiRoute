"""SCIE-12 self-host hook interfaces for a future control plane (phase 75).

Gate 6 boundary (AGENDA_SETTLEMENT §6): this package defines only Protocols
and self-host no-op implementations. A future control plane may implement
these interfaces; nothing here resolves per-user or group policy,
enforces limits, stores analytics or exposes more than a read-only status.

The interfaces are the only injection points: each is optional on the
services that accept it, defaults to the no-op below, and never changes
request behaviour while it is the default.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable

from ...monitoring.savings_ledger import BUCKETS, DEFAULT_CACHE_READ_MULTIPLIER, PriceTable
from ...monitoring.savings_ledger import aggregate_savings as _aggregate_savings

DEFAULT_AUDIT_CAPACITY = 256


@dataclass(frozen=True, slots=True)
class QuotaDecision:
    """Answer of a quota hook; the self-host default always allows."""

    allowed: bool
    reason: str


@runtime_checkable
class PolicySource(Protocol):
    """Returns the effective policy; the self-host default is platform settings."""

    def effective(self, platform_settings: Mapping[str, Any]) -> Mapping[str, Any]: ...


@runtime_checkable
class RecoveryNamespace(Protocol):
    """Namespace hook for recovery storage; the self-host default is one namespace."""

    def namespace_for(self, scope_id: str | None) -> str | None: ...


@runtime_checkable
class QuotaMeter(Protocol):
    """Cost check hook; the self-host default enforces and stores nothing."""

    def check(self, cost: Any) -> QuotaDecision: ...


@runtime_checkable
class AnalyticsSink(Protocol):
    """Analytics hook; the self-host default discards events."""

    def record(self, event: Mapping[str, Any]) -> None: ...


@runtime_checkable
class AuditTrail(Protocol):
    """Hook-wiring audit hook; bounded in-memory by default."""

    def append(self, event: Mapping[str, Any]) -> None: ...


@runtime_checkable
class SavingsReportSource(Protocol):
    """Read-only per-bucket savings view (buckets never summed)."""

    def report(
        self,
        events: Sequence[Any],
        *,
        prices: PriceTable,
        buckets: Sequence[str] = BUCKETS,
        cache_read_multiplier: Decimal = DEFAULT_CACHE_READ_MULTIPLIER,
        window: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]: ...


class PlatformDefaultsPolicySource:
    """Self-host default: effective policy is a copy of the platform settings."""

    def effective(self, platform_settings: Mapping[str, Any]) -> dict[str, Any]:
        return dict(platform_settings)


class SingleNamespaceRecovery:
    """Self-host default: one namespace (``None``); no extra storage is added."""

    def namespace_for(self, scope_id: str | None) -> None:
        del scope_id
        return None


class AllowAllQuotaMeter:
    """Self-host default: allows everything, stores nothing, enforces nothing."""

    def check(self, cost: Any) -> QuotaDecision:
        del cost
        return QuotaDecision(allowed=True, reason="self_host_unmetered")


class NoOpAnalyticsSink:
    """Self-host default: no metrics store, events are discarded."""

    def record(self, event: Mapping[str, Any]) -> None:
        del event


class BoundedAuditTrail:
    """Bounded in-memory audit log for hook wiring only (never persisted)."""

    def __init__(self, capacity: int = DEFAULT_AUDIT_CAPACITY) -> None:
        self._entries: deque[dict[str, Any]] = deque(maxlen=max(1, capacity))
        self._appended = 0

    def append(self, event: Mapping[str, Any]) -> None:
        self._entries.append(dict(event))
        self._appended += 1

    def entries(self) -> list[dict[str, Any]]:
        return [dict(entry) for entry in self._entries]

    def stats(self) -> dict[str, Any]:
        return {
            "appended": self._appended,
            "retained": len(self._entries),
            "capacity": self._entries.maxlen,
            "persisted": False,
        }


class SelfHostSavingsReportSource:
    """Read-only self-host savings view over ``monitoring/savings_ledger``.

    Gate 9: the three buckets stay separate and are never summed into one
    figure; unknown values stay ``None``; estimate vs provider-reported is
    derived per bucket from the ledger's own contributions (routing and
    compression are estimates, cache is provider-reported) and is ``None``
    when the bucket total is unknown.
    """

    _ESTIMATED = frozenset({"routing", "compression"})
    _PROVIDER_REPORTED = frozenset({"cache"})

    def report(
        self,
        events: Sequence[Any],
        *,
        prices: PriceTable,
        buckets: Sequence[str] = BUCKETS,
        cache_read_multiplier: Decimal = DEFAULT_CACHE_READ_MULTIPLIER,
        window: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        base = _aggregate_savings(
            events,
            prices=prices,
            buckets=buckets,
            cache_read_multiplier=cache_read_multiplier,
            window=window,
        )
        provenance: dict[str, str | None] = {}
        unknown_price: dict[str, dict[str, Any]] = {}
        rows = base.get("keys") or []
        for bucket in base["buckets"]:
            total = base["totals"].get(f"{bucket}_savings")
            if total is None:
                provenance[bucket] = None
            elif bucket in self._PROVIDER_REPORTED:
                provenance[bucket] = "provider_reported"
            elif bucket in self._ESTIMATED:
                provenance[bucket] = "estimate"
            else:
                provenance[bucket] = None
            # Unknown contributions are the rows whose bucket value is None;
            # name why from the ledger's own unpriced counts instead of
            # forwarding a bare unknown_price.
            unknown_rows = [row for row in rows if row.get(f"{bucket}_savings") is None]
            if unknown_rows:
                unpriced = 0
                for row in unknown_rows:
                    counts = row.get("unpriced_requests")
                    if isinstance(counts, Mapping):
                        value = counts.get(bucket)
                        if isinstance(value, int):
                            unpriced += value
                missing = len(unknown_rows) - unpriced
                reasons: list[str] = []
                if unpriced:
                    reasons.append("unpriced_model")
                if missing > 0:
                    reasons.append(
                        "missing_cache_figure" if bucket == "cache" else "unknown_contribution"
                    )
                unknown_price[bucket] = {
                    "rows": len(unknown_rows),
                    "reasons": reasons or ["unknown_contribution"],
                    "value": None,
                }
        return {
            "window": base["window"],
            "enabled": base["enabled"],
            "buckets": list(base["buckets"]),
            "keys": base["keys"],
            "totals": base["totals"],
            "unknown_price": unknown_price,
            "ledger_unknown_price": base.get("unknown_price"),
            "definitions": base["definitions"],
            "provenance": provenance,
            "combined_total": None,
        }


@dataclass(frozen=True)
class ControlPlaneHooks:
    """The six self-host hook slots; defaults are the no-op implementations."""

    policy_source: PolicySource = field(default_factory=PlatformDefaultsPolicySource)
    recovery_namespace: RecoveryNamespace = field(default_factory=SingleNamespaceRecovery)
    quota_meter: QuotaMeter = field(default_factory=AllowAllQuotaMeter)
    analytics_sink: AnalyticsSink = field(default_factory=NoOpAnalyticsSink)
    audit_trail: AuditTrail = field(default_factory=BoundedAuditTrail)
    savings_report: SavingsReportSource = field(default_factory=SelfHostSavingsReportSource)

    def status(self) -> dict[str, Any]:
        slots = (
            ("policy_source", self.policy_source, PlatformDefaultsPolicySource, PolicySource),
            (
                "recovery_namespace",
                self.recovery_namespace,
                SingleNamespaceRecovery,
                RecoveryNamespace,
            ),
            ("quota_meter", self.quota_meter, AllowAllQuotaMeter, QuotaMeter),
            ("analytics_sink", self.analytics_sink, NoOpAnalyticsSink, AnalyticsSink),
            ("audit_trail", self.audit_trail, BoundedAuditTrail, AuditTrail),
            (
                "savings_report",
                self.savings_report,
                SelfHostSavingsReportSource,
                SavingsReportSource,
            ),
        )
        return {
            "self_host_only": True,
            "provider_calls": False,
            "hooks": {
                name: {
                    "implementation": type(hook).__name__,
                    "protocol": proto.__name__,
                    "self_host_default": type(hook) is default,
                }
                for name, hook, default, proto in slots
            },
        }


def _protocol_for(name: str) -> type:
    return {
        "policy_source": PolicySource,
        "recovery_namespace": RecoveryNamespace,
        "quota_meter": QuotaMeter,
        "analytics_sink": AnalyticsSink,
        "audit_trail": AuditTrail,
        "savings_report": SavingsReportSource,
    }[name]
