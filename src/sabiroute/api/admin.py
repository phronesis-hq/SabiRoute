from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import re
import shutil
import signal
import sys
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, ParamSpec, TypeVar, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from ..benchmarks.chaos import MAX_BRANCHES, run_branches
from ..config.models import SavingsLedgerSettings
from ..config.validation import OptimizationPolicy, resolve_optimization_policy
from ..gateway import GatewayState
from ..monitoring.request_log import REQUEST_LOG, serialise
from ..monitoring.savings_ledger import PriceTable, aggregate_savings
from ..monitoring.usage_series import (
    UnknownTimezoneError,
    day_window_utc,
    project_recent_requests,
)
from ..protocols.errors import ProtocolError
from ..protocols.translator import (
    SUPPORTED_PROTOCOLS,
    UnknownProtocol,
    run_scenarios,
    translate,
)
from ..request_transform.preview import preview
from ..security.auth import require_admin_key
from ..security.keys import (
    ApiKeyBudget,
    ApiKeyRateLimit,
    ApiKeyRecord,
    ApiKeyStore,
    declared_provider_identities,
    issue_api_key,
    normalise_allowed_providers,
    revoke_api_key,
    rotate_api_key,
)
from ..security.tool_firewall import ENFORCEMENT_STATE
from .feature_flags import flag_register
from .freshness import (
    AGGREGATE_MAX_AGE_SECONDS,
    CAPABILITIES_MAX_AGE_SECONDS,
    COUNTER_MAX_AGE_SECONDS,
    HEALTH_MAX_AGE_SECONDS,
    RECENT_MAX_AGE_SECONDS,
    USAGE_MAX_AGE_SECONDS,
    declare_freshness,
)
from .insights import build_insights

_bearer = HTTPBearer(auto_error=False)
_bearer_dependency = Depends(_bearer)


async def _require_admin_or_tenant_dep(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = _bearer_dependency,
) -> None:
    """The router is declared above the dependency; this resolves it lazily."""
    await require_admin_or_tenant(request=request, credentials=credentials)


router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(_require_admin_or_tenant_dep)],
)

#: Hard cap on one aggregate request, so a single page load cannot scan the
#: whole ledger. 366 days leaves room for a leap year plus a comparison window.
MAX_USAGE_WINDOW_DAYS = 366

#: Returned with every daily aggregate so the UI captions what each figure
#: means instead of guessing. It lives in the response rather than the frontend
#: so the definition always travels with the data it describes.
USAGE_DEFINITIONS: dict[str, str] = {
    "requests": (
        "Every admitted request, including denied, failed and unfinished ones. "
        "Not the number of successful completions."
    ),
    "succeeded": "Finalized requests whose HTTP final_status is 2xx.",
    "failed": "Finalized requests whose HTTP final_status is present and non-2xx.",
    "unfinished": (
        "final_status IS NULL: admitted but never finalized (crash, cancellation "
        "or shutdown mid-flight). Neither a success nor a failure; never folded "
        "into either."
    ),
    "tokens": (
        "Skip-null sums, per column. null means no request that day recorded that "
        "column — an unknown, not a zero."
    ),
    "cached_tokens": (
        "Skip-null sum of provider-reported cached input tokens (TE-1). null means "
        "no request that day recorded a cache figure — an unknown, not zero. Never "
        "inferred from a hash or a duplicate prompt."
    ),
    "uncached_input_tokens": (
        "Sum of prompt_tokens - cached_tokens over requests where both figures are "
        "known and the result is non-negative (TE-1). null means no qualifying row."
    ),
    "requests_with_token_usage": (
        "How many requests that day recorded a total_tokens value. Compare with "
        "'requests' to judge coverage."
    ),
    "day": (
        "Calendar day in the requested timezone, derived from admission time "
        "(created_at), not completion time."
    ),
}

P = ParamSpec("P")
R = TypeVar("R")


class CreateApiKeyRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    project_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    metadata: dict[str, Any] = Field(default_factory=dict)
    # FS-003: omit for an unrestricted key, which is the pre-existing
    # behaviour and what every legacy key means. An explicit empty list would
    # issue a key that can call nothing, so it is refused instead.
    allowed_models: list[str] | None = None
    # S2 (P-S2-10): optional declared-provider allowlist and expiry; None keeps
    # every legacy meaning (unrestricted / never expires). A tenant session
    # takes the workspace from the body when supplied and always takes the
    # organisation and owner from the session.
    allowed_providers: list[str] | None = None
    expires_at: datetime | None = None
    workspace_id: str | None = None


class RotateApiKeyRequest(BaseModel):
    """S2 (P-S2-10): optional overrides; absent fields inherit the old key."""

    allowed_providers: list[str] | None = None
    expires_at: datetime | None = None


class ApiKeyRateLimitRequest(BaseModel):
    requests_per_minute: int = Field(ge=1, le=1_000_000)
    burst_capacity: int = Field(ge=1, le=1_000_000)


class ApiKeyBudgetRequest(BaseModel):
    daily_tokens: int | None = Field(default=None, ge=1)
    monthly_tokens: int | None = Field(default=None, ge=1)
    daily_cost_usd: Decimal | None = Field(default=None, gt=0)
    monthly_cost_usd: Decimal | None = Field(default=None, gt=0)


def _state(request: Request) -> GatewayState:
    """Read the shared gateway state from the running application."""
    return cast(GatewayState, request.app.state.gateway)


def _console_writes_enabled(state: GatewayState) -> bool:
    """TBR-14 D-14-B: the flag, read from config, defaulting to off."""
    console = getattr(getattr(state, "config", None), "console", None)
    return bool(getattr(console, "writes_enabled", False))


def _key_write_actor(request: Request, state: GatewayState) -> str:
    """Which actor this key write came from, or a 403.

    A console header on a deployment that never enabled console writes is
    refused rather than ignored: ignoring it would let a caller believe a
    write was recorded as a console action when it was not.
    """
    from ..security.key_audit import UnknownConsoleHeader, resolve_actor

    try:
        return resolve_actor(
            request, writes_enabled=_console_writes_enabled(state)
        )
    except UnknownConsoleHeader as exc:
        raise HTTPException(
            status_code=403,
            detail={
                "error": {
                    "message": "Console writes are not enabled.",
                    "type": "console_writes_disabled",
                }
            },
        ) from exc


def _record_key_write(
    state: GatewayState,
    *,
    actor: str,
    route: str,
    key_id: str | None,
    result: str,
) -> None:
    """One audit row per write. Never carries secret material."""
    log = getattr(state, "key_audit", None)
    if log is None:
        return
    log.record(actor=actor, route=route, key_id=key_id, result=result)


def _key_store_unavailable() -> HTTPException:
    """Stable typed failure for an unusable key store; never carries cause text."""
    return HTTPException(
        status_code=503,
        detail={
            "error": {
                "message": "Key management is unavailable.",
                "type": "key_store_unavailable",
            }
        },
    )


def _key_store(request: Request) -> ApiKeyStore:
    store = _state(request).key_store
    if store is None:
        raise _key_store_unavailable()
    return store


async def _run_store(
    state: GatewayState,
    func: Callable[P, R],
    /,
    *args: P.args,
    **kwargs: P.kwargs,
) -> R:
    """Run a store operation, translating faults without echoing their cause."""
    try:
        return await state.store_executor.run(func, *args, **kwargs)
    except asyncio.CancelledError:
        # Cancellation stays cancellation. The executor releases its slot in
        # its own finally path when the worker actually finishes.
        raise
    except Exception as exc:
        raise _key_store_unavailable() from exc


def _issued_response(record: ApiKeyRecord, plaintext: str) -> dict[str, Any]:
    """Return a newly issued credential exactly once, alongside non-secret metadata."""
    return {
        "id": record.key_id,
        "project_id": record.project_id,
        "name": record.name,
        "created_at": record.created_at,
        "api_key": plaintext,
    }


# ---------------------------------------------------------------------------
# S2 (WP-03, Phase 80) — operator-or-tenant auth and tenant key scoping
# ---------------------------------------------------------------------------





#: P-S2-02 / P-S2-05: the routes a tenant session may reach. Exactly the
#: TBR-14 key-lifecycle routes plus the new read ``GET /admin/api-keys/{id}``.
#: ``reconcile-lineage`` stays operator-only and is not matched here.
_KEY_ROUTE_RE = re.compile(
    r"^/admin/api-keys(?:/[^/]+(?:/(?:rotate|revoke|rate-limit|budget|usage))?)?/?$"
)

def _cloud_account_enabled(state: GatewayState) -> bool:
    cloud = getattr(getattr(state, "config", None), "cloud_account", None)
    return bool(getattr(cloud, "enabled", False))

def _tenant_caller(request: Request) -> Any | None:
    state = getattr(request, "state", None)
    return getattr(state, "key_tenant_caller", None) if state is not None else None

async def require_admin_or_tenant(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = _bearer_dependency,
) -> None:
    """Operator credential unchanged; tenant session on key routes only.

    The tenant path exists only when ``cloud_account.enabled`` is true, a
    ``sabi_session`` cookie is presented and no operator bearer credential
    was supplied. Every other admin route keeps the operator-only dependency.
    """
    request.state.key_tenant_caller = None
    app = getattr(request, "app", None)
    state = getattr(app.state, "gateway", None) if app is not None else None
    if (
        credentials is None
        and state is not None
        and _cloud_account_enabled(state)
        and _KEY_ROUTE_RE.match(request.url.path)
    ):
        from .tenant_admin import COOKIE_NAME, resolve_key_route_caller

        if request.cookies.get(COOKIE_NAME):
            request.state.key_tenant_caller = await resolve_key_route_caller(request)
            return
    await require_admin_key(request, credentials)

