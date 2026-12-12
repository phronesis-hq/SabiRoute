"""Gateway-side host adapters for the SabiCrew plugin contract.

The plugin (``sabiroute.harness``) consumes only the frozen contract types
in ``sabiroute.harness.host``. This module is the host side of that seam:
it converts between contract types and gateway types (key store, evidence
store, settings), so physical extraction of the plugin severs only this
module (plus the lazy dispatch in ``harness/host.py``).

Nothing here is imported by the plugin package.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .harness.host import (
    CapabilityResolution as ContractResolution,
)
from .harness.host import (
    HarnessPlaneView,
    SeatKeyBudget,
    SeatKeyRateLimit,
    SeatKeyRecord,
)
from .security.keys import (
    ApiKeyBudget,
    ApiKeyRateLimit,
    ApiKeyRecord,
    ApiKeyStore,
    issue_api_key,
)

__all__ = [
    "GatewayEvidenceChecker",
    "GatewayKeyIssuer",
    "configure_standalone",
    "contract_budget",
    "contract_limit",
    "contract_record",
    "plane_view",
]


class GatewayEvidenceChecker:
    """Adapt gateway CapabilityEvidence to the plugin CapabilityChecker."""

    def __init__(self, evidence: Any) -> None:
        self._evidence = evidence

    def resolve(
        self,
        deployment_id: str,
        capability: str,
        *,
        now: datetime | None = None,
    ) -> ContractResolution:
        return ContractResolution.from_any(
            self._evidence.resolve(deployment_id, capability, now=now)
        )


def contract_budget(budget: SeatKeyBudget) -> ApiKeyBudget:
    """Translate a plugin budget to the gateway's stored budget type."""
    return ApiKeyBudget(
        daily_tokens=budget.daily_tokens,
        monthly_tokens=budget.monthly_tokens,
        daily_cost_usd=budget.daily_cost_usd,
        monthly_cost_usd=budget.monthly_cost_usd,
    )


def contract_record(record: ApiKeyRecord) -> SeatKeyRecord:
    """Project a gateway key record onto the plugin contract type."""
    return SeatKeyRecord(
        key_id=record.key_id,
        key_hash=record.key_hash,
        project_id=record.project_id,
        name=record.name,
        created_at=record.created_at,
        revoked_at=record.revoked_at,
        metadata=record.metadata,
        lineage_id=record.lineage_id,
        allowed_models=record.allowed_models,
    )


def contract_limit(limit: SeatKeyRateLimit) -> ApiKeyRateLimit:
    """Translate a plugin rate limit to the gateway's stored limit type."""
    return ApiKeyRateLimit(
        requests_per_minute=limit.requests_per_minute,
        burst_capacity=limit.burst_capacity,
    )


def plane_view(settings: Any) -> HarnessPlaneView:
    """Project gateway harness-plane settings onto the contract view."""
    return HarnessPlaneView.from_settings(settings)


class GatewayKeyIssuer:
    """Adapt the existing API-key store to the H2 KeyIssuer protocol."""

    def __init__(self, store: ApiKeyStore) -> None:
        self.store = store

    def issue_seat_key(
        self,
        *,
        project_id: str,
        name: str,
        allowed_models: tuple[str, ...],
        metadata: dict[str, str],
        now: datetime,
    ) -> tuple[SeatKeyRecord, str]:
        record, secret = issue_api_key(
            self.store,
            project_id=project_id,
            name=name,
            metadata=metadata,
            allowed_models=allowed_models,
        )
        return contract_record(record), secret

    def set_budget(self, key_id: str, budget: SeatKeyBudget) -> bool:
        return self.store.set_budget(key_id, contract_budget(budget))

    def set_rate_limit(self, key_id: str, limit: SeatKeyRateLimit) -> bool:
        return self.store.set_rate_limit(key_id, contract_limit(limit))

    def revoke(self, key_id: str, at: datetime) -> bool:
        return self.store.revoke(key_id, at)


# --- SC-T7-01: standalone distribution adapter ---------------------------
#
# The physically extracted ``sabicrew`` distribution (plugins/sabicrew)
# speaks to this gateway only through ``sabicrew.host_shim`` protocols.
# These adapters implement that shim with the same gateway machinery
# above, so extraction severs exactly: (1) this module's import of the
# distribution, and (2) the lazy dispatch in harness.host.run_seat_cli.

def configure_standalone(settings: Any, *, known_models: Any = ()) -> Any:
    """Inject gateway capabilities into the standalone sabicrew shim.

    Returns the ``ConfiguredHost``. Imported lazily: importing the
    distribution must never happen at plugin import time, and a host
    without the distribution installed simply skips this step.
    """
    import sabicrew.host_shim as shim

    plane = plane_view(settings)
    view = shim.PlaneView(
        enabled=plane.enabled,
        seat_key_ttl_seconds=plane.seat_key_ttl_seconds,
        max_seats_per_project=plane.max_seats_per_project,
        registry_paths=plane.registry_paths,
        seat_messaging_enabled=getattr(plane, "seat_messaging_enabled", False),
        seat_messaging_retention_days=getattr(plane, "seat_messaging_retention_days", 30),
        team_budget_cap_usd=plane.team_budget_cap_usd,
    )
    host = shim.ConfiguredHost(
        plane=view,
        known_models=frozenset(known_models),
    )
    shim.configure(host)
    return host
