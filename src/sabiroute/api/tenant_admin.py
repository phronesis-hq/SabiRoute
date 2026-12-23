"""S1 (WP-02, Phase 58) — tenant member routes: human auth, sessions, six roles.

Accepted scope: ``docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md`` §3.3 (24
routes), §5. Every route is registered only when ``cloud_account.enabled`` is
true (default false); a request-time gate returns 403 ``cloud_account_disabled``
if the flag is off. Tenant requests authenticate only by the ``sabi_session``
cookie; the operator admin key never opens these routes and a tenant session
never opens the operator routes. Nothing here imports ``api/admin.py``.
"""

from __future__ import annotations

import asyncio
import base64
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ..gateway import GatewayState
from ..security.tenancy_store import (
    INVITATION_TTL_SECONDS,
    ORG_ROLES,
    WORKSPACE_ROLES,
    Invitation,
    Member,
    Organisation,
    Session,
    SqlTenancyStore,
    TenancyConflictError,
    TenancyError,
    Workspace,
    normalise_email,
    normalise_slug,
)
from ..security.tenant_auth import (
    PasswordPolicyError,
    check_password_policy,
    digest_text,
    hash_password,
    login_key_digest,
    mask_email,
    needs_rehash,
    new_token,
    token_digest,
    verify_password,
)
from ..security.tenant_authorize import (
    Capability,
    Decision,
    RoleGrant,
    authorize,
    can_assign_role,
    can_see_email,
)

COOKIE_NAME = "sabi_session"
CSRF_HEADER = "X-Sabi-Tenant-Request"
REQUEST_ID_HEADER = "X-SabiRoute-Request-Id"
_UNKNOWN_ORG = "*"

tenant_auth_router = APIRouter(prefix="/admin/auth", tags=["tenant-auth"])
tenant_org_router = APIRouter(prefix="/admin", tags=["tenant-admin"])


# ---------------------------------------------------------------------------
# Errors (spec §5.5) — {"error": {"type", "message"}}, never echoing secrets
# ---------------------------------------------------------------------------


def _error(
    status: int, kind: str, message: str, *, headers: dict[str, str] | None = None
) -> HTTPException:
    return HTTPException(
        status_code=status, detail={"error": {"type": kind, "message": message}}, headers=headers
    )


def _unauthenticated() -> HTTPException:
    return _error(401, "unauthenticated", "Authentication required.")


def _forbidden(message: str = "Not allowed.") -> HTTPException:
    return _error(403, "forbidden", message)


def _csrf_required() -> HTTPException:
    return _error(403, "csrf_header_required", "Header X-Sabi-Tenant-Request: 1 is required.")


def _not_found() -> HTTPException:
    return _error(404, "not_found", "Resource not found.")


def _conflict(message: str = "Conflict.") -> HTTPException:
    return _error(409, "conflict", message)


def _gone() -> HTTPException:
    return _error(410, "gone", "Invitation is no longer valid.")


def _invalid(message: str = "Invalid request.") -> HTTPException:
    return _error(422, "validation_error", message)


def _rate_limited() -> HTTPException:
    return _error(429, "rate_limited", "Too many attempts. Try again later.")


def _disabled_flag() -> HTTPException:
    return _error(403, "cloud_account_disabled", "Cloud accounts are not enabled.")


# ---------------------------------------------------------------------------
# State, flags, client hashes
# ---------------------------------------------------------------------------


def _state(request: Request) -> GatewayState:
    return cast(GatewayState, request.app.state.gateway)


def _flag_enabled(request: Request) -> bool:
    state = getattr(request.app.state, "gateway", None)
    config = getattr(state, "config", None) if state is not None else None
    return bool(getattr(getattr(config, "cloud_account", None), "enabled", False))


def _tenancy(request: Request) -> SqlTenancyStore:
    store: SqlTenancyStore | None = getattr(_state(request), "tenancy_store", None)
    if store is None:
        raise _error(503, "tenancy_unavailable", "Tenant store is unavailable.")
    return store


def _now(request: Request) -> datetime:
    clock: Callable[[], datetime] | None = getattr(request.app.state, "tenant_clock", None)
    return clock() if clock is not None else datetime.now(UTC)


def _request_id(request: Request) -> str:
    existing = getattr(request.state, "tenant_request_id", None)
    if isinstance(existing, str) and existing:
        return existing
    fresh = str(uuid.uuid4())
    request.state.tenant_request_id = fresh
    return fresh


def _client_hashes(request: Request) -> tuple[str | None, str | None]:
    host = request.client.host if request.client is not None else ""
    ip_hash = digest_text("ip", host) if host else None
    agent = request.headers.get("user-agent")
    ua_hash = digest_text("ua", agent) if agent else None
    return ip_hash, ua_hash


def _gate(request: Request) -> None:
    """Router-level dependency: 403 when the flag is off; assigns a request id."""
    _request_id(request)
    if not _flag_enabled(request):
        raise _disabled_flag()