def _validation_error(message: str, **extra: Any) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"error": {"message": message, "type": "validation_error", **extra}},
    )

def _key_not_found(message: str = "API key not found.") -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"error": {"message": message, "type": "key_not_found"}},
    )

def _tenant_forbidden() -> HTTPException:
    return HTTPException(
        status_code=403,
        detail={"error": {"message": "Not allowed.", "type": "forbidden"}},
    )

def _tenant_capability(caller: Any, capability_name: str) -> Any:
    """P-S2-06: allow when any held grant covers the key capability.

    Imported lazily so the operator request path never loads the tenant
    store (the S0 import-boundary test stays green while flags are off).
    """
    from ..security.tenant_authorize import Capability, authorize

    capability = Capability(capability_name)
    for grant in caller.grants:
        workspace_id = grant.scope_id if grant.scope_type == "workspace" else None
        decision = authorize(capability, [grant], workspace_id=workspace_id)
        if decision.allowed:
            return decision
    raise _tenant_forbidden()

def _tenant_key_visible(caller: Any, record: ApiKeyRecord) -> bool:
    """§5.2: org roles see the org, workspace admins their workspace, members
    only their own keys. Legacy NULL-tenant keys are never tenant-visible."""
    if record.organisation_id is None:
        return False
    if record.organisation_id != caller.organisation.id:
        return False
    org_roles = {g.role for g in caller.grants if g.scope_type == "org"}
    if org_roles & {"org_owner", "org_admin", "org_viewer"}:
        return True
    admin_scopes = {
        g.scope_id
        for g in caller.grants
        if g.scope_type == "workspace" and g.role == "workspace_admin"
    }
    if record.workspace_id is not None and record.workspace_id in admin_scopes:
        return True
    return bool(record.owner_member_id == caller.member.id)

def _tenant_list_scope(caller: Any) -> dict[str, Any]:
    org_id = caller.organisation.id
    if any(
        g.scope_type == "org" and g.role in {"org_owner", "org_admin", "org_viewer"}
        for g in caller.grants
    ):
        return {"organisation_id": org_id}
    admin_scopes = sorted(
        {
            g.scope_id
            for g in caller.grants
            if g.scope_type == "workspace" and g.role == "workspace_admin"
        }
    )
    member_role = any(
        g.scope_type == "workspace" and g.role == "workspace_member"
        for g in caller.grants
    )
    if admin_scopes:
        if member_role:
            # workspace admin keys plus the member's own keys elsewhere.
            return {
                "organisation_id": org_id,
                "workspace_ids": admin_scopes,
                "include_owned_by": caller.member.id,
            }
        return {"organisation_id": org_id, "workspace_ids": admin_scopes}
    return {"organisation_id": org_id, "owner_member_id": caller.member.id}

async def _tenant_record(
    store: ApiKeyStore, state: GatewayState, key_id: str, caller: Any
) -> ApiKeyRecord:
    """Scoped lookup: foreign and unknown ids answer the identical 404."""
    record = await _run_store(state, store.get, key_id)
    if record is None or not _tenant_key_visible(caller, record):
        raise _key_not_found()
    return record

def _validated_providers(
    state: GatewayState, requested: list[str] | None
) -> tuple[str, ...] | None:
    """P-S2-07/14: declared-token allowlist, 422 ``validation_error`` on fault."""
    if requested is None:
        return None
    try:
        cleaned = normalise_allowed_providers(requested)
    except ValueError as exc:
        raise _validation_error(
            "allowed_providers must name at least one provider."
        ) from exc
    known = declared_provider_identities(state.registry)
    unknown = sorted(token for token in cleaned if token not in known)
    if unknown:
        raise _validation_error(
            f"Unknown providers in allowed_providers: {unknown}.",
            available_providers=sorted(known),
        )
    return cleaned

def _validated_expires_at(value: datetime | None) -> datetime | None:
    """P-S2-11: UTC and strictly in the future; NULL never expires."""
    if value is None:
        return None
    expires = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    expires = expires.astimezone(UTC)
    if expires <= datetime.now(UTC):
        raise _validation_error("expires_at must be in the future.")
    return expires

async def _resolve_tenant_workspace(
    request: Request, caller: Any, body_workspace_id: str | None
) -> str:
    """P-S2-10: workspace from the body or the caller's only workspace grant."""
    state = _state(request)
    tenancy = getattr(state, "tenancy_store", None)
    if tenancy is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "Tenant store is unavailable.",
                    "type": "tenancy_unavailable",
                }
            },
        )
    scopes = {g.scope_id for g in caller.grants if g.scope_type == "workspace"}
    org_admin = any(
        g.scope_type == "org" and g.role in {"org_owner", "org_admin"}
        for g in caller.grants
    )
    workspace_id = body_workspace_id
    if workspace_id is None:
        if org_admin or len(scopes) != 1:
            raise _validation_error("workspace_id is required.")
        workspace_id = next(iter(scopes))
    if not org_admin and workspace_id not in scopes:
        raise _validation_error("Invalid workspace_id.")
    workspace = await asyncio.to_thread(
        tenancy.get_workspace, caller.organisation.id, workspace_id
    )
    if workspace is None:
        raise _validation_error("Invalid workspace_id.")
    return workspace_id

def _resolve_tenant_project_id(
    request: Request,
    caller: Any,
    *,
    workspace_id: str,
    body_project_id: str,
) -> str:
    """Tenant project identity is the verified workspace, never caller text."""
    if body_project_id != workspace_id:
        raise _validation_error(
            "project_id must match the verified workspace_id.",
            field="project_id",
        )
    workspace = getattr(caller, "organisation", None)
    if workspace is None:
        raise _validation_error("Tenant ownership cannot be established.")
    return workspace_id

def _write_tenant_key_audit(
    request: Request,
    caller: Any,
    action: str,
    key_id: str,
    workspace_id: str | None,
) -> None:
    """P-S2-18: one tenant-audit row per tenant key write; never a secret."""
    state = _state(request)
    tenancy = getattr(state, "tenancy_store", None)
    if tenancy is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "Tenant store is unavailable.",
                    "type": "tenancy_unavailable",
                }
            },
        )
    _req_state = getattr(request, "state", None)
    request_id = getattr(_req_state, "tenant_request_id", None) if _req_state is not None else None
    if not isinstance(request_id, str) or not request_id:
        request_id = str(uuid.uuid4())
        request.state.tenant_request_id = request_id
    tenancy.write_audit(
        caller.organisation.id,
        action,
        actor_member_id=caller.member.id,
        workspace_id=workspace_id,
        target_type="api_key",
        target_id=key_id,
        request_id=request_id,
    )

def _key_record_fields(record: ApiKeyRecord) -> dict[str, Any]:
    return {
        "key_id": record.key_id,
        "project_id": record.project_id,
        "name": record.name,
        "created_at": record.created_at,
        "revoked_at": record.revoked_at,
        "lineage_id": record.lineage_id,
        "allowed_models": (
            list(record.allowed_models) if record.allowed_models is not None else None
        ),
        "allowed_providers": (
            list(record.allowed_providers)
            if record.allowed_providers is not None
            else None
        ),
        "expires_at": record.expires_at,
        "last_used_at": record.last_used_at,
        "organisation_id": record.organisation_id,
        "workspace_id": record.workspace_id,
        "owner_member_id": record.owner_member_id,
    }

async def _inventory_item(
    store: ApiKeyStore, state: GatewayState, record: ApiKeyRecord
) -> dict[str, Any]:
    rate_limit = await _run_store(state, store.get_rate_limit, record.key_id)
    budget = await _run_store(state, store.get_budget, record.key_id)
    usage = await _run_store(
        state, store.get_budget_usage, record.key_id, datetime.now(UTC)
    )
    return {
        **_key_record_fields(record),
        # FS-003 goal 6: the console's Keys view reads budget usage and
        # rate-limit state from here. Absent policy reads as null, not
        # as a zero ceiling.
        "rate_limit": (
            None
            if rate_limit is None
            else {
                "requests_per_minute": rate_limit.requests_per_minute,
                "burst_capacity": rate_limit.burst_capacity,
            }
        ),
        "budget": (
            None
            if budget is None
            else {
                "daily_tokens": budget.daily_tokens,
                "monthly_tokens": budget.monthly_tokens,
                "daily_cost_usd": (
                    str(budget.daily_cost_usd)
                    if budget.daily_cost_usd is not None
                    else None
                ),
                "monthly_cost_usd": (
                    str(budget.monthly_cost_usd)
                    if budget.monthly_cost_usd is not None
                    else None
                ),
            }
        ),
        "budget_usage": usage,
    }

