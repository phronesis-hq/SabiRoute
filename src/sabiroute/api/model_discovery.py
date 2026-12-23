"""Model discovery for clients (FS-003).

``GET /v1/models`` answers the one question a restricted key needs up front:
which names may it call? The answer is the caller's own allowlist when the key
carries one, and the set of names that resolve today when it does not.
"""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from ..security.auth import require_client_key


def resolvable_models(state: Any) -> list[str]:
    """Every name a request can currently resolve to: deployments, combos, policies."""
    names = [deployment.name for deployment in state.registry.list_deployments()]
    combos = getattr(state, "combos", None)
    if combos is not None:
        names.extend(combo.name for combo in combos.list())
    names.extend(policy.name for policy in state.policies.list())
    return names


def refuse_admin_credential(request: Request) -> None:
    """An admin key is the wrong credential class here, and says so.

    Admin secrets are taken on the admin routes only. Presenting one to a
    client route would otherwise land on a confusing 401 and, worse, could
    read as though the admin key might work with a narrower scope.
    """
    presented = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
    expected = (os.environ.get("SABIROUTE_ADMIN_KEY") or "").strip()
    if expected and presented and presented == expected:
        raise HTTPException(
            status_code=403,
            detail={
                "error": {
                    "message": (
                        "An administrative key is not a client credential. "
                        "Use a SabiRoute API key for this route."
                    ),
                    "type": "wrong_credential_type",
                }
            },
        )


router = APIRouter(tags=["models"])


def model_names_for_identity(state: Any, identity: Any) -> list[str]:
    """The sorted model names one API-key identity may call.

    Shared by ``GET /v1/models`` and the MCP ``gateway.models`` capability so
    both surfaces answer the allowlist question the same way.
    """
    allowed = getattr(identity, "allowed_models", None)
    return sorted(allowed) if allowed is not None else sorted(resolvable_models(state))


def models_payload(state: Any, identity: Any) -> dict[str, Any]:
    """The ``/v1/models`` response body for one identity."""
    return {
        "object": "list",
        "data": [
            {"id": name, "object": "model", "owned_by": "sabiroute"}
            for name in model_names_for_identity(state, identity)
        ],
    }


@router.get(
    "/v1/models",
    dependencies=[Depends(refuse_admin_credential), Depends(require_client_key)],
)
async def list_models(request: Request) -> dict[str, Any]:
    """List the model names this API key may call."""
    state = request.app.state.gateway
    identity = getattr(request.state, "api_identity", None)
    return models_payload(state, identity)