async def _run(func: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
    """Run a blocking store/KDF call off the event loop."""
    return await asyncio.to_thread(func, *args, **kwargs)


# ---------------------------------------------------------------------------
# Session dependency
# ---------------------------------------------------------------------------


class Caller:
    """The authenticated member of a tenant request."""

    __slots__ = ("member", "organisation", "roles", "session")

    def __init__(
        self,
        member: Member,
        organisation: Organisation,
        roles: tuple[Any, ...],
        session: Session,
    ) -> None:
        self.member = member
        self.organisation = organisation
        self.roles = roles
        self.session = session

    @property
    def grants(self) -> list[RoleGrant]:
        return [
            RoleGrant(role=g.role, scope_type=g.scope_type, scope_id=g.scope_id) for g in self.roles
        ]


async def _resolve_caller(request: Request, *, enforce_csrf: bool) -> Caller:
    if not _flag_enabled(request):
        raise _disabled_flag()
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise _unauthenticated()
    store = _tenancy(request)
    session = await _run(store.get_session_by_token_hash, token_digest(token))
    if session is None or session.revoked_at is not None:
        raise _unauthenticated()
    now = _now(request)
    if now >= session.expires_at or now >= session.idle_expires_at:
        raise _unauthenticated()
    member = await _run(store.get_member, session.organisation_id, session.member_id)
    organisation = await _run(store.get_organisation, session.organisation_id)
    if member is None or member.status != "active" or organisation is None:
        raise _unauthenticated()
    if organisation.status == "archived":
        raise _forbidden("Organisation is archived.")
    if enforce_csrf and request.method.upper() not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get(CSRF_HEADER) != "1":
            raise _csrf_required()
    await _run(store.touch_session, session.id, now=now)
    roles = await _run(store.list_roles, member.id)
    return Caller(member, organisation, tuple(roles), session)


async def _caller_csrf(request: Request) -> Caller:
    """Session dependency for state-changing routes (CSRF header required)."""
    return await _resolve_caller(request, enforce_csrf=True)


async def _caller_read(request: Request) -> Caller:
    """Session dependency for read-only routes."""
    return await _resolve_caller(request, enforce_csrf=False)


def _require(
    caller: Caller, capability: Capability, *, workspace_id: str | None = None
) -> Decision:
    decision = authorize(capability, caller.grants, workspace_id=workspace_id)
    if not decision.allowed:
        raise _forbidden()
    return decision


async def resolve_key_route_caller(request: Request) -> Caller:
    """S2 (P-S2-05): resolve an S1 tenant session for a key-lifecycle route.

    Same rules as every S1 tenant route: flag gate, session cookie, CSRF on
    non-GET, inactive/archived refusals, sliding touch. The caller is stored
    on ``request.state.key_tenant_caller`` so the key handlers can scope
    reads and writes to the session's organisation and roles. Never called
    for the operator credential, and never opens any non-key admin route.
    """
    return await _resolve_caller(request, enforce_csrf=True)

async def resolve_tenant_caller_read(request: Request) -> Caller:
    """S3 (WP-04): public read wrapper over the S1 tenant resolver."""
    return await _resolve_caller(request, enforce_csrf=False)

async def resolve_tenant_caller_write(request: Request) -> Caller:
    """S3 (WP-04): public write wrapper over the S1 tenant resolver (CSRF)."""
    return await _resolve_caller(request, enforce_csrf=True)

def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=7 * 24 * 3600,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(key=COOKIE_NAME, path="/")


def _org_json(org: Organisation) -> dict[str, Any]:
    return {
        "id": org.id,
        "name": org.name,
        "slug": org.slug,
        "status": org.status,
        "created_at": org.created_at.isoformat(),
    }


def _member_json(member: Member, *, email: str) -> dict[str, Any]:
    return {
        "id": member.id,
        "email": email,
        "status": member.status,
        "created_at": member.created_at.isoformat(),
    }


def _workspace_json(ws: Workspace) -> dict[str, Any]:
    return {
        "id": ws.id,
        "name": ws.name,
        "slug": ws.slug,
        "is_default": ws.is_default,
        "mode": ws.mode,
        "created_at": ws.created_at.isoformat(),
        "archived_at": ws.archived_at.isoformat() if ws.archived_at else None,
    }


def _grant_json(grant: Any) -> dict[str, Any]:
    return {
        "id": grant.id,
        "scope_type": grant.scope_type,
        "scope_id": grant.scope_id,
        "role": grant.role,
        "created_at": grant.created_at.isoformat(),
    }


def _role_json(grant: Any) -> dict[str, Any]:
    return {"scope_type": grant.scope_type, "scope_id": grant.scope_id, "role": grant.role}


def _invitation_state(inv: Invitation, now: datetime) -> str:
    if inv.accepted_at is not None:
        return "accepted"
    if inv.token_hash is None:
        return "revoked"
    if inv.expires_at is not None and inv.expires_at <= now:
        return "expired"
    return "open"


def _invitation_json(inv: Invitation, now: datetime) -> dict[str, Any]:
    return {
        "id": inv.id,
        "email": inv.email,
        "org_role": inv.org_role,
        "workspace_ids": list(inv.workspace_ids or ()),
        "status": _invitation_state(inv, now),
        "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
        "accepted_at": inv.accepted_at.isoformat() if inv.accepted_at else None,
        "created_at": inv.created_at.isoformat(),
    }


def _decode_cursor(cursor: str | None) -> str | None:
    if cursor is None:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        return raw.decode("utf-8")
    except Exception:  # noqa: BLE001
        raise _invalid("Invalid cursor.") from None


def _encode_cursor(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode("utf-8")).decode("ascii").rstrip("=")


def _paginate(
    items: list[Any], *, limit: int, cursor: str | None, key: Callable[[Any], str]
) -> tuple[list[Any], str | None]:
    after = _decode_cursor(cursor)
    if after is not None:
        index = next((i for i, it in enumerate(items) if key(it) == after), None)
        items = items[index + 1 :] if index is not None else []
    page = items[:limit]
    next_cursor = _encode_cursor(key(page[-1])) if len(items) > limit and page else None
    return page, next_cursor


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)
    organisation_slug: str | None = Field(default=None, max_length=64)


class AcceptInvitationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=8, max_length=512)
    password: str = Field(min_length=1, max_length=1024)


class OrgUpdateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=128)


class InvitationCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320)
    org_role: str | None = None
    workspace_ids: list[str] | None = None


class WorkspaceRoleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: str = Field(min_length=1, max_length=64)
    role: str = Field(min_length=1, max_length=32)


class MemberUpdateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str | None = None
    org_role: str | None = None
    workspace_roles: list[WorkspaceRoleBody] | None = None


class WorkspaceCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=128)
    slug: str = Field(min_length=1, max_length=64)
    mode: str | None = None


class WorkspaceUpdateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=128)


class WorkspaceMemberBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(min_length=1, max_length=32)


# ---------------------------------------------------------------------------
# /admin/auth (public + self)
# ---------------------------------------------------------------------------


@tenant_auth_router.post("/login")
async def login(body: LoginBody, request: Request, response: Response) -> dict[str, Any]:
    if not _flag_enabled(request):
        raise _disabled_flag()
    store = _tenancy(request)
    now = _now(request)
    try:
        email = normalise_email(body.email)
    except TenancyError:
        raise _unauthenticated() from None
    slug = body.organisation_slug
    org_key = _UNKNOWN_ORG
    slug_org: Organisation | None = None
    if slug:
        try:
            slug_norm = normalise_slug(slug)
        except TenancyError:
            raise _invalid("invalid_slug") from None
        slug_org = await _run(store.get_organisation_by_slug, slug_norm)
        org_key = slug_org.id if slug_org is not None else "?" + slug_norm
    key = login_key_digest(org_key, email)
    if await _run(store.login_locked, key, now=now) is not None:
        raise _rate_limited()
    candidates = await _run(store.list_members_by_email, email)
    if slug:
        candidates = [
            m for m in candidates if slug_org is not None and m.organisation_id == slug_org.id
        ]
    verified: list[Member] = []
    for candidate in candidates:
        ok = await _run(verify_password, body.password, candidate.password_hash)
        if ok and candidate.status == "active":
            verified.append(candidate)
    if not verified:
        await _run(store.record_login_failure, key, now=now)
        for org_id in {m.organisation_id for m in candidates}:
            await _run(store.record_login_failure, login_key_digest(org_id, email), now=now)
        raise _unauthenticated()
    if len(verified) > 1:
        await _run(store.record_login_failure, key, now=now)
        raise _invalid("ambiguous_login")
    member = verified[0]
    organisation = await _run(store.get_organisation, member.organisation_id)
    if organisation is None:
        raise _unauthenticated()
    if organisation.status == "archived":
        raise _forbidden("Organisation is archived.")
    org_key_used = login_key_digest(organisation.id, email)
    if await _run(store.login_locked, org_key_used, now=now) is not None:
        raise _rate_limited()
    failures = await _run(store.clear_login_failures, key)
    if org_key_used != key:
        failures = max(failures, await _run(store.clear_login_failures, org_key_used))
    if member.password_hash is not None and needs_rehash(member.password_hash):
        await _run(
            store.set_member_password, organisation.id, member.id, hash_password(body.password)
        )
    token = new_token()
    ip_hash, ua_hash = _client_hashes(request)
    await _run(
        store.start_session,
        organisation.id,
        member.id,
        token_digest(token),
        ip_hash=ip_hash,
        user_agent_hash=ua_hash,
        now=now,
    )
    await _run(
        store.write_audit,
        organisation.id,
        "auth.login",
        actor_member_id=member.id,
        target_type="member",
        target_id=member.id,
        request_id=_request_id(request),
        ip_hash=ip_hash,
        now=now,
    )
    _set_cookie(response, token)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"member": _member_json(member, email=member.email), "failures_cleared": failures}