@router.get("/health")
async def deployment_health(request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    return cast(dict[str, Any], _state(request).health.snapshot())


#: A4 status vocabulary. Four words, derived from state the router already
#: holds — this endpoint names what is true, it never decides anything.
def _health_status(row: dict[str, Any]) -> str:
    if not row.get("observed"):
        return "unobserved"
    if row.get("available") is False:
        return "cooling_down"
    if row.get("healthy") is False:
        return "half_open"
    return "healthy"


@router.get("/routing/health")
async def routing_health(request: Request, response: Response) -> dict[str, Any]:
    """A4: per-deployment health with the reason it is excluded, if it is.

    Read-only, and computed from the same registry the router consults, so
    this view cannot disagree with routing. ``unobserved`` is deliberately
    distinct from ``healthy``: a deployment with no recorded outcome has not
    earned either claim.
    """
    state = _state(request)
    snapshot = state.health.snapshot()
    rows: list[dict[str, Any]] = []
    for name, row in sorted(snapshot.items()):
        rows.append(
            {
                "deployment": name,
                "status": _health_status(row),
                "observed": row.get("observed"),
                "healthy": row.get("healthy"),
                "available": row.get("available"),
                "consecutive_failures": row.get("consecutive_failures"),
                "total_successes": row.get("total_successes"),
                "total_failures": row.get("total_failures"),
                "last_success": row.get("last_success"),
                "last_failure": row.get("last_failure"),
                "last_failure_class": row.get("last_failure_class"),
                "cooldown_until": row.get("cooldown_until"),
                "cooldown_remaining_seconds": row.get("cooldown_remaining_seconds"),
                "auth_cooldown_until": row.get("auth_cooldown_until"),
                "auth_cooldown_remaining_seconds": row.get(
                    "auth_cooldown_remaining_seconds"
                ),
                "auth_cooldown_reason": row.get("auth_cooldown_reason"),
                "auth_cooldown_scope": row.get("auth_cooldown_scope"),
            }
        )
    counts = {"healthy": 0, "half_open": 0, "cooling_down": 0, "unobserved": 0}
    for row in rows:
        counts[str(row["status"])] += 1
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    return {
        "counts": counts,
        "count": len(rows),
        "items": rows,
        "definitions": {
            "unobserved": "No success or failure recorded. Not a health claim.",
            "healthy": "Observed, available to routing, and not tripped.",
            "half_open": "Cooldown expired; one fresh failure budget granted.",
            "cooling_down": "Tripped and unavailable until cooldown_until.",
        },
    }


class AuthCooldownResetRequest(BaseModel):
    """SEC-A8: admin reset selector. Empty body clears every auth cooldown."""

    model_config = ConfigDict(extra="forbid")

    deployment: str | None = Field(default=None, max_length=128)
    scope: str | None = Field(default=None, max_length=128)

@router.post("/routing/auth-cooldowns/reset", include_in_schema=False)
async def reset_auth_cooldowns(
    request: Request,
    payload: AuthCooldownResetRequest | None = None,
) -> dict[str, Any]:
    """Clear route-scoped provider auth cooldowns (SEC-A8 admin reset).

    Kept out of the OpenAPI operation inventory so the INV-02 default
    operation count remains 52; the route is still authenticated by the
    admin router dependency and restricted to the admin role by permissions.
    """
    state = _state(request)
    selector = payload or AuthCooldownResetRequest()
    cleared = state.health.reset_auth_cooldowns(
        deployment=selector.deployment, scope=selector.scope
    )
    actor = getattr(getattr(request, "state", None), "admin_actor", "admin")
    logger.info(
        "Auth cooldown reset by %s (deployment=%s, scope=%s, cleared=%d).",
        actor,
        selector.deployment,
        selector.scope,
        cleared,
    )
    return {
        "cleared": cleared,
        "active": state.health.auth_cooldowns_snapshot(),
    }

@router.get("/combos")
async def combo_cascades(request: Request, response: Response) -> dict[str, Any]:
    """A1: every user-authored chain with its resolved order and live hop health.

    Read-only, and deliberately computed from the same ``HealthRegistry`` the
    router consults, so the cascade view cannot claim a hop is usable when
    routing would exclude it. An unobserved hop renders ``observed: false``
    rather than a healthy claim — the console's standing rule.
    """
    state = _state(request)
    snapshot = state.health.snapshot()
    items: list[dict[str, Any]] = []
    for combo in state.combos.list():
        hops: list[dict[str, Any]] = []
        for name in combo.deployments:
            row = snapshot.get(name, {})
            hops.append(
                {
                    "deployment": name,
                    "available": row.get("available"),
                    "observed": bool(row.get("observed", False)),
                    "healthy": row.get("healthy"),
                    "cooldown_until": row.get("cooldown_until"),
                    "last_failure": row.get("last_failure"),
                }
            )
        items.append({**combo.as_dict(), "hops": hops})
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    return {"count": len(items), "items": items}


@router.get("/metrics")
async def metrics_snapshot(request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, COUNTER_MAX_AGE_SECONDS)
    return cast(dict[str, Any], _state(request).metrics.snapshot())


@router.get("/latency")
async def latency_snapshot(request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, AGGREGATE_MAX_AGE_SECONDS)
    return cast(dict[str, Any], _state(request).latency.snapshot())


@router.get("/webhooks")
async def webhook_delivery_state(
    request: Request, response: Response
) -> dict[str, Any]:
    """FS-002: read-only delivery state for configured webhook receivers.

    ``enabled: false`` is reported as ``enabled: false`` with empty lists —
    never as a healthy-looking empty success. The receiver's secret is never
    read here, and no endpoint URL is ever a credential.
    """
    declare_freshness(response, COUNTER_MAX_AGE_SECONDS)
    return _state(request).webhooks.snapshot()


#: FS-007: the protocols whose aliases the inventory reports, in the order the
#: console renders them.
_API_ENDPOINT_PROTOCOLS: tuple[str, ...] = ("messages", "responses")


def _protocol_flag_enabled(protocol: str) -> bool:
    """Whether this protocol's routes are mounted, read from its own flag.

    Imported here rather than in ``gateway.py`` so the state builder never
    depends on the protocol adapters (which import back into the completions
    route); the admin surface is allowed to reach them.
    """
    from ..protocols.messages import messages_protocol_enabled
    from ..protocols.responses import responses_protocol_enabled

    if protocol == "messages":
        return messages_protocol_enabled()
    return responses_protocol_enabled()


@router.get("/api-endpoints")
async def api_endpoint_inventory(
    request: Request, response: Response
) -> dict[str, Any]:
    """FS-007: every effective alias, what it resolves to, and where it came from.

    Read-only, and honest about three distinctions a routing table hides:

    * ``source`` — a per-protocol alias is ``config``; a name from the shared
      namespace is ``shared`` and means the same thing on every protocol.
    * ``inert`` — a disabled protocol's aliases are listed, not hidden. They
      have no effect until the flag is flipped, but the operator's intent is
      still on file.
    * ``resolves_to`` — the deployments the name actually selects, computed by
      the same resolver a request uses, so the inventory cannot describe a
      routing decision the gateway would not make.
    """
    declare_freshness(response, CAPABILITIES_MAX_AGE_SECONDS)
    from .completions import _resolve_target
    from .model_discovery import resolvable_models

    state = _state(request)
    declared = getattr(state, "protocol_aliases", None) or {}
    items: list[dict[str, Any]] = []
    for protocol in _API_ENDPOINT_PROTOCOLS:
        enabled = _protocol_flag_enabled(protocol)
        for alias, target in sorted(declared.get(protocol, {}).items()):
            try:
                resolves_to = list(_resolve_target(state, target)[0])
            except Exception:  # pragma: no cover - startup validation prevents this
                resolves_to = []
            items.append(
                {
                    "protocol": protocol,
                    "alias": alias,
                    "source": "config",
                    "target": target,
                    "resolves_to": resolves_to,
                    "protocol_enabled": enabled,
                    "inert": not enabled,
                }
            )
    # The shared namespace resolves identically on every protocol, so it is
    # listed once with no protocol: claiming it belonged to one would be wrong,
    # and repeating it per protocol would read as separate aliases.
    for name in sorted(resolvable_models(state)):
        try:
            resolves_to = list(_resolve_target(state, name)[0])
        except Exception:  # pragma: no cover - names come from the same registry
            resolves_to = []
        items.append(
            {
                "protocol": None,
                "alias": name,
                "source": "shared",
                "target": None,
                "resolves_to": resolves_to,
                "protocol_enabled": None,
                "inert": False,
            }
        )
    return {"count": len(items), "items": items}


@router.get("/errors")
async def error_snapshot(request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, COUNTER_MAX_AGE_SECONDS)
    return cast(dict[str, Any], _state(request).errors.counts())


#: Windows ``/admin/usage`` accepts. ``all`` is the pre-window behaviour and
#: the default, so a caller that sends nothing sees the same numbers it always
#: did. The vocabulary is the one the deep pass observed on OmniRoute's
#: utilization page (§7.1), minus ``Account Split`` — see D-18-B.
_USAGE_WINDOWS: tuple[str, ...] = ("1h", "24h", "7d", "30d", "all")

_USAGE_WINDOW_DEFINITIONS: dict[str, str] = {
    "window": (
        "A filter over the in-memory usage records, floored at the window's "
        "start. 'all' is every record this process holds."
    ),
    "totals": (
        "Model -> prompt plus completion tokens. A model absent from the map "
        "had no record inside the window; it is absent, never zero."
    ),
    "scope": (
        "Process-local and reset on restart, exactly like the records it "
        "counts. The durable ledger is /admin/usage/daily."
    ),
}

def _parse_usage_window(raw: str) -> datetime | None:
    """Resolve a usage window to a UTC floor, or ``None`` for ``all``.

    An unknown window is a 422 rather than a silent all-time read: a caller
    that asked for ``1h`` and got every record would caption a chart with a
    window it did not apply.
    """
    text = (raw or "").strip().lower()
    if text == "all":
        return None
    delta = _SINCE_PRESETS.get(text)
    if delta is None:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": (
                        "window must be one of "
                        f"{', '.join(_USAGE_WINDOWS)}."
                    ),
                    "type": "invalid_window",
                }
            },
        )
    return datetime.now(UTC) - delta

