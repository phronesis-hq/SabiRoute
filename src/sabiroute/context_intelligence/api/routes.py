"""``GET /internal/context/policies`` — the effective SCIE policy (phase 64).

Admin-authenticated like every other internal read (no new auth logic: the
router reuses ``require_admin_key`` exactly as its neighbours do). It reports
the config block as loaded; it never mutates state. Other §14 endpoints land
with the phase that owns them.
"""

from __future__ import annotations

from typing import Any, cast

from fastapi import APIRouter, Depends, Request

from ...security.auth import require_admin_key
from ..config import (
    KNOWN_OPTIMIZER_NAMES,
    MODE_RESTRICTIVENESS,
    ContextIntelligenceSettings,
)

router = APIRouter(
    tags=["internal-context"],
    dependencies=[Depends(require_admin_key)],
)


def _settings(request: Request) -> ContextIntelligenceSettings:
    gateway = getattr(request.app.state, "gateway", None)
    config = getattr(gateway, "config", None)
    settings = getattr(config, "context_intelligence", None)
    if settings is None:
        # Absent block = disabled, identical to a deployment without SCIE.
        return ContextIntelligenceSettings()
    return cast(ContextIntelligenceSettings, settings)


def effective_policy(settings: ContextIntelligenceSettings) -> dict[str, Any]:
    """The JSON shape of the effective policy; pure, so tests can pin it."""

    return {
        "enabled": settings.enabled,
        "mode": settings.mode.value,
        "fail_open": settings.fail_open,
        "mode_restrictiveness_rank": MODE_RESTRICTIVENESS[settings.mode],
        "budgets": settings.budgets.model_dump(),
        "token_accounting": settings.token_accounting.model_dump(),
        "cache": settings.cache.model_dump(),
        "recovery": settings.recovery.model_dump(mode="json"),
        "safety": settings.safety.model_dump(),
        "optimizers": {
            name: entry.model_dump()
            for name, entry in sorted(settings.optimizers.items())
        },
        "known_optimizer_names": sorted(KNOWN_OPTIMIZER_NAMES),
    }


@router.get("/internal/context/policies")
def context_policies(request: Request) -> dict[str, Any]:
    """Return the effective SCIE policy for this deployment.

    A degraded gateway (startup failure) or an absent config block both
    answer ``enabled: false`` — the honest answer for a disabled deployment.
    """

    return effective_policy(_settings(request))
