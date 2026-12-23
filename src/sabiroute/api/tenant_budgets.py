"""S3 (WP-04, Phase 82): tenant workspace-budget routes.

Four routes on the S1 tenant plane, mounted only when ``cloud_account.enabled``
is true (``main.py``): two reads, two writes. Tenant session only; the operator
credential never opens them; legacy operator per-key budget routes are not
touched. Bodies are validated here (not by pydantic) so every validation
failure uses the S1 envelope ``{"detail":{"error":{"type","message"}}}``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any, cast

from fastapi import APIRouter, Body, Depends, Request, Response

from ..security.tenant_authorize import Capability
from ..security.workspace_budgets import (
    BudgetValidationError,
    period_bounds,
    validate_budget_set,
)
from .tenant_admin import (
    REQUEST_ID_HEADER,
    Caller,
    _error,
    _invalid,
    _not_found,
    _now,
    _request_id,
    _require,
    _run,
    _state,
    _tenancy,
    resolve_tenant_caller_read,
    resolve_tenant_caller_write,
)

router = APIRouter(prefix="/admin", tags=["tenant-budgets"])

_ACTIVITY_DEFAULT_DAYS = 30
_ACTIVITY_MAX_ROWS = 200
_LONGEST_FIRST = ("lifetime", "monthly", "weekly", "daily")


def _budget_store(request: Request) -> Any:
    store = getattr(_state(request), "key_store", None)
    if store is None:
        raise _error(503, "budget_store_unavailable", "Budget store is unavailable.")
    return cast(Any, store)


async def _scoped_workspace(
    request: Request, caller: Caller, workspace_id: str, capability: Capability
) -> Any:
    store = _tenancy(request)
    ws = await _run(store.get_workspace, caller.organisation.id, workspace_id)
    if ws is None:
        raise _not_found()
    _require(caller, capability, workspace_id=workspace_id)
    return ws


async def _budget_view(request: Request, workspace_id: str) -> dict[str, Any]:
    store = _budget_store(request)
    budgets = await _run(store.get_workspace_budgets, workspace_id)
    settings = await _run(store.get_workspace_settings, workspace_id)
    now = _now(request)
    by_interval = {row["interval"]: row for row in budgets}
    items: list[dict[str, Any]] = []
    for interval in _LONGEST_FIRST:
        row = by_interval.get(interval)
        if row is None:
            continue
        start, end = period_bounds(interval, now)
        spent = int(await _run(store.get_workspace_budget_spend, workspace_id, interval, start))
        limit = int(row["limit_micro_usd"])
        items.append(
            {
                "id": row["id"],
                "interval": interval,
                "limit_micro_usd": limit,
                "spent_micro_usd": spent,
                "period_start": start.isoformat(),
                "period_end": end.isoformat() if end is not None else None,
                "exceeded": spent >= limit,
            }
        )
    return {
        "budgets": items,
        "include_byok_spend": bool(settings["include_byok_spend"]),
    }


@router.get("/workspaces/{workspace_id}/budgets")
async def get_workspace_budgets(
    workspace_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_read)],
) -> dict[str, Any]:
    await _scoped_workspace(request, caller, workspace_id, Capability.WORKSPACE_READ)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return await _budget_view(request, workspace_id)


@router.put("/workspaces/{workspace_id}/budgets")
async def put_workspace_budgets(
    workspace_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_write)],
    body: Annotated[Any, Body()] = None,
) -> dict[str, Any]:
    ws = await _scoped_workspace(request, caller, workspace_id, Capability.ORG_EDIT)
    if getattr(ws, "archived_at", None) is not None:
        raise _invalid("Workspace is archived.")
    if not isinstance(body, dict) or set(body.keys()) != {"budgets"}:
        raise _invalid("body must be exactly {'budgets': [...]}.")
    try:
        validated = validate_budget_set(body["budgets"])
    except BudgetValidationError as exc:
        raise _invalid(str(exc)) from None
    store = _budget_store(request)
    now = _now(request)
    await _run(
        store.set_workspace_budgets,
        workspace_id,
        validated,
        actor_member_id=caller.member.id,
        now=now,
    )
    tenancy = _tenancy(request)
    await _run(
        tenancy.write_audit,
        caller.organisation.id,
        "workspace.budget_updated",
        actor_member_id=caller.member.id,
        workspace_id=workspace_id,
        target_type="workspace_budget",
        target_id=workspace_id,
        request_id=_request_id(request),
        now=now,
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return await _budget_view(request, workspace_id)


@router.patch("/workspaces/{workspace_id}/settings")
async def patch_workspace_settings(
    workspace_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_write)],
    body: Annotated[Any, Body()] = None,
) -> dict[str, Any]:
    ws = await _scoped_workspace(request, caller, workspace_id, Capability.ORG_EDIT)
    if getattr(ws, "archived_at", None) is not None:
        raise _invalid("Workspace is archived.")
    if not isinstance(body, dict) or not set(body.keys()) <= {"include_byok_spend"}:
        raise _invalid("unknown or malformed settings field.")
    if "include_byok_spend" not in body:
        raise _invalid("include_byok_spend is required.")
    value = body["include_byok_spend"]
    if not isinstance(value, bool):
        raise _invalid("include_byok_spend must be a boolean.")
    store = _budget_store(request)
    now = _now(request)
    await _run(
        store.set_workspace_settings,
        workspace_id,
        include_byok_spend=value,
        actor_member_id=caller.member.id,
        now=now,
    )
    tenancy = _tenancy(request)
    await _run(
        tenancy.write_audit,
        caller.organisation.id,
        "workspace.settings_updated",
        actor_member_id=caller.member.id,
        workspace_id=workspace_id,
        target_type="workspace_settings",
        target_id=workspace_id,
        request_id=_request_id(request),
        now=now,
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"include_byok_spend": bool(value)}


@router.get("/workspaces/{workspace_id}/budgets/activity")
async def get_workspace_budget_activity(
    workspace_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_read)],
) -> dict[str, Any]:
    await _scoped_workspace(request, caller, workspace_id, Capability.WORKSPACE_BUDGET_ACTIVITY)
    store = _budget_store(request)
    since = _now(request) - timedelta(days=_ACTIVITY_DEFAULT_DAYS)
    rows = await _run(
        store.list_workspace_budget_activity,
        workspace_id,
        since=since,
        limit=_ACTIVITY_MAX_ROWS,
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    items = [
        {
            "at": row["created_at"].isoformat() if row.get("created_at") else None,
            "request_id": row["request_id"],
            "key_id": row["key_id"],
        }
        for row in rows
    ]
    return {"items": items}