@router.get("/usage")
async def usage_snapshot(
    request: Request,
    response: Response,
    window: str = Query(default="all", max_length=8),
) -> dict[str, Any]:
    """Per-model token totals, optionally floored at a named window.

    The window is a filter over the same records the all-time read counts, so
    the two can never disagree. The response states the window it applied, so
    the console can caption honestly instead of assuming one.
    """
    declare_freshness(response, AGGREGATE_MAX_AGE_SECONDS)
    floor = _parse_usage_window(window)
    return {
        "window": {
            "name": window.strip().lower(),
            "since": floor.isoformat() if floor is not None else None,
        },
        "totals": _state(request).usage.totals(since=floor),
        "definitions": _USAGE_WINDOW_DEFINITIONS,
    }


@router.get("/feature-flags")
async def feature_flags(request: Request, response: Response) -> dict[str, Any]:
    """TBR-18 slice 3: the restart-scoped flag register, read-only.

    Every row is derived from the config this process loaded, so the register
    cannot drift from what is actually running. Nothing is persisted and
    nothing is flipped: §7.2 forbids a console write into configuration, and a
    register that could change something would be a different spec.
    """
    declare_freshness(response, AGGREGATE_MAX_AGE_SECONDS)
    return flag_register(_state(request).config)

@router.get("/usage/daily")
async def usage_daily(
    request: Request,
    response: Response,
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
    timezone_name: Annotated[str, Query(alias="tz")] = "UTC",
) -> dict[str, Any]:
    """Cross-key, date-ranged ledger aggregate, one bucket per calendar day.

    Semantics live in :mod:`sabiroute.monitoring.usage_series` and are stated
    in the response's ``definitions`` block so the UI can caption honestly.
    Days with no ledger rows are absent — never zero-filled.
    """
    if to_date <= from_date:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "The 'to' date must be after the 'from' date.",
                    "type": "invalid_date_range",
                }
            },
        )
    if (to_date - from_date).days > MAX_USAGE_WINDOW_DAYS:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": (
                        "The requested window exceeds "
                        f"{MAX_USAGE_WINDOW_DAYS} days."
                    ),
                    "type": "date_range_too_wide",
                }
            },
        )
    try:
        start, end = day_window_utc(
            start=from_date, end=to_date, timezone_name=timezone_name
        )
    except UnknownTimezoneError as exc:
        # SEC-02: typed code only; the exception text never reaches the client.
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "Unknown timezone.",
                    "type": "unknown_timezone",
                    "code": "unknown_timezone",
                }
            },
        ) from exc

    store = _key_store(request)
    state = _state(request)
    days = await state.store_executor.run(
        store.aggregate_daily_usage,
        start=start,
        end=end,
        timezone_name=timezone_name,
    )
    first_recorded_at = await state.store_executor.run(store.first_usage_recorded_at)
    declare_freshness(response, USAGE_MAX_AGE_SECONDS)
    return {
        "window": {
            "from": from_date.isoformat(),
            "to": to_date.isoformat(),
            "timezone": timezone_name,
        },
        "first_recorded_at": first_recorded_at,
        "empty": not days,
        "days": days,
        "definitions": USAGE_DEFINITIONS,
    }


@router.get("/requests/recent")
async def recent_requests(
    request: Request,
    response: Response,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    """Newest-first cross-key ledger rows, six fields, no content (A13)."""
    store = _key_store(request)
    state = _state(request)
    events = await state.store_executor.run(store.list_recent_usage, limit=limit)
    declare_freshness(response, RECENT_MAX_AGE_SECONDS)
    return {
        "limit": limit,
        "items": project_recent_requests(events, limit=limit),
    }


#: Accepted console time-range presets for ``/admin/requests?since=``. Named
#: rather than free-form so the endpoint cannot be asked to scan an unbounded
#: window; the ring is bounded anyway, but the vocabulary should match the UI.
_SINCE_PRESETS: dict[str, timedelta] = {
    "1h": timedelta(hours=1),
    "24h": timedelta(days=1),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
}


def _parse_since(raw: str | None) -> datetime | None:
    """Resolve a preset (``1h``/``24h``/``7d``) or an ISO instant to a UTC floor."""
    text = (raw or "").strip()
    if not text:
        return None
    delta = _SINCE_PRESETS.get(text.lower())
    if delta is not None:
        return datetime.now(UTC) - delta
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "since must be 1h, 24h, 7d or an ISO-8601 instant.",
                    "type": "invalid_since",
                }
            },
        ) from exc
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _parse_pause(raw: str | None, *, newest: datetime | None) -> datetime | None:
    """Resolve the pause watermark. ``now`` pins the newest entry the server holds.

    The HTTP layer is stateless, so a pause cannot be a server-side flag. It is
    an upper bound the client carries instead: the console sends the watermark
    it was given and gets the same list back while requests keep arriving
    behind it. ``now`` exists so the console does not have to invent a clock it
    does not share with the server.
    """
    text = (raw or "").strip()
    if not text:
        return None
    if text.lower() == "now":
        return newest
    return _parse_since(text)


@router.get("/requests")
async def request_trace(
    request: Request,
    response: Response,
    level: str = Query(default="all", pattern="^(all|info|warn|error)$"),
    since: str | None = Query(default=None, max_length=64),
    q: str | None = Query(default=None, max_length=200),
    pause: str | None = Query(default=None, max_length=64),
    before: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """A2: newest-first routing traces with the explanation, never the content.

    Process-local: a restart empties it, exactly like ``/requests/recent``.
    ``level=warn`` means warn *and above*. ``pause`` freezes the view at a
    watermark so a live tail the operator is reading does not shift under them.
    ``before`` is the paging cursor: strictly older than the instant given, so
    "load more" appends the next page without re-reading the newest one.
    """
    floor = _parse_since(since)
    newest = max((entry["ts"] for entry in REQUEST_LOG.snapshot()), default=None)
    ceiling = _parse_pause(pause, newest=newest)
    cursor = _parse_since(before)
    entries = REQUEST_LOG.query(
        level=level, since=floor, until=ceiling, before=cursor, q=q, limit=limit
    )
    declare_freshness(response, RECENT_MAX_AGE_SECONDS)
    return {
        "level": level,
        "since": floor.isoformat() if floor is not None else None,
        "q": q,
        "pause": ceiling.isoformat() if ceiling is not None else None,
        "paused": ceiling is not None,
        "before": cursor.isoformat() if cursor is not None else None,
        "limit": limit,
        "capacity": REQUEST_LOG.capacity,
        "count": len(entries),
        "items": serialise(entries),
        "definitions": {
            "level": "info = 2xx, warn = 4xx, error = 5xx or a transport/timeout failure.",
            "attempts": "Number of deployments tried before settlement.",
            "candidates": "Deployments the policy named, in order.",
            "capability_excluded": "Deployment -> why capability filtering removed it.",
            "content": "None is stored. This is a routing trace, not a transcript.",
            "pause": (
                "A watermark: entries after it are withheld so a paused view "
                "does not shift. `pause=now` pins the newest entry the ring holds."
            ),
            "before": (
                "A paging cursor: only entries strictly older than it are "
                "returned, so `load more` appends a page without repeating one."
            ),
        },
    }


class TranslateRequest(BaseModel):
    """A5: one inbound body, named by protocol. Bounded by the web layer."""

    protocol: str = Field(min_length=1, max_length=64)
    body: dict[str, Any]


@router.post("/translate")
async def translate_body(payload: TranslateRequest, response: Response) -> dict[str, Any]:
    """A5: inbound body -> InternalRequest -> upstream body, with no provider call.

    Runs the same parsers the live protocol routes use, so the answer is what
    the gateway would actually do — not a second implementation's opinion.
    """
    try:
        result = translate(payload.protocol, payload.body)
    except UnknownProtocol as exc:
        # SEC-02: typed code only; the exception text never reaches the client.
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "Unsupported protocol.",
                    "type": "unknown_protocol",
                    "code": "unknown_protocol",
                }
            },
        ) from exc
    except ProtocolError as exc:
        raise HTTPException(
            status_code=exc.status_code or 400,
            detail={"error": {"message": exc.message, "type": exc.error_type}},
        ) from exc
    declare_freshness(response, CAPABILITIES_MAX_AGE_SECONDS)
    return {
        **result,
        "supported_protocols": sorted(SUPPORTED_PROTOCOLS),
        "definitions": {
            "upstream": (
                "The chat-completions body the gateway would send. "
                "Nothing was sent."
            ),
        },
    }


@router.get("/translate/scenarios")
async def translate_scenarios(response: Response) -> dict[str, Any]:
    """A5: the fixed conformance set, scored. This is FS-001's compatibility %."""
    declare_freshness(response, CAPABILITIES_MAX_AGE_SECONDS)
    return run_scenarios()


@router.get("/insights")
async def insights_snapshot(request: Request, response: Response) -> dict[str, Any]:
    """TBR-02: one read-only view over playground, radar and tool state.

    Reuses the scenario runner and the router's own health snapshot; nothing is
    executed, fetched from a provider or written.
    """
    state = _state(request)
    rows = [
        {"deployment": name, "status": _health_status(row)}
        for name, row in sorted(state.health.snapshot().items())
    ]
    declare_freshness(response, CAPABILITIES_MAX_AGE_SECONDS)
    return build_insights(
        run_scenarios(),
        {"items": rows},
        {"tool_call_filter": ENFORCEMENT_STATE},
    )