@tenant_auth_router.post("/logout", status_code=204)
async def logout(
    request: Request, response: Response, caller: Annotated[Caller, Depends(_caller_csrf)]
) -> Response:
    store = _tenancy(request)
    revoked = await _run(
        store.revoke_session, caller.organisation.id, caller.member.id, caller.session.id
    )
    if revoked:
        await _run(
            store.write_audit,
            caller.organisation.id,
            "auth.logout",
            actor_member_id=caller.member.id,
            target_type="session",
            target_id=caller.session.id,
            request_id=_request_id(request),
            now=_now(request),
        )
    _clear_cookie(response)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    out = Response(status_code=204)
    out.headers[REQUEST_ID_HEADER] = _request_id(request)
    _clear_cookie(out)
    return out


@tenant_auth_router.get("/me")
async def me(
    request: Request, response: Response, caller: Annotated[Caller, Depends(_caller_read)]
) -> dict[str, Any]:
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {
        "member": _member_json(caller.member, email=caller.member.email),
        "roles": [_role_json(r) for r in caller.roles],
        "organisation": _org_json(caller.organisation),
        "mfa": "not_available",
    }


@tenant_auth_router.get("/sessions")
async def list_sessions(
    request: Request, response: Response, caller: Annotated[Caller, Depends(_caller_read)]
) -> list[dict[str, Any]]:
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    store = _tenancy(request)
    sessions = await _run(store.list_member_sessions, caller.organisation.id, caller.member.id)
    return [
        {
            "id": s.id,
            "created_at": s.created_at.isoformat(),
            "last_seen_at": s.last_seen_at.isoformat(),
            "ip_hash": s.ip_hash,
            "revoked_at": s.revoked_at.isoformat() if s.revoked_at else None,
        }
        for s in sessions
    ]


