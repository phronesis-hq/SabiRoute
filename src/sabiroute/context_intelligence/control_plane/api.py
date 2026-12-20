"""SCIE-12 admin route: read-only self-host hook status.

``GET /internal/control/hooks`` behind ``require_admin_key``. It reports which
hooks are wired and whether each is the self-host no-op default. There are no
mutation routes and no provider calls.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ...security.auth import require_admin_key
from .hooks import ControlPlaneHooks

router = APIRouter(
    prefix="/internal/control",
    tags=["scie-control-plane"],
    dependencies=[Depends(require_admin_key)],
)


def resolve_hooks(request: Request) -> ControlPlaneHooks:
    explicit: ControlPlaneHooks | None = getattr(request.app.state, "control_plane_hooks", None)
    if explicit is not None:
        return explicit
    cached: ControlPlaneHooks | None = getattr(request.app.state, "_scie_control_plane_hooks", None)
    if cached is not None:
        return cached
    hooks = ControlPlaneHooks()
    request.app.state._scie_control_plane_hooks = hooks
    return hooks


@router.get("/hooks")
def hooks_status(request: Request) -> dict[str, Any]:
    return resolve_hooks(request).status()