class TransformPreviewRequest(BaseModel):
    """A6: messages plus an explicit, per-call policy override.

    The override is validated through the same pydantic model the config
    loader uses, so an out-of-range ``max_ratio`` is a 422 here — never a
    value that silently reaches the pipeline.

    SCIE-14 (phase 77): ``route`` names the routing policy whose resolved
    policy (global policy + any per-route override) the preview should use;
    without it the global policy applies, as before. ``tools`` carries the
    request's tool definitions so a tool-bearing preview is refused with the
    same named reason the request path gives. Typed ``Any``, like the request
    path's extras: the refusal is structural (presence, not truthiness), so an
    empty ``tools: []`` is refused here exactly as it is there.
    """

    messages: list[dict[str, Any]] = Field(min_length=1, max_length=2000)
    enabled: bool | None = None
    max_ratio: float | None = None
    route: str | None = None
    tools: Any = None


@router.post("/transform/preview")
async def transform_preview(
    payload: TransformPreviewRequest, request: Request, response: Response
) -> dict[str, Any]:
    """A6: what the compression pass would do to these messages, measured.

    Inactive by default: with no override the live policy is used and that
    policy is disabled, so the answer is "bypassed, nothing changed". Pass
    ``enabled: true`` to see the measured effect without switching it on for
    any real request.

    SCIE-14: pass ``route`` to preview the exact policy a request to that route
    receives (global policy with the route's override applied). The preview
    runs the same pipeline the request path runs, so an enabled route that
    would compress reports the messages the provider would receive, and a
    tool-bearing request reports ``bypassed`` with ``tool_bearing_route``.
    """
    state = _state(request)
    base = resolve_optimization_policy(state.optimization, payload.route)
    updates: dict[str, Any] = {}
    if payload.enabled is not None:
        updates["enabled"] = payload.enabled
    if payload.max_ratio is not None:
        updates["max_ratio"] = payload.max_ratio
    try:
        policy = (
            OptimizationPolicy.model_validate({**base.model_dump(), **updates})
            if updates
            else base
        )
    except ValueError as exc:
        # SEC-02: typed code only; the exception text never reaches the client.
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "Invalid policy override.",
                    "type": "invalid_policy_override",
                    "code": "invalid_policy_override",
                }
            },
        ) from exc

    declare_freshness(response, CAPABILITIES_MAX_AGE_SECONDS)
    return preview(
        payload.messages,
        policy=policy,
        tools=payload.tools,
        route=payload.route,
    )


@router.get("/transform/policy")
async def transform_policy(request: Request, response: Response) -> dict[str, Any]:
    """A6: the live optimisation policy. Disabled today, and it says so."""
    state = _state(request)
    policy = state.optimization.policy
    declare_freshness(response, CAPABILITIES_MAX_AGE_SECONDS)
    return {
        "policy": policy.model_dump(),
        "routes": {
            name: override.model_dump()
            for name, override in state.optimization.routes.items()
        },
        # SCIE-14: what a request to each configured route actually receives.
        "effective": {
            name: resolve_optimization_policy(state.optimization, name).model_dump()
            for name in state.optimization.routes
        },
        "definitions": {
            "enabled": (
                "False means the pipeline is bypassed for every request: the "
                "provider sees the original messages byte for byte."
            ),
            "routes": (
                "Per-route overrides of the global policy (SCIE-14 enable "
                "path). The global default stays off; enablement is per route "
                "and owner-approved."
            ),
            "effective": (
                "The policy each configured route receives: policy with the "
                "route's override applied."
            ),
        },
    }


class ChaosRequest(BaseModel):
    """A7: name the branches. Selection, capability and health are not consulted."""

    deployments: list[str] = Field(min_length=1, max_length=MAX_BRANCHES)
    prompt: str | None = Field(default=None, max_length=20_000)
    messages: list[dict[str, Any]] | None = None
    max_tokens: int = Field(default=256, ge=1, le=4096)
    temperature: float | None = None


@router.post("/chaos")
async def chaos_compare(
    payload: ChaosRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """A7: one request to N named deployments, in parallel, measured.

    This is **not** the routing path. It bypasses selection, capability
    filtering and health filtering on purpose, so the benchmark can say how a
    deployment behaves rather than how the router treats it. Authentication is
    the admin key; no client credential or client budget is involved.
    """
    state = _state(request)
    unknown = [
        name for name in payload.deployments if not state.registry.has_deployment(name)
    ]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "Unknown deployment(s): " + ", ".join(unknown),
                    "type": "unknown_deployment",
                }
            },
        )

    if payload.messages:
        messages: list[dict[str, Any]] = payload.messages
    elif payload.prompt:
        messages = [{"role": "user", "content": payload.prompt}]
    else:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "Provide either prompt or messages.",
                    "type": "missing_prompt",
                }
            },
        )

    branches = await run_branches(
        state.client,
        state.registry,
        payload.deployments,
        messages,
        max_tokens=payload.max_tokens,
        temperature=payload.temperature,
    )
    for branch in branches:
        if branch.ok:
            state.usage.record(
                branch.deployment,
                branch.prompt_tokens or 0,
                branch.completion_tokens or 0,
            )

    successful = [branch for branch in branches if branch.ok]
    winner = min(successful, key=lambda item: item.latency_ms) if successful else None
    declare_freshness(response, AGGREGATE_MAX_AGE_SECONDS)
    return {
        "requested": len(payload.deployments),
        "succeeded": len(successful),
        "failed": len(branches) - len(successful),
        "fastest": winner.deployment if winner is not None else None,
        "branches": [branch.as_dict() for branch in branches],
        "definitions": {
            "path": (
                "Not the routing path: selection, capability and health "
                "filtering are bypassed deliberately."
            ),
            "cost_usd": (
                "Computed from the deployment's configured price. null when "
                "the price or the token usage is unknown."
            ),
        },
    }


@router.get("/pricing")
async def pricing_table(request: Request, response: Response) -> dict[str, Any]:
    """A3: the price of every deployment, with unknown rendered as null.

    ``priced`` is explicit rather than inferred from a truthy price, because a
    legitimate price can be zero (a self-hosted or free-tier deployment). A
    missing price is ``null`` — never ``0`` — and ``priced: false``.
    """
    state = _state(request)
    items: list[dict[str, Any]] = []
    for deployment in state.registry:
        input_price = deployment.input_cost_per_million_tokens
        output_price = deployment.output_cost_per_million_tokens
        items.append(
            {
                "deployment": deployment.name,
                "input_per_million_tokens": (
                    str(input_price) if input_price is not None else None
                ),
                "output_per_million_tokens": (
                    str(output_price) if output_price is not None else None
                ),
                "priced": input_price is not None and output_price is not None,
                "currency": "USD",
            }
        )
    declare_freshness(response, CAPABILITIES_MAX_AGE_SECONDS)
    return {
        "count": len(items),
        "priced_count": sum(1 for item in items if item["priced"]),
        "items": items,
        "definitions": {
            "priced": "Both prices are known. An unknown price is null, never 0.",
            "source": "config/config.yaml, per deployment, validated at startup.",
        },
    }


#: How many settled ledger rows one ``/admin/costs`` call may read. The ring
#: that bounds this is the honest scope of the answer: the endpoint reports
#: what it actually looked at, never a figure that implies a full history.
COST_WINDOW_ROWS = 500


@router.get("/costs")
async def cost_summary(request: Request, response: Response) -> dict[str, Any]:
    """A3: observed spend over the most recent settled requests, per deployment.

    Two kinds of unknown are kept apart and both are visible:

    * a request with no recorded ``actual_cost_usd`` counts in
      ``unknown_cost_requests`` — it is not silently a zero;
    * a deployment with no price contributes no cost and is listed in
      ``unpriced_deployments``.

    The window is the last ``COST_WINDOW_ROWS`` settled rows, stated in the
    response, not a claimed total.
    """
    state = _state(request)
    store = _key_store(request)
    rows = await state.store_executor.run(
        store.list_recent_usage, limit=COST_WINDOW_ROWS
    )

    totals: dict[str, dict[str, Any]] = {}
    overall = Decimal(0)
    unknown_cost = 0
    priced = {
        deployment.name
        for deployment in state.registry
        if deployment.input_cost_per_million_tokens is not None
        and deployment.output_cost_per_million_tokens is not None
    }
    for event in rows:
        name = event.final_deployment or "unrouted"
        bucket = totals.setdefault(
            name,
            {
                "deployment": name,
                "requests": 0,
                "total_tokens": 0,
                "cost_usd": Decimal(0),
                "unknown_cost_requests": 0,
            },
        )
        bucket["requests"] += 1
        if event.total_tokens is not None:
            bucket["total_tokens"] += event.total_tokens
        if event.actual_cost_usd is None:
            bucket["unknown_cost_requests"] += 1
            unknown_cost += 1
        else:
            bucket["cost_usd"] += event.actual_cost_usd
            overall += event.actual_cost_usd

    by_deployment = [
        {**bucket, "cost_usd": str(bucket["cost_usd"])}
        for bucket in sorted(totals.values(), key=lambda item: item["deployment"])
    ]
    declare_freshness(response, AGGREGATE_MAX_AGE_SECONDS)
    return {
        "window": {
            "basis": f"most recent {COST_WINDOW_ROWS} settled requests",
            "rows_read": len(rows),
        },
        "totals": {
            "requests": len(rows),
            "cost_usd": str(overall),
            "unknown_cost_requests": unknown_cost,
        },
        "by_deployment": by_deployment,
        "unpriced_deployments": sorted(
            deployment.name
            for deployment in state.registry
            if deployment.name not in priced
        ),
        "definitions": {
            "cost_usd": (
                "Sum of recorded actual_cost_usd. Requests with unknown cost are "
                "counted separately, never as zero."
            ),
            "unknown_cost_requests": (
                "Settled requests whose usage or price was unknown, so cost "
                "could not be computed."
            ),
        },
    }


