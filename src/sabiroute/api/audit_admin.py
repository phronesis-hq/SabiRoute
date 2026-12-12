"""P-6 (phase 54) slice 3 — the admin audit trail: middleware and read route.

The middleware observes admin writes and appends one row each; the route
reads the trail back. Both are off unless ``SABIROUTE_ADMIN_AUDIT`` is set,
so an unconfigured deployment behaves exactly as before.

The middleware never stores a body: it digests the request and response
bytes and keeps only the digests. It also never fails the request it
observes — an audit fault is swallowed, because a broken audit trail must
not take the admin surface down with it.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from fastapi import APIRouter, Depends, Request

from ..security.audit import (
    AuditTrail,
    credential_digest,
    is_audited,
    record_admin_write,
    summarise,
)
from ..security.auth import require_admin_key

#: The environment flag that turns auditing on. Off by default (D-P6-C is
#: accepted, but the trail is opt-in until an owner enables it).
AUDIT_ENV = "SABIROUTE_ADMIN_AUDIT"


def audit_enabled(
    environ: Mapping[str, str] | None = None, config: Any = None
) -> bool:
    """Phase 54: enabled by env opt-in OR gateway config ``audit.enabled``."""
    source = os.environ if environ is None else environ
    if (source.get(AUDIT_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}:
        return True
    audit_cfg = getattr(config, "audit", None) if config is not None else None
    return bool(getattr(audit_cfg, "enabled", False))




def _bearer(scope: Any) -> str | None:
    for name, value in scope.get("headers") or ():
        if name.lower() == b"authorization":
            text = value.decode("latin-1")
            if text.lower().startswith("bearer "):
                token: str = text[7:].strip()
                return token
            return None
    return None


class AdminAuditMiddleware:
    """Append one audit row per admin write. Pure ASGI; never fails a request."""

    def __init__(self, app: Any, *, trail: AuditTrail | None = None) -> None:
        self.app = app
        self.trail = trail if trail is not None else AuditTrail()

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        method = str(scope.get("method", "GET"))
        path = str(scope.get("path", ""))
        if not is_audited(method, path):
            await self.app(scope, receive, send)
            return

        request_chunks: list[bytes] = []
        response_chunks: list[bytes] = []
        status_holder: dict[str, int] = {}

        async def receive_with_capture() -> Any:
            message = await receive()
            if message.get("type") == "http.request":
                body = message.get("body") or b""
                if body:
                    request_chunks.append(body)
            return message

        async def send_with_capture(message: Any) -> None:
            if message.get("type") == "http.response.start":
                status_holder["status"] = int(message.get("status", 0))
            elif message.get("type") == "http.response.body":
                body = message.get("body") or b""
                if body:
                    response_chunks.append(body)
            await send(message)

        try:
            await self.app(scope, receive_with_capture, send_with_capture)
        finally:
            try:
                record_admin_write(
                    self.trail,
                    method=method,
                    path=path,
                    status=status_holder.get("status", 0),
                    actor_role=_role_for(scope),
                    actor_digest=credential_digest(_bearer(scope)),
                    request_body=b"".join(request_chunks),
                    response_body=b"".join(response_chunks),
                )
            except Exception:
                # A broken audit trail must never fail the write it observed.
                pass


def _role_for(scope: Any) -> str:
    """The role the request carried, as the auth layer resolved it.

    The auth dependency stores the resolved role on the request state; when
    it is absent (an unauthenticated or refused request) the row says
    ``unauthenticated`` rather than guessing a role.
    """
    state = scope.get("state") or {}
    role = state.get("admin_role") if isinstance(state, dict) else None
    return str(role) if role else "unauthenticated"


router = APIRouter(
    tags=["admin-audit"],
    dependencies=[Depends(require_admin_key)],
)


def _trail(request: Request) -> AuditTrail | None:
    return getattr(request.app.state, "audit_trail", None)


@router.get("/admin/audit")
def audit_entries(request: Request) -> dict[str, Any]:
    """Every audit row, oldest first, plus counts. Never a body or a secret."""
    trail = _trail(request)
    if trail is None:
        return {"enabled": False, "entries": [], "summary": None, "status": None}
    entries = trail.entries()
    return {
        "enabled": True,
        "entries": [entry.as_dict() for entry in entries],
        "summary": summarise(entries),
        "status": trail.status(),
    }


@router.get("/admin/audit/status")
def audit_status(request: Request) -> dict[str, Any]:
    """Counts only: how many rows, how many superseded, the bound."""
    trail = _trail(request)
    if trail is None:
        return {"enabled": False}
    return {"enabled": True, **trail.status()}


__all__ = [
    "AUDIT_ENV",
    "AdminAuditMiddleware",
    "audit_enabled",
    "router",
]
