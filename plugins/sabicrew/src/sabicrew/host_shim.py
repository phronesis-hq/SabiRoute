"""Seam 2, plugin side: host protocols injected by the gateway adapter.

The gateway implements these (``sabiroute.seat_host.GatewayKeyIssuer``,
``GatewayEvidenceChecker``, ``plane_view``) and hands instances to
:func:`sabicrew.configure`. The plugin never imports gateway modules;
until the gateway calls ``configure`` the CLI refuses closed with
``host_not_configured`` instead of silently degrading.

Shape parity with the contract types in ``sabiroute.harness.host`` is
by value (same field names), exactly like ``SeatKeyBudget`` there.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

__all__ = [
    "ConfiguredHost",
    "HostNotConfigured",
    "PlaneView",
    "SeatKeyRecord",
    "configure",
    "configured_host",
]


class HostNotConfigured(RuntimeError):
    """Raised when a host-dependent verb runs before configure()."""


@dataclass(frozen=True, slots=True)
class SeatKeyRecord:
    """Plugin-side projection of an issued seat key (no secret material)."""

    key_id: str
    key_hash: str
    project_id: str
    name: str
    created_at: datetime
    revoked_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    lineage_id: str | None = None
    allowed_models: tuple[str, ...] = ()


@dataclass
class PlaneView:
    """Plugin-side projection of harness-plane settings (knobs only)."""

    enabled: bool = False
    seat_key_ttl_seconds: int = 3600
    max_seats_per_project: int = 20
    registry_paths: tuple[str, ...] = ()
    seat_messaging_enabled: bool = False
    seat_messaging_retention_days: int = 30
    team_budget_cap_usd: float | None = None
    state_dir: Path | None = None
    project_dir: Path | None = None
    gateway_url: str = "http://127.0.0.1:8000"


class KeyIssuer(Protocol):
    """Issue one seat key; returns (record, plaintext secret)."""

    def issue_seat_key(
        self,
        *,
        project_id: str,
        name: str,
        allowed_models: tuple[str, ...],
        metadata: dict[str, str],
        now: datetime,
    ) -> tuple[SeatKeyRecord, str]: ...


class EvidenceChecker(Protocol):
    """Resolve capability evidence for a deployment/capability pair."""

    def resolve(
        self, deployment_id: str, capability: str, *, now: datetime | None = None
    ) -> Any: ...


@dataclass(frozen=True)
class ConfiguredHost:
    """Everything the plugin needs from its host, injected at startup."""

    plane: PlaneView
    keys: KeyIssuer | None = None
    evidence: EvidenceChecker | None = None
    known_models: frozenset[str] = frozenset()


_HOST: ConfiguredHost | None = None


def configure(host: ConfiguredHost) -> None:
    """Inject the host. Called by the gateway adapter at CLI startup."""
    global _HOST
    _HOST = host


def configured_host() -> ConfiguredHost:
    """Return the injected host, or refuse closed (never a silent default)."""
    if _HOST is None:
        raise HostNotConfigured(
            "sabicrew host not configured: the gateway adapter must call "
            "sabicrew.host_shim.configure() before host-dependent verbs run"
        )
    return _HOST