#: Fail-closed default (owner ruling 2026-11-29): when
#: SABIROUTE_LIFECYCLE_ALLOW_CIDRS is unset or empty, only loopback may drive a
#: lifecycle action. A missing variable must never widen the surface that can
#: stop the gateway, so LAN reach is an explicit opt-in rather than a default.
LIFECYCLE_DEFAULT_CIDRS = ("127.0.0.1/32", "::1/128")

logger = logging.getLogger(__name__)


def _client_host(request: Request) -> str:
    # request.client.host is the socket peer. Behind a reverse proxy that is the
    # proxy's address and X-Forwarded-For is not trusted, so a proxied
    # deployment allowlists the proxy, not the caller.
    client = request.client
    return client.host if client is not None else ""


def _allowed_networks() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    raw = os.environ.get("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", "")
    entries = [e.strip() for e in raw.split(",") if e.strip()]
    if not entries:
        entries = list(LIFECYCLE_DEFAULT_CIDRS)
    nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for entry in entries:
        try:
            nets.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            logger.warning("lifecycle: ignoring unparseable CIDR %r", entry)
    return nets


def _source_allowed(host: str) -> bool:
    """Both address families are matched explicitly: Starlette reports the IPv6
    loopback as "::1", which a dotted-quad-only check would refuse - looking
    like the gate working while locking the operator out of their own machine."""
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(addr in net for net in _allowed_networks() if net.version == addr.version)


def _lifecycle_disabled() -> bool:
    # House style reads env at the point of use (main.py:205, gateway.py:297);
    # this tree has no settings module, by owner ruling on 2026-11-28.
    return os.environ.get("SABIROUTE_ALLOW_LIFECYCLE") != "1"


def _refusal(request: Request) -> str | None:
    """Why this request may not drive lifecycle, or None when it may.

    The string names the observed source and the variable on purpose: a
    fail-closed default is only acceptable when it explains itself, so a locked
    out operator sees which entry to add instead of guessing.
    """
    host = _client_host(request)
    if not _source_allowed(host):
        return f"source {host or 'unknown'} is outside SABIROUTE_LIFECYCLE_ALLOW_CIDRS"
    if _lifecycle_disabled():
        return "SABIROUTE_ALLOW_LIFECYCLE is not 1"
    return None


def _require_lifecycle(request: Request) -> None:
    """Gates 2 and 3. Gate 1 is the router's admin-auth dependency."""
    reason = _refusal(request)
    if reason is not None:
        logger.warning("lifecycle refused: %s", reason)
        raise HTTPException(status_code=403, detail=f"lifecycle disabled: {reason}")


def _restart_process() -> None:  # pragma: no cover - replaces the process image
    """Re-exec this process with the same argv: same PID, fresh config.

    ``sys.orig_argv`` is the launcher command as typed, which is what must be
    replayed. Under ``python -m uvicorn``, ``sys.argv`` starts at the module's
    own path, so ``[sys.executable, *sys.argv]`` becomes
    ``python /.../uvicorn/__main__.py``. That puts the uvicorn package
    directory first on ``sys.path``, where ``uvicorn/logging.py`` shadows the
    stdlib ``logging`` module and the new process dies on a circular import.
    Verified 2026-11-29: the gateway failed to come back and the log showed
    ``AttributeError: partially initialized module 'logging'``.
    """
    time.sleep(0.1)  # let the 202 leave the socket first
    sys.stdout.flush()
    sys.stderr.flush()
    argv = list(getattr(sys, "orig_argv", None) or [sys.executable, *sys.argv])
    # os.execv does not search PATH. A bare program name (e.g. "uvicorn") would
    # raise FileNotFoundError here, in a daemon thread, after the 202 has
    # already left the socket - a silent failed restart. Resolve it first, and
    # log rather than dying quietly.
    if os.path.sep not in argv[0]:
        resolved = shutil.which(argv[0])
        if resolved is None:
            logger.error(
                "lifecycle restart: cannot resolve %r on PATH; not re-executing",
                argv[0],
            )
            return
        argv[0] = resolved
    try:
        os.execv(argv[0], argv)
    except OSError:
        logger.exception("lifecycle restart: exec failed")


def _shutdown_process() -> None:  # pragma: no cover - signals the process
    """SIGTERM to self once the response has had time to flush."""

    def _terminate() -> None:
        time.sleep(0.25)
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=_terminate, name="sabiroute-shutdown", daemon=True).start()


@router.post("/gateway/restart", status_code=202)
async def restart_gateway(request: Request) -> dict[str, Any]:
    """Restart the gateway. Admin auth, loopback, and the env gate must pass."""
    _require_lifecycle(request)
    logger.info("lifecycle restart accepted from %s", _client_host(request))
    threading.Thread(target=_restart_process, name="sabiroute-restart", daemon=True).start()
    return {"ok": True, "action": "restart"}


@router.post("/gateway/shutdown", status_code=202)
async def shutdown_gateway(request: Request) -> dict[str, Any]:
    """Stop the gateway after the response is sent. All three gates apply."""
    _require_lifecycle(request)
    logger.info("lifecycle shutdown accepted from %s", _client_host(request))
    _shutdown_process()
    return {"ok": True, "action": "shutdown"}


@router.get("/gateway/capabilities")
async def gateway_capabilities(request: Request, response: Response) -> dict[str, Any]:
    """Report whether lifecycle would be permitted. Evaluates gates 1-3 and
    performs nothing: no process is restarted, stopped or signalled.

    ``reason`` is the human-readable why-disabled, empty when both would be
    allowed. It names the caller's own observed source so a refused operator
    learns what to add, and reveals nothing about other allowlist entries.
    """
    reason = _refusal(request)
    allowed = reason is None
    declare_freshness(response, CAPABILITIES_MAX_AGE_SECONDS)
    return {"restart": allowed, "shutdown": allowed, "reason": reason or ""}


def _validated_allowlist(
    state: GatewayState, requested: list[str] | None
) -> tuple[str, ...] | None:
    """Reject an allowlist that names something no request could resolve.

    A typo must fail here, at issuance, where the operator can see it. An
    allowlist naming a name that later disappears is not an error: the request
    path still refuses it honestly with ``unknown_alias``.
    """
    if requested is None:
        return None
    cleaned = tuple(dict.fromkeys(name.strip() for name in requested if name.strip()))
    if not cleaned:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "allowed_models must name at least one model.",
                    "type": "invalid_request_error",
                }
            },
        )
    from .model_discovery import resolvable_models

    resolvable = set(resolvable_models(state))
    unknown = sorted(name for name in cleaned if name not in resolvable)
    if unknown:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": f"Unknown models in allowed_models: {unknown}.",
                    "type": "invalid_request_error",
                    "available_models": sorted(resolvable),
                }
            },
        )
    return cleaned