@tenant_auth_router.delete("/sessions/{session_id}", status_code=204)
async def revoke_own_session(
    session_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> Response:
    store = _tenancy(request)
    revoked = await _run(store.revoke_session, caller.organisation.id, caller.member.id, session_id)
    if not revoked:
        raise _not_found()
    await _run(
        store.write_audit,
        caller.organisation.id,
        "session.revoked",
        actor_member_id=caller.member.id,
        target_type="session",
        target_id=session_id,
        request_id=_request_id(request),
        now=_now(request),
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    out = Response(status_code=204)
    out.headers[REQUEST_ID_HEADER] = _request_id(request)
    return out


@tenant_auth_router.get("/invitations/{token}")
async def look_up_invitation(token: str, request: Request, response: Response) -> dict[str, Any]:
    if not _flag_enabled(request):
        raise _disabled_flag()
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    store = _tenancy(request)
    now = _now(request)
    inv = await _run(store.get_invitation_by_token_hash, token_digest(token))
    if inv is None or _invitation_state(inv, now) != "open":
        raise _not_found()
    organisation = await _run(store.get_organisation, inv.organisation_id)
    if organisation is None:
        raise _not_found()
    return {
        "email": mask_email(inv.email),
        "organisation_name": organisation.name,
        "org_role": inv.org_role,
        "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
    }


@tenant_auth_router.post("/invitations/accept", status_code=201)
async def accept_invitation(
    body: AcceptInvitationBody, request: Request, response: Response
) -> dict[str, Any]:
    if not _flag_enabled(request):
        raise _disabled_flag()
    store = _tenancy(request)
    now = _now(request)
    inv = await _run(store.get_invitation_by_token_hash, token_digest(body.token))
    if inv is None:
        raise _not_found()
    state = _invitation_state(inv, now)
    if state == "accepted":
        raise _conflict("Invitation already used.")
    if state in ("revoked", "expired"):
        raise _gone()
    try:
        check_password_policy(body.password)
    except PasswordPolicyError as exc:
        raise _invalid(exc.kind) from None
    organisation = await _run(store.get_organisation, inv.organisation_id)
    if organisation is None:
        raise _not_found()
    if organisation.status == "archived":
        raise _forbidden("Organisation is archived.")
    member = await _run(store.get_member_by_email, inv.organisation_id, inv.email)
    if member is None:
        raise _not_found()
    if member.status == "active":
        raise _conflict("Member is already active.")
    password_hash = await _run(hash_password, body.password)
    marked = await _run(store.mark_invitation_accepted, inv.organisation_id, inv.id, now=now)
    if not marked:
        raise _conflict("Invitation already used.")
    await _run(store.set_member_password, inv.organisation_id, member.id, password_hash)
    await _run(store.update_member_status, inv.organisation_id, member.id, "active")
    if inv.org_role in ORG_ROLES:
        try:
            await _run(store.grant_role, inv.organisation_id, member.id, inv.org_role, now=now)
        except TenancyConflictError:
            pass
    for ws_id in inv.workspace_ids or ():
        try:
            await _run(
                store.grant_role,
                inv.organisation_id,
                member.id,
                "workspace_member",
                scope_id=ws_id,
                now=now,
            )
        except (TenancyConflictError, TenancyError):
            pass
    token = new_token()
    ip_hash, ua_hash = _client_hashes(request)
    await _run(
        store.start_session,
        inv.organisation_id,
        member.id,
        token_digest(token),
        ip_hash=ip_hash,
        user_agent_hash=ua_hash,
        now=now,
    )
    await _run(
        store.write_audit,
        inv.organisation_id,
        "invitation.accepted",
        actor_member_id=member.id,
        target_type="invitation",
        target_id=inv.id,
        request_id=_request_id(request),
        ip_hash=ip_hash,
        now=now,
    )
    _set_cookie(response, token)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    refreshed = await _run(store.get_member, inv.organisation_id, member.id)
    return {"member": _member_json(refreshed or member, email=member.email)}


# ---------------------------------------------------------------------------
# /admin/org (organisation, members, invitations, workspaces, audit)
# ---------------------------------------------------------------------------


@tenant_org_router.get("/org")
async def get_org(
    request: Request, response: Response, caller: Annotated[Caller, Depends(_caller_read)]
) -> dict[str, Any]:
    _require(caller, Capability.ORG_READ)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return _org_json(caller.organisation)


@tenant_org_router.patch("/org")
async def update_org(
    body: OrgUpdateBody,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> dict[str, Any]:
    _require(caller, Capability.ORG_EDIT)
    store = _tenancy(request)
    try:
        await _run(store.update_organisation_name, caller.organisation.id, body.name)
    except TenancyError as exc:
        raise _invalid(exc.kind) from None
    await _run(
        store.write_audit,
        caller.organisation.id,
        "org.updated",
        actor_member_id=caller.member.id,
        target_type="organisation",
        target_id=caller.organisation.id,
        request_id=_request_id(request),
        now=_now(request),
    )
    org = await _run(store.get_organisation, caller.organisation.id)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return _org_json(org or caller.organisation)


async def _members_with_roles(
    store: SqlTenancyStore, organisation_id: str
) -> list[tuple[Member, list[Any]]]:
    members = await _run(store.list_members, organisation_id)
    grants = await _run(store.list_roles_for_organisation, organisation_id)
    by_member: dict[str, list[Any]] = {}
    for grant in grants:
        by_member.setdefault(grant.member_id, []).append(grant)
    return [(m, by_member.get(m.id, [])) for m in members]


@tenant_org_router.get("/org/members")
async def list_org_members(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_read)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    _require(caller, Capability.ORG_MEMBERS_READ)
    store = _tenancy(request)
    pairs = await _members_with_roles(store, caller.organisation.id)
    full = can_see_email(caller.grants)
    page, next_cursor = _paginate(pairs, limit=limit, cursor=cursor, key=lambda p: p[0].id)
    items = [
        {
            **_member_json(m, email=m.email if full else mask_email(m.email)),
            "roles": [_role_json(g) for g in grants],
        }
        for m, grants in page
    ]
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"items": items, "next_cursor": next_cursor}


@tenant_org_router.post("/org/members/invitations", status_code=201)
async def create_invitation(
    body: InvitationCreateBody,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> dict[str, Any]:
    _require(caller, Capability.ORG_INVITE)
    store = _tenancy(request)
    now = _now(request)
    try:
        email = normalise_email(body.email)
    except TenancyError:
        raise _invalid("invalid_email") from None
    if body.org_role is not None and (
        body.org_role not in ORG_ROLES or body.org_role == "org_owner"
    ):
        raise _invalid("invalid_org_role")
    existing_member = await _run(store.get_member_by_email, caller.organisation.id, email)
    if existing_member is not None:
        raise _conflict("Member already exists.")
    open_inv = await _run(store.open_invitation_for_email, caller.organisation.id, email)
    if open_inv is not None and _invitation_state(open_inv, now) == "open":
        raise _conflict("An open invitation already exists.")
    for ws_id in body.workspace_ids or []:
        if await _run(store.get_workspace, caller.organisation.id, ws_id) is None:
            raise _invalid("workspace_not_in_organisation")
    expires = now + timedelta(seconds=INVITATION_TTL_SECONDS)
    try:
        member = await _run(store.create_member, caller.organisation.id, email, now=now)
        inv = await _run(
            store.create_invitation,
            caller.organisation.id,
            email,
            org_role=body.org_role,
            workspace_ids=body.workspace_ids,
            expires_at=expires,
            created_by_member_id=caller.member.id,
            now=now,
        )
    except TenancyConflictError as exc:
        raise _conflict(exc.kind) from None
    except TenancyError as exc:
        raise _invalid(exc.kind) from None
    token = new_token()
    await _run(store.issue_invitation_token, caller.organisation.id, inv.id, token_digest(token))
    await _run(
        store.write_audit,
        caller.organisation.id,
        "invitation.issued",
        actor_member_id=caller.member.id,
        target_type="invitation",
        target_id=inv.id,
        request_id=_request_id(request),
        now=now,
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {
        "id": inv.id,
        "member_id": member.id,
        "email": inv.email,
        "org_role": inv.org_role,
        "workspace_ids": list(inv.workspace_ids or ()),
        "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
        "token": token,
    }


@tenant_org_router.get("/org/invitations")
async def list_invitations(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_read)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    _require(caller, Capability.ORG_MEMBERS_READ)
    store = _tenancy(request)
    now = _now(request)
    invitations = await _run(store.list_invitations, caller.organisation.id)
    page, next_cursor = _paginate(invitations, limit=limit, cursor=cursor, key=lambda i: i.id)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"items": [_invitation_json(i, now) for i in page], "next_cursor": next_cursor}


@tenant_org_router.post("/org/invitations/{invitation_id}/revoke")
async def revoke_invitation(
    invitation_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> dict[str, Any]:
    _require(caller, Capability.ORG_INVITE)
    store = _tenancy(request)
    inv = await _run(store.get_invitation, caller.organisation.id, invitation_id)
    if inv is None:
        raise _not_found()
    revoked = await _run(store.revoke_invitation, caller.organisation.id, invitation_id)
    if not revoked:
        raise _conflict("Invitation cannot be revoked.")
    await _run(
        store.write_audit,
        caller.organisation.id,
        "invitation.revoked",
        actor_member_id=caller.member.id,
        target_type="invitation",
        target_id=invitation_id,
        request_id=_request_id(request),
        now=_now(request),
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"id": invitation_id, "status": "revoked"}


@tenant_org_router.patch("/org/members/{member_id}")
async def update_member(
    member_id: str,
    body: MemberUpdateBody,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> dict[str, Any]:
    _require(caller, Capability.ORG_MEMBERS_EDIT)
    store = _tenancy(request)
    now = _now(request)
    org_id = caller.organisation.id
    member = await _run(store.get_member, org_id, member_id)
    if member is None:
        raise _not_found()
    all_roles = await _run(store.list_roles, member_id)
    current = [g.role for g in all_roles if g.scope_type == "org"]
    if body.status is not None and body.status not in ("active", "disabled"):
        raise _invalid("invalid_status")
    if body.org_role is not None:
        if body.org_role not in ORG_ROLES:
            raise _invalid("invalid_org_role")
        if not can_assign_role(caller.grants, body.org_role).allowed:
            raise _forbidden()
    for wr in body.workspace_roles or []:
        if wr.role not in WORKSPACE_ROLES:
            raise _invalid("invalid_workspace_role")
        ws = await _run(store.get_workspace, org_id, wr.workspace_id)
        if ws is None:
            raise _not_found()
        if not can_assign_role(caller.grants, wr.role, workspace_id=wr.workspace_id).allowed:
            raise _forbidden()
    removing_owner = "org_owner" in current and (
        (body.org_role is not None and body.org_role != "org_owner") or body.status == "disabled"
    )
    if removing_owner and await _run(store.count_org_owners, org_id) <= 1:
        raise _conflict("last_org_owner")
    changed = False
    if body.status is not None and body.status != member.status:
        await _run(store.update_member_status, org_id, member_id, body.status)
        changed = True
        if body.status == "disabled":
            await _run(store.revoke_member_sessions, org_id, member_id, now=now)
        await _run(
            store.write_audit,
            org_id,
            "member.status_changed",
            actor_member_id=caller.member.id,
            target_type="member",
            target_id=member_id,
            request_id=_request_id(request),
            now=now,
        )
    if body.org_role is not None and body.org_role not in current:
        for role in current:
            await _run(store.revoke_org_role, org_id, member_id, role)
        await _run(store.grant_role, org_id, member_id, body.org_role, now=now)
        await _run(store.revoke_member_sessions, org_id, member_id, now=now)
        changed = True
        await _run(
            store.write_audit,
            org_id,
            "member.role_changed",
            actor_member_id=caller.member.id,
            target_type="member",
            target_id=member_id,
            request_id=_request_id(request),
            now=now,
        )
    for wr in body.workspace_roles or []:
        existing = [
            g.role
            for g in all_roles
            if g.scope_type == "workspace" and g.scope_id == wr.workspace_id
        ]
        if wr.role in existing:
            continue
        for old in existing:
            await _run(store.revoke_workspace_role, org_id, member_id, wr.workspace_id, old)
        await _run(store.grant_role, org_id, member_id, wr.role, scope_id=wr.workspace_id, now=now)
        await _run(store.revoke_member_sessions, org_id, member_id, now=now)
        changed = True
        await _run(
            store.write_audit,
            org_id,
            "workspace.role_changed",
            actor_member_id=caller.member.id,
            workspace_id=wr.workspace_id,
            target_type="member",
            target_id=member_id,
            request_id=_request_id(request),
            now=now,
        )
    refreshed = await _run(store.get_member, org_id, member_id)
    final = refreshed or member
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"member": _member_json(final, email=final.email), "changed": changed}


@tenant_org_router.delete("/org/members/{member_id}", status_code=204)
async def delete_member(
    member_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> Response:
    _require(caller, Capability.ORG_MEMBERS_REMOVE)
    store = _tenancy(request)
    org_id = caller.organisation.id
    member = await _run(store.get_member, org_id, member_id)
    if member is None:
        raise _not_found()
    roles = [g.role for g in await _run(store.list_roles, member_id)]
    if "org_owner" in roles and await _run(store.count_org_owners, org_id) <= 1:
        raise _conflict("last_org_owner")
    await _run(store.revoke_member_sessions, org_id, member_id, now=_now(request))
    deleted = await _run(store.delete_member, org_id, member_id)
    if not deleted:
        raise _not_found()
    await _run(
        store.write_audit,
        org_id,
        "member.removed",
        actor_member_id=caller.member.id,
        target_type="member",
        target_id=member_id,
        request_id=_request_id(request),
        now=_now(request),
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    out = Response(status_code=204)
    out.headers[REQUEST_ID_HEADER] = _request_id(request)
    return out


@tenant_org_router.get("/org/workspaces")
async def list_workspaces(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_read)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    _require(caller, Capability.ORG_READ)
    store = _tenancy(request)
    workspaces = await _run(store.list_workspaces, caller.organisation.id)
    page, next_cursor = _paginate(workspaces, limit=limit, cursor=cursor, key=lambda w: w.id)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"items": [_workspace_json(w) for w in page], "next_cursor": next_cursor}


@tenant_org_router.post("/org/workspaces", status_code=201)
async def create_workspace(
    body: WorkspaceCreateBody,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> dict[str, Any]:
    _require(caller, Capability.ORG_WORKSPACES_CREATE)
    store = _tenancy(request)
    try:
        ws = await _run(
            store.create_workspace, caller.organisation.id, body.name, body.slug, mode=body.mode
        )
    except TenancyConflictError as exc:
        raise _conflict(exc.kind) from None
    except TenancyError as exc:
        raise _invalid(exc.kind) from None
    await _run(
        store.write_audit,
        caller.organisation.id,
        "workspace.created",
        actor_member_id=caller.member.id,
        workspace_id=ws.id,
        target_type="workspace",
        target_id=ws.id,
        request_id=_request_id(request),
        now=_now(request),
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"workspace": _workspace_json(ws)}


async def _workspace_scoped(
    request: Request, caller: Caller, workspace_id: str, capability: Capability
) -> Workspace:
    store = _tenancy(request)
    ws: Workspace | None = await _run(store.get_workspace, caller.organisation.id, workspace_id)
    if ws is None:
        raise _not_found()
    _require(caller, capability, workspace_id=workspace_id)
    return ws


@tenant_org_router.get("/org/workspaces/{workspace_id}")
async def get_workspace(
    workspace_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_read)],
) -> dict[str, Any]:
    ws = await _workspace_scoped(request, caller, workspace_id, Capability.WORKSPACE_READ)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"workspace": _workspace_json(ws)}


@tenant_org_router.patch("/org/workspaces/{workspace_id}")
async def update_workspace(
    workspace_id: str,
    body: WorkspaceUpdateBody,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> dict[str, Any]:
    await _workspace_scoped(request, caller, workspace_id, Capability.WORKSPACE_EDIT)
    store = _tenancy(request)
    try:
        await _run(store.update_workspace_name, caller.organisation.id, workspace_id, body.name)
    except TenancyError as exc:
        raise _invalid(exc.kind) from None
    await _run(
        store.write_audit,
        caller.organisation.id,
        "workspace.updated",
        actor_member_id=caller.member.id,
        workspace_id=workspace_id,
        target_type="workspace",
        target_id=workspace_id,
        request_id=_request_id(request),
        now=_now(request),
    )
    ws = await _run(store.get_workspace, caller.organisation.id, workspace_id)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"workspace": _workspace_json(ws)}


@tenant_org_router.post("/org/workspaces/{workspace_id}/archive")
async def archive_workspace(
    workspace_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> dict[str, Any]:
    ws_found = await _workspace_scoped(request, caller, workspace_id, Capability.WORKSPACE_ARCHIVE)
    store = _tenancy(request)
    try:
        ws = await _run(
            store.archive_workspace, caller.organisation.id, ws_found.id, now=_now(request)
        )
    except TenancyConflictError as exc:
        raise _conflict(exc.kind) from None
    if ws is None:
        raise _not_found()
    await _run(
        store.write_audit,
        caller.organisation.id,
        "workspace.archived",
        actor_member_id=caller.member.id,
        workspace_id=workspace_id,
        target_type="workspace",
        target_id=workspace_id,
        request_id=_request_id(request),
        now=_now(request),
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"workspace": _workspace_json(ws)}


@tenant_org_router.get("/workspaces/{workspace_id}/members")
async def list_workspace_members(
    workspace_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_read)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    ws = await _workspace_scoped(request, caller, workspace_id, Capability.WORKSPACE_MEMBERS_READ)
    store = _tenancy(request)
    grants = await _run(store.list_workspace_grants, caller.organisation.id, ws.id)
    full = can_see_email(caller.grants)
    own_ws_roles = {
        g.role for g in caller.roles if g.scope_type == "workspace" and g.scope_id == ws.id
    }
    if (
        not full
        and "workspace_member" in own_ws_roles
        and not (own_ws_roles & {"workspace_admin", "workspace_viewer"})
    ):
        grants = [g for g in grants if g.member_id == caller.member.id]
    members_by_id = {m.id: m for m in await _run(store.list_members, caller.organisation.id)}
    items: list[dict[str, Any]] = []
    for g in grants:
        member = members_by_id.get(g.member_id)
        if member is None:
            continue
        items.append(
            {
                "member_id": member.id,
                "email": member.email if full else mask_email(member.email),
                "status": member.status,
                "role": g.role,
                "grant_id": g.id,
                "created_at": g.created_at.isoformat(),
            }
        )
    page, next_cursor = _paginate(items, limit=limit, cursor=cursor, key=lambda i: i["grant_id"])
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"items": page, "next_cursor": next_cursor}


@tenant_org_router.put("/workspaces/{workspace_id}/members/{member_id}")
async def put_workspace_member(
    workspace_id: str,
    member_id: str,
    body: WorkspaceMemberBody,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> dict[str, Any]:
    ws = await _workspace_scoped(request, caller, workspace_id, Capability.WORKSPACE_MEMBERS_EDIT)
    store = _tenancy(request)
    if body.role not in WORKSPACE_ROLES:
        raise _invalid("invalid_workspace_role")
    if not can_assign_role(caller.grants, body.role, workspace_id=ws.id).allowed:
        raise _forbidden()
    member = await _run(store.get_member, caller.organisation.id, member_id)
    if member is None:
        raise _not_found()
    all_roles = await _run(store.list_roles, member_id)
    existing = [g.role for g in all_roles if g.scope_type == "workspace" and g.scope_id == ws.id]
    if member.id == caller.member.id and not can_see_email(caller.grants):
        raise _forbidden()
    for old in existing:
        if old != body.role:
            await _run(store.revoke_workspace_role, caller.organisation.id, member_id, ws.id, old)
    grant = None
    if body.role not in existing:
        try:
            grant = await _run(
                store.grant_role,
                caller.organisation.id,
                member_id,
                body.role,
                scope_id=ws.id,
                now=_now(request),
            )
        except TenancyConflictError:
            grant = next(
                (g for g in all_roles if g.role == body.role and g.scope_id == ws.id), None
            )
    else:
        grant = next((g for g in all_roles if g.role == body.role and g.scope_id == ws.id), None)
    if existing != [body.role]:
        await _run(
            store.revoke_member_sessions, caller.organisation.id, member_id, now=_now(request)
        )
    await _run(
        store.write_audit,
        caller.organisation.id,
        "workspace.role_changed",
        actor_member_id=caller.member.id,
        workspace_id=ws.id,
        target_type="member",
        target_id=member_id,
        request_id=_request_id(request),
        now=_now(request),
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"grant": _grant_json(grant) if grant else {"role": body.role, "scope_id": ws.id}}


@tenant_org_router.delete("/workspaces/{workspace_id}/members/{member_id}", status_code=204)
async def delete_workspace_member(
    workspace_id: str,
    member_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_csrf)],
) -> Response:
    ws = await _workspace_scoped(request, caller, workspace_id, Capability.WORKSPACE_MEMBERS_EDIT)
    store = _tenancy(request)
    member = await _run(store.get_member, caller.organisation.id, member_id)
    if member is None:
        raise _not_found()
    all_roles = await _run(store.list_roles, member_id)
    existing = [g.role for g in all_roles if g.scope_type == "workspace" and g.scope_id == ws.id]
    if not existing:
        raise _not_found()
    for old in existing:
        if not can_assign_role(caller.grants, old, workspace_id=ws.id).allowed:
            raise _forbidden()
        await _run(store.revoke_workspace_role, caller.organisation.id, member_id, ws.id, old)
    await _run(store.revoke_member_sessions, caller.organisation.id, member_id, now=_now(request))
    await _run(
        store.write_audit,
        caller.organisation.id,
        "workspace.role_removed",
        actor_member_id=caller.member.id,
        workspace_id=ws.id,
        target_type="member",
        target_id=member_id,
        request_id=_request_id(request),
        now=_now(request),
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    out = Response(status_code=204)
    out.headers[REQUEST_ID_HEADER] = _request_id(request)
    return out


@tenant_org_router.get("/org/audit")
async def list_audit(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(_caller_read)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    _require(caller, Capability.ORG_AUDIT_READ)
    store = _tenancy(request)
    before = _decode_cursor(cursor)
    rows = await _run(store.list_audit, caller.organisation.id, limit=limit + 1, before_id=before)
    page = rows[:limit]
    next_cursor = _encode_cursor(page[-1].id) if len(rows) > limit and page else None
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {
        "items": [
            {
                "id": r.id,
                "action": r.action,
                "actor_member_id": r.actor_member_id,
                "workspace_id": r.workspace_id,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "request_id": r.request_id,
                "created_at": r.created_at.isoformat(),
            }
            for r in page
        ],
        "next_cursor": next_cursor,
    }
