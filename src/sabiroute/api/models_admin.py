"""TBR-19 WP-03 (D3): logical models — one read joining routes and combos.

A client names a logical model (a route or a combo); this answers which
deployments serve it, in policy order, with the radar row's provider, price,
live state and capabilities. Composed, not stored: routes come from
``state.policies``, combos from ``state.combos``, deployment fields from
``_radar_rows``. Nothing here writes, caches or persists.

Two honesty rules, the same the radar keeps:

* an unknown price is ``null`` with ``priced: false``, never ``0``;
* a capability the deployment never declared is ``"unknown"``, not available.

A route and a combo can never share a name at runtime on the same request,
but config does not forbid it; the route wins and the combo is dropped.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from ..security.auth import require_admin_key
from .admin import _state
from .freshness import declare_freshness
from .radar_admin import RADAR_MAX_AGE_SECONDS, _radar_rows

#: Same boundary as every other admin route: the dependency is declared on the
#: router, so a route here cannot be added without it.
router = APIRouter(
    prefix="/admin",
    tags=["admin-models"],
    dependencies=[Depends(require_admin_key)],
)

#: Deployment fields copied verbatim from the radar row (minus the health
#: counters this read does not show).
_RADAR_FIELDS = (
    "upstream_model",
    "provider",
    "priced",
    "input_per_million_tokens",
    "output_per_million_tokens",
    "status",
    "observed",
    "healthy",
    "capabilities",
    "unknown_capabilities",
)

#: A deployment a policy names that has no registry row. Startup validation
#: makes this unreachable; listed rather than dropped so it cannot hide.
_MISSING: dict[str, Any] = {
    "upstream_model": None,
    "provider": None,
    "priced": False,
    "input_per_million_tokens": None,
    "output_per_million_tokens": None,
    "status": "unknown",
    "observed": False,
    "healthy": None,
    "capabilities": {},
    "unknown_capabilities": [],
}


def _deployment_row(index: dict[str, dict[str, Any]], name: str, order: int) -> dict[str, Any]:
    row = index.get(name) or _MISSING
    out: dict[str, Any] = {"order": order, "deployment": name}
    for key in _RADAR_FIELDS:
        out[key] = row.get(key)
    return out


def _logical_models(state: Any) -> list[dict[str, Any]]:
    index = {str(row["deployment"]): row for row in _radar_rows(state)}
    routes = sorted(state.policies.list(), key=lambda p: str(p.name).casefold())
    combos_registry = getattr(state, "combos", None)
    combos = (
        sorted(combos_registry.list(), key=lambda c: str(c.name).casefold())
        if combos_registry is not None
        else []
    )
    route_names = {str(p.name) for p in routes}
    items: list[dict[str, Any]] = []
    for policy in routes:
        items.append(
            {
                "logical_model": policy.name,
                "source": "routes",
                "strategy": policy.strategy,
                "max_attempts": policy.max_attempts,
                "required_capabilities": sorted(
                    capability.value for capability in policy.required_capabilities
                ),
                "deployments": [
                    _deployment_row(index, name, order)
                    for order, name in enumerate(policy.deployments)
                ],
            }
        )
    for combo in combos:
        if combo.name in route_names:
            continue
        items.append(
            {
                "logical_model": combo.name,
                "source": "combos",
                "strategy": combo.strategy,
                "max_attempts": combo.max_attempts,
                "required_capabilities": [],
                "deployments": [
                    _deployment_row(index, name, order)
                    for order, name in enumerate(combo.deployments)
                ],
            }
        )
    return items


@router.get("/models")
async def models(request: Request, response: Response) -> dict[str, Any]:
    """Every logical model and the deployments that serve it, in policy order."""
    declare_freshness(response, RADAR_MAX_AGE_SECONDS)
    items = _logical_models(_state(request))
    return {
        "count": len(items),
        "items": items,
        "definitions": {
            "ordered": "deployments are listed in policy order",
            "price": "unknown price is null, never 0",
            "capability_unknown": "not declared is not available",
        },
    }


__all__ = ["router"]