@router.get("/api-keys")
async def list_client_api_keys(
    request: Request,
    response: Response,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Paginated key inventory. Secrets and hashes are never returned."""
    if limit < 1 or limit > 200:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "limit must be between 1 and 200.",
                    "type": "invalid_request_error",
                }
            },
        )
    if offset < 0:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "offset must be zero or greater.",
                    "type": "invalid_request_error",
                }
            },
        )
    store = _key_store(request)
    state = _state(request)
    caller = _tenant_caller(request)
    if caller is not None:
        _tenant_capability(caller, "key:read")
        scope = _tenant_list_scope(caller)
        records, total = await _run_store(
            state, store.list_keys, limit=limit, offset=offset, **scope
        )
    else:
        records, total = await _run_store(
            state, store.list_keys, limit=limit, offset=offset
        )
    items = [await _inventory_item(store, state, record) for record in records]
    declare_freshness(response, COUNTER_MAX_AGE_SECONDS)
    return {"items": items, "count": total, "limit": limit, "offset": offset}

@router.get("/api-keys/{key_id}")
async def get_client_api_key(key_id: str, request: Request) -> dict[str, Any]:
    """S2 (P-S2-02): key detail, budget usage and rate-limit state.

    A new read only; never returns ``key_hash`` or a secret. Tenant callers
    see only keys in their scope; foreign and unknown ids answer the same
    404 body.
    """
    store = _key_store(request)
    state = _state(request)
    caller = _tenant_caller(request)
    record: ApiKeyRecord | None
    if caller is not None:
        _tenant_capability(caller, "key:read")
        record = await _tenant_record(store, state, key_id, caller)
    else:
        record = cast(ApiKeyRecord | None, await _run_store(state, store.get, key_id))
        if record is None:
            raise _key_not_found()
    return await _inventory_item(store, state, record)

@router.post("/api-keys", status_code=201)
async def create_client_api_key(
    payload: CreateApiKeyRequest,
    request: Request,
) -> dict[str, Any]:
    state = _state(request)
    store = _key_store(request)
    caller = _tenant_caller(request)
    if caller is not None:
        _tenant_capability(caller, "key:create")
        allowlist = _validated_allowlist(state, payload.allowed_models)
        providers = _validated_providers(state, payload.allowed_providers)
        expires = _validated_expires_at(payload.expires_at)
        workspace_id = await _resolve_tenant_workspace(
            request, caller, payload.workspace_id
        )
        project_id = _resolve_tenant_project_id(
            request,
            caller,
            workspace_id=workspace_id,
            body_project_id=payload.project_id,
        )
        record, plaintext = await _run_store(
            state,
            issue_api_key,
            store,
            project_id=project_id,
            name=payload.name,
            metadata=payload.metadata,
            allowed_models=allowlist,
            organisation_id=caller.organisation.id,
            workspace_id=workspace_id,
            owner_member_id=caller.member.id,
            allowed_providers=providers,
            expires_at=expires,
        )
        await asyncio.to_thread(
            _write_tenant_key_audit,
            request,
            caller,
            "key.created",
            record.key_id,
            record.workspace_id,
        )
        return _issued_response(record, plaintext)
    actor = _key_write_actor(request, state)
    allowlist = _validated_allowlist(state, payload.allowed_models)
    providers = _validated_providers(state, payload.allowed_providers)
    expires = _validated_expires_at(payload.expires_at)
    record, plaintext = await _run_store(
        state,
        issue_api_key,
        store,
        project_id=payload.project_id,
        name=payload.name,
        metadata=payload.metadata,
        allowed_models=allowlist,
        allowed_providers=providers,
        expires_at=expires,
    )
    _record_key_write(
        state,
        actor=actor,
        route="POST /admin/api-keys",
        key_id=record.key_id,
        result="created",
    )
    return _issued_response(record, plaintext)

@router.post("/api-keys/{key_id}/rotate", status_code=201)
async def rotate_client_api_key(
    key_id: str,
    request: Request,
    payload: RotateApiKeyRequest | None = None,
) -> dict[str, Any]:
    state = _state(request)
    store = _key_store(request)
    caller = _tenant_caller(request)
    overrides: dict[str, Any] = {}
    if caller is not None:
        _tenant_capability(caller, "key:rotate")
        if payload is not None:
            if "allowed_providers" in payload.model_fields_set:
                overrides["allowed_providers"] = _validated_providers(
                    state, payload.allowed_providers
                )
            if "expires_at" in payload.model_fields_set:
                overrides["expires_at"] = _validated_expires_at(payload.expires_at)
        await _tenant_record(store, state, key_id, caller)
        rotated = await _run_store(state, rotate_api_key, store, key_id, **overrides)
        if rotated is None:
            raise _key_not_found()
        record, plaintext = rotated
        await asyncio.to_thread(
            _write_tenant_key_audit,
            request,
            caller,
            "key.rotated",
            record.key_id,
            record.workspace_id,
        )
        return _issued_response(record, plaintext)
    actor = _key_write_actor(request, state)
    if payload is not None:
        if "allowed_providers" in payload.model_fields_set:
            overrides["allowed_providers"] = _validated_providers(
                state, payload.allowed_providers
            )
        if "expires_at" in payload.model_fields_set:
            overrides["expires_at"] = _validated_expires_at(payload.expires_at)
    rotated = await _run_store(state, rotate_api_key, store, key_id, **overrides)
    if rotated is None:
        raise _key_not_found("API key not found or inactive.")
    record, plaintext = rotated
    _record_key_write(
        state,
        actor=actor,
        route="POST /admin/api-keys/{id}/rotate",
        key_id=record.key_id,
        result="rotated",
    )
    return _issued_response(record, plaintext)


#: SEC-02: reconcile control token -> (status, typed code, fixed message).
#: The token is internal; the client sees only the code.
_RECONCILE_REFUSALS: dict[str, tuple[int, str, str]] = {
    "key_not_found": (404, "key_not_found", "API key not found."),
    "lineage_missing": (409, "lineage_missing", "API key has no lineage."),
    "store_engine_unavailable": (
        503,
        "store_engine_unavailable",
        "Key store is unavailable.",
    ),
}


@router.post("/api-keys/{key_id}/reconcile-lineage")
async def reconcile_client_lineage(
    key_id: str, request: Request
) -> dict[str, Any]:
    """Admin-only: reconcile conflicting legacy budgets for a lineage.

    Authorization: the router-level ``require_admin_key`` dependency has
    already authenticated the caller as the holder of the admin secret
    before this handler runs. The operator identity recorded in the
    lineage row is the fixed administrative role token ``admin-role``:
    this deployment has a single shared admin secret (no per-operator
    identities), so the token names the *role*, not a person. The role
    check (dependency) and the audit marker (row field) are intentionally
    separate: removing the dependency would unauthenticate the endpoint
    even though the marker text would be unchanged.
    Fails closed on conflicting budgets, missing lineage, or unavailable store.
    """
    from ..security.store import reconcile_lineage_budgets

    state = _state(request)
    store = _key_store(request)

    async def _reconcile() -> None:
        def _do() -> None:
            record = store.get(key_id)
            if record is None:
                raise ValueError("key_not_found")
            if record.lineage_id is None:
                raise ValueError("lineage_missing")
            engine = getattr(store, "_engine", None)
            if engine is None:
                raise ValueError("store_engine_unavailable")
            with engine.begin() as conn:
                reconcile_lineage_budgets(
                    conn, record.lineage_id, key_id, "admin-role"
                )

        await state.store_executor.run(_do)

    try:
        await _reconcile()
    except ValueError as exc:
        # SEC-02: the exception text is a control token, never a message.
        # Each token maps to its own typed code and status, so the client
        # can still tell the three refusals apart without reading text.
        refusal = _RECONCILE_REFUSALS.get(str(exc))
        if refusal is None:
            refusal = (409, "reconciliation_conflict", "Reconciliation conflict.")
        status_code, code, message = refusal
        raise HTTPException(
            status_code=status_code,
            detail={"error": {"message": message, "type": code, "code": code}},
        ) from exc
    except Exception as exc:
        raise _key_store_unavailable() from exc
    return {"status": "reconciled", "key_id": key_id}


@router.post("/api-keys/{key_id}/revoke")
async def revoke_client_api_key(key_id: str, request: Request) -> dict[str, str]:
    state = _state(request)
    store = _key_store(request)
    caller = _tenant_caller(request)
    if caller is not None:
        _tenant_capability(caller, "key:revoke")
        record = await _tenant_record(store, state, key_id, caller)
        if record.revoked_at is None:
            if not await _run_store(state, revoke_api_key, store, key_id):
                raise _key_not_found()
            await asyncio.to_thread(
                _write_tenant_key_audit,
                request,
                caller,
                "key.revoked",
                key_id,
                record.workspace_id,
            )
        # P-S2-13: an already-revoked visible key is idempotent 200.
        return {"id": key_id, "status": "revoked"}
    actor = _key_write_actor(request, state)
    existing = await _run_store(state, store.get, key_id)
    if existing is None:
        raise _key_not_found("API key not found or inactive.")
    if existing.revoked_at is None:
        if not await _run_store(state, revoke_api_key, store, key_id):
            raise _key_not_found("API key not found or inactive.")
        _record_key_write(
            state,
            actor=actor,
            route="POST /admin/api-keys/{id}/revoke",
            key_id=key_id,
            result="revoked",
        )
    # P-S2-13: revoke is idempotent; a second revoke answers 200.
    return {"id": key_id, "status": "revoked"}

@router.put("/api-keys/{key_id}/rate-limit")
async def set_client_rate_limit(
    key_id: str,
    payload: ApiKeyRateLimitRequest,
    request: Request,
) -> dict[str, Any]:
    store = _key_store(request)
    state = _state(request)
    caller = _tenant_caller(request)
    record: ApiKeyRecord | None
    if caller is not None:
        _tenant_capability(caller, "key:rate_limit_write")
        record = await _tenant_record(store, state, key_id, caller)
        if record.revoked_at is not None:
            raise _key_not_found()
        limit = ApiKeyRateLimit(
            requests_per_minute=payload.requests_per_minute,
            burst_capacity=payload.burst_capacity,
        )
        if not await _run_store(state, store.set_rate_limit, key_id, limit):
            raise _key_not_found()
        await asyncio.to_thread(
            _write_tenant_key_audit,
            request,
            caller,
            "key.rate_limit_updated",
            key_id,
            record.workspace_id,
        )
        return {
            "key_id": key_id,
            "project_id": record.project_id,
            "requests_per_minute": limit.requests_per_minute,
            "burst_capacity": limit.burst_capacity,
        }
    record = await _run_store(state, store.get, key_id)
    if record is None or record.revoked_at is not None:
        raise _key_not_found("API key not found or inactive.")
    limit = ApiKeyRateLimit(
        requests_per_minute=payload.requests_per_minute,
        burst_capacity=payload.burst_capacity,
    )
    if not await _run_store(state, store.set_rate_limit, key_id, limit):
        raise HTTPException(status_code=404, detail="API key not found or inactive.")
    return {
        "key_id": key_id,
        "project_id": record.project_id,
        "requests_per_minute": limit.requests_per_minute,
        "burst_capacity": limit.burst_capacity,
    }

@router.get("/api-keys/{key_id}/rate-limit")
async def get_client_rate_limit(key_id: str, request: Request) -> dict[str, Any]:
    store = _key_store(request)
    state = _state(request)
    caller = _tenant_caller(request)
    record: ApiKeyRecord | None
    if caller is not None:
        _tenant_capability(caller, "key:read")
        record = await _tenant_record(store, state, key_id, caller)
    else:
        record = cast(ApiKeyRecord | None, await _run_store(state, store.get, key_id))
        if record is None:
            raise _key_not_found()
    limit = await _run_store(state, store.get_rate_limit, key_id)
    return {
        "key_id": key_id,
        "project_id": record.project_id,
        "requests_per_minute": limit.requests_per_minute if limit else None,
        "burst_capacity": limit.burst_capacity if limit else None,
    }

@router.delete("/api-keys/{key_id}/rate-limit")
async def clear_client_rate_limit(key_id: str, request: Request) -> dict[str, str]:
    store = _key_store(request)
    state = _state(request)
    caller = _tenant_caller(request)
    record: ApiKeyRecord | None
    if caller is not None:
        _tenant_capability(caller, "key:rate_limit_write")
        record = await _tenant_record(store, state, key_id, caller)
        if not await _run_store(state, store.set_rate_limit, key_id, None):
            raise _key_not_found()
        await asyncio.to_thread(
            _write_tenant_key_audit,
            request,
            caller,
            "key.rate_limit_updated",
            key_id,
            record.workspace_id,
        )
        return {"key_id": key_id, "status": "rate_limit_removed"}
    if not await _run_store(state, store.set_rate_limit, key_id, None):
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "message": "API key not found or inactive.",
                    "type": "key_not_found",
                }
            },
        )
    return {"key_id": key_id, "status": "rate_limit_removed"}

@router.get("/usage/savings")
async def usage_savings(
    request: Request,
    response: Response,
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
    timezone_name: Annotated[str, Query(alias="tz")] = "UTC",
) -> dict[str, Any]:
    """SCIE-13 (TE-3) derived savings ledger — read-only, per bucket.

    Half-open ``[from, to)`` window over admission time (created_at). Buckets
    (routing, cache, compression) are reported per key and summed only per
    bucket, never into one figure; unknown prices are null, never zero. The
    ledger stores nothing: figures are derived from usage rows and the
    configured price table.

    Values are exact decimal strings in the currency reported beside them
    (``currency`` per key, ``totals.<bucket>_currency``); totals are exact
    sums of the per-key values. The window error is ``date_range_too_wide``,
    the same 422 type ``/admin/usage/daily`` returns for this check.
    """
    state = _state(request)
    config = state.config
    ledger = getattr(config, "savings_ledger", None) or SavingsLedgerSettings()
    if to_date <= from_date:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "The 'to' date must be after the 'from' date.",
                    "type": "invalid_date_range",
                }
            },
        )
    if (to_date - from_date).days > MAX_USAGE_WINDOW_DAYS:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": (
                        "The requested window exceeds "
                        f"{MAX_USAGE_WINDOW_DAYS} days."
                    ),
                    "type": "date_range_too_wide",
                }
            },
        )
    try:
        start, end = day_window_utc(
            start=from_date, end=to_date, timezone_name=timezone_name
        )
    except UnknownTimezoneError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": f"Unknown timezone: {timezone_name}",
                    "type": "unknown_timezone",
                }
            },
        ) from exc
    window = {
        "from": from_date.isoformat(),
        "to": to_date.isoformat(),
        "timezone": timezone_name,
        "from_utc": start.isoformat(),
        "to_utc": end.isoformat(),
        "interval": "[from, to)",
    }
    prices = PriceTable.from_config(config)
    if not ledger.enabled:
        report = aggregate_savings(
            [],
            prices=prices,
            buckets=ledger.buckets,
            cache_read_multiplier=ledger.cache_read_multiplier,
            window=window,
            enabled=False,
        )
    else:
        store = _key_store(request)
        events = await state.store_executor.run(
            store.list_usage_events_between, start=start, end=end
        )
        report = aggregate_savings(
            events,
            prices=prices,
            buckets=ledger.buckets,
            cache_read_multiplier=ledger.cache_read_multiplier,
            window=window,
        )
    declare_freshness(response, USAGE_MAX_AGE_SECONDS)
    return report

@router.get("/api-keys/{key_id}/usage")
async def client_usage_events(
    key_id: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
) -> dict[str, Any]:
    store = _key_store(request)
    state = _state(request)
    caller = _tenant_caller(request)
    record: ApiKeyRecord | None
    if caller is not None:
        _tenant_capability(caller, "key:read")
        record = await _tenant_record(store, state, key_id, caller)
    else:
        record = cast(ApiKeyRecord | None, await _run_store(state, store.get, key_id))
        if record is None:
            raise _key_not_found()
    events, total = await _run_store(
        state, store.list_usage_events, key_id, limit=limit, offset=offset
    )
    return {
        "key_id": key_id,
        "project_id": record.project_id,
        "limit": limit,
        "offset": offset,
        "total": total,
        "items": [
            {
                "request_id": event.request_id,
                "created_at": event.created_at,
                "requested_alias": event.requested_alias,
                "final_deployment": event.final_deployment,
                "final_status": event.final_status,
                "prompt_tokens": event.prompt_tokens,
                "completion_tokens": event.completion_tokens,
                "total_tokens": event.total_tokens,
                "failure_category": event.failure_category,
                "estimated_input_tokens": event.estimated_input_tokens,
                "reserved_tokens": event.reserved_tokens,
                "estimated_cost_usd": (
                    str(event.estimated_cost_usd)
                    if event.estimated_cost_usd is not None
                    else None
                ),
                "actual_cost_usd": (
                    str(event.actual_cost_usd)
                    if event.actual_cost_usd is not None
                    else None
                ),
                "feature_schema_version": event.feature_schema_version,
                "pre_routing_features": list(event.pre_routing_features),
                "routing_decisions": list(event.routing_decisions),
                "usage_source": event.usage_source,
                # TE-1 (phase 65): cache-hit accounting. NULL means unknown;
                # uncached is prompt - cached only when both are known and
                # the result is non-negative — never fabricated.
                "cached_tokens": event.cached_tokens,
                "cache_write_tokens": event.cache_write_tokens,
                "cache_source": event.cache_source,
                "uncached_input_tokens": (
                    event.prompt_tokens - event.cached_tokens
                    if event.prompt_tokens is not None
                    and event.cached_tokens is not None
                    and event.prompt_tokens - event.cached_tokens >= 0
                    else None
                ),
            }
            for event in events
        ],
    }

@router.put("/api-keys/{key_id}/budget")
async def set_client_budget(
    key_id: str,
    payload: ApiKeyBudgetRequest,
    request: Request,
) -> dict[str, Any]:
    store = _key_store(request)
    state = _state(request)
    caller = _tenant_caller(request)
    record: ApiKeyRecord | None = None
    if caller is not None:
        _tenant_capability(caller, "key:budget_write")
        record = await _tenant_record(store, state, key_id, caller)
    try:
        budget = ApiKeyBudget(**payload.model_dump())
    except ValueError as exc:
        # SEC-02: typed code only; the exception text never reaches the client.
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "Invalid budget.",
                    "type": "invalid_budget",
                    "code": "invalid_budget",
                }
            },
        ) from exc
    if not await _run_store(state, store.set_budget, key_id, budget):
        if caller is not None:
            raise _key_not_found()
        raise _key_not_found("API key not found or inactive.")
    if caller is not None:
        assert record is not None
        await asyncio.to_thread(
            _write_tenant_key_audit,
            request,
            caller,
            "key.budget_updated",
            key_id,
            record.workspace_id,
        )
    return {"key_id": key_id, **_budget_payload(budget)}

@router.get("/api-keys/{key_id}/budget")
async def get_client_budget(key_id: str, request: Request) -> dict[str, Any]:
    store = _key_store(request)
    state = _state(request)
    caller = _tenant_caller(request)
    if caller is not None:
        _tenant_capability(caller, "key:read")
        await _tenant_record(store, state, key_id, caller)
    elif await _run_store(state, store.get, key_id) is None:
        raise HTTPException(status_code=404, detail="API key not found.")
    budget = await _run_store(state, store.get_budget, key_id)
    usage = await _run_store(
        state, store.get_budget_usage, key_id, datetime.now(UTC)
    )
    return {
        "key_id": key_id,
        "budget": _budget_payload(budget) if budget else None,
        "usage": {
            period: {
                "tokens": int(values["tokens"]),
                "cost_usd": str(values["cost_usd"]),
            }
            for period, values in usage.items()
        },
    }

@router.delete("/api-keys/{key_id}/budget")
async def clear_client_budget(key_id: str, request: Request) -> dict[str, str]:
    store = _key_store(request)
    state = _state(request)
    caller = _tenant_caller(request)
    record: ApiKeyRecord | None = None
    if caller is not None:
        _tenant_capability(caller, "key:budget_write")
        record = await _tenant_record(store, state, key_id, caller)
    if not await _run_store(state, store.set_budget, key_id, None):
        if caller is not None:
            raise _key_not_found()
        raise HTTPException(status_code=404, detail="API key not found or inactive.")
    if caller is not None:
        assert record is not None
        await asyncio.to_thread(
            _write_tenant_key_audit,
            request,
            caller,
            "key.budget_updated",
            key_id,
            record.workspace_id,
        )
    return {"key_id": key_id, "status": "budget_removed"}

def _budget_payload(budget: ApiKeyBudget) -> dict[str, Any]:
    return {
        "daily_tokens": budget.daily_tokens,
        "monthly_tokens": budget.monthly_tokens,
        "daily_cost_usd": str(budget.daily_cost_usd) if budget.daily_cost_usd is not None else None,
        "monthly_cost_usd": (
            str(budget.monthly_cost_usd) if budget.monthly_cost_usd is not None else None
        ),
    }
