"""TBR-19 WP-08 (D4 allowlist): GET /admin/config/summary — is a provider set?

Names and set/empty booleans only. The endpoint never reads an environment
value into the response, never stores one, never logs one and never carries
one in an error detail: the allowlist is the explicit set of keys below, so a
new field cannot appear by accident.

The allowlist (owner-approved 2026-12-22 as the D4 security sign-off):
``providers[].provider``, ``providers[].env_var``, ``providers[].set``,
``flags.*``, ``bind.host``, ``bind.non_loopback_opt_in``, ``config.path``,
``config.loaded``, ``validation``, ``definitions.set``.
"""

from __future__ import annotations

import os
import re
from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from ..config.loader import DEFAULT_CONFIG_PATH, REPO_ROOT
from ..config.remote_access import (
    InsecureBindError,
    non_loopback_allowed,
    resolve_bind_host,
)
from ..security.auth import require_admin_key
from .freshness import declare_freshness

#: Same boundary as every other admin route: the dependency is declared on the
#: router, so a route here cannot be added without it.
router = APIRouter(
    prefix="/admin",
    tags=["admin-config"],
    dependencies=[Depends(require_admin_key)],
)

#: The config is loaded once at startup, so the summary is as fresh as the
#: process; same window the health view declares.
CONFIG_SUMMARY_MAX_AGE_SECONDS = 30

#: An environment-variable NAME (never a value): uppercase, starts with a letter.
_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")

SET_DEFINITION = (
    "true when the named environment variable is present and non-empty; "
    "the value is never read into this response"
)


def _is_set(name: str) -> bool:
    """Boolean presence only. The value is never returned, stored or logged."""
    return bool(os.environ.get(name, "").strip())


def _provider_rows(gateway: Any) -> list[dict[str, Any]]:
    """One row per (provider, env-var name) the loaded config declares.

    A deployment that carries no ``os.environ/NAME`` reference (a keyless
    local deployment, or a literal key) reports ``env_var: null, set: null``
    rather than a guessed name. A literal key is never echoed.
    """
    registry = getattr(gateway, "registry", None)
    if registry is None:
        return []
    pairs: set[tuple[str, str | None]] = set()
    for deployment in registry.list_deployments():
        provider = str(getattr(deployment, "provider", "") or "").strip()
        if not provider:
            continue
        env_name = getattr(deployment, "api_key_env", None)
        if not isinstance(env_name, str) or not _ENV_NAME.match(env_name):
            env_name = None
        pairs.add((provider, env_name))
    return [
        {
            "provider": provider,
            "env_var": env_name,
            "set": _is_set(env_name) if env_name is not None else None,
        }
        for provider, env_name in sorted(
            pairs, key=lambda pair: (pair[0].casefold(), pair[1] or "")
        )
    ]


def _bind() -> dict[str, Any]:
    """The resolved bind posture. Configuration default, not a socket probe."""
    try:
        host: str | None = resolve_bind_host()
    except InsecureBindError:
        host = None
    return {"host": host, "non_loopback_opt_in": non_loopback_allowed()}


def _config_path() -> str:
    try:
        return DEFAULT_CONFIG_PATH.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return "config/config.yaml"


@router.get("/config/summary")
def config_summary(request: Request, response: Response) -> dict[str, Any]:
    """Allowlist-only configuration posture: names, flags and booleans."""
    gateway = getattr(request.app.state, "gateway", None)
    config = getattr(gateway, "config", None)
    console = getattr(config, "console", None)
    playground = getattr(config, "playground", None)
    seat_dashboard = getattr(config, "seat_dashboard", None)
    harness_plane = getattr(config, "harness_plane", None)
    loaded = config is not None
    declare_freshness(response, CONFIG_SUMMARY_MAX_AGE_SECONDS)
    return {
        "providers": _provider_rows(gateway),
        "flags": {
            "writes_enabled": bool(getattr(console, "writes_enabled", False)),
            "playground_enabled": bool(getattr(playground, "enabled", False)),
            "seat_dashboard_enabled": bool(
                getattr(harness_plane, "enabled", False)
                and getattr(seat_dashboard, "enabled", False)
            ),
        },
        "bind": _bind(),
        "config": {"path": _config_path(), "loaded": loaded},
        "validation": "ok" if loaded else "not_available",
        "definitions": {"set": SET_DEFINITION},
    }


__all__ = ["router"]
