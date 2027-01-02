"""Authentication dependencies for client and administrative API boundaries."""

from __future__ import annotations

import hmac
import os
from typing import cast

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .keys import ApiKeyIdentity, ApiKeyRecord, ApiKeyStore, authenticate_api_key
from .oidc import OidcError
from .oidc import login as _oidc_login
from .permissions import AdminRole, allows
from .store_executor import BoundedStoreExecutor

_bearer = HTTPBearer(auto_error=False)
_bearer_dependency = Depends(_bearer)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail={
            "error": {
                "message": "Invalid bearer credential.",
                "type": "authentication_error",
            }
        },
        headers={"WWW-Authenticate": "Bearer"},
    )


def _unavailable(message: str, error_type: str) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={"error": {"message": message, "type": error_type}},
    )


def _forbidden() -> HTTPException:
    """P-6: authenticated, but the role may not perform this write."""
    return HTTPException(
        status_code=403,
        detail={
            "error": {
                "message": "This admin role cannot perform this action.",
                "type": "forbidden",
            }
        },
    )


def _constant_time_equal(left: str, right: str) -> bool:
    try:
        return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))
    except UnicodeEncodeError:
        return False


def _store(request: Request) -> ApiKeyStore:
    app = getattr(request, "app", None)
    if app is None:
        raise _unavailable("Authentication is unavailable.", "authentication_unavailable")
    state = getattr(app.state, "gateway", None)
    store = getattr(state, "key_store", None)
    if store is None:
        raise _unavailable("Authentication is unavailable.", "authentication_unavailable")
    return cast(ApiKeyStore, store)


def _credentials(credentials: HTTPAuthorizationCredentials | None) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise _unauthorized()
    return credentials.credentials


def _executor(request: Request) -> BoundedStoreExecutor | None:
    state = getattr(request.app.state, "gateway", None)
    executor = getattr(state, "store_executor", None)
    return executor if isinstance(executor, BoundedStoreExecutor) else None


async def require_client_key(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = _bearer_dependency,
) -> ApiKeyRecord:
    """Require an active SabiRoute client API key for request execution."""
    store = _store(request)
    presented = _credentials(credentials)
    executor = _executor(request)
    try:
        if executor is None:
            # States without an executor keep exact synchronous behavior.
            record = authenticate_api_key(store, presented)
        else:
            record = await executor.run(authenticate_api_key, store, presented)
    except Exception:  # noqa: BLE001 - a store fault must deny, never escape
        # R3-S5 fail-closed: a credential-store fault denies the request with
        # the established typed 503, exactly as the missing-store case above
        # and the accounting path's ``usage_store_unavailable`` do.
        #
        # R3-S3: an exception escaping here becomes an unhandled 500 whose
        # full traceback the ASGI server logs, and a store driver failure
        # carries the DSN (password included) in its message. Handling it here
        # keeps that text out of the log, and ``from None`` stops the original
        # exception leaking through exception chaining.
        raise _unavailable(
            "Authentication is unavailable.", "authentication_unavailable"
        ) from None
    if record is None:
        raise _unauthorized()
    project_id = record.project_id
    if record.organisation_id is not None or record.workspace_id is not None:
        if record.organisation_id is None or record.workspace_id is None:
            raise _unauthorized()
        if record.project_id != record.workspace_id:
            raise _unauthorized()
        state = getattr(request.app.state, "gateway", None)
        tenancy = getattr(state, "tenancy_store", None)
        if tenancy is None:
            raise _unavailable(
                "Tenant project ownership is unavailable.",
                "tenant_project_ownership_unavailable",
            )
        try:
            organisation = tenancy.get_organisation(record.organisation_id)
            workspace = tenancy.get_workspace(
                record.organisation_id,
                record.workspace_id,
            )
        except Exception:  # noqa: BLE001 - ownership store faults fail closed
            raise _unavailable(
                "Tenant project ownership is unavailable.",
                "tenant_project_ownership_unavailable",
            ) from None
        if (
            organisation is None
            or getattr(organisation, "status", None) != "active"
            or workspace is None
            or getattr(workspace, "archived_at", None) is not None
        ):
            raise _unauthorized()
        project_id = workspace.id
    request.state.api_identity = ApiKeyIdentity(
        key_id=record.key_id,
        project_id=project_id,
        lineage_id=record.lineage_id,
        allowed_models=record.allowed_models,
        allowed_providers=record.allowed_providers,
        workspace_id=record.workspace_id,
        organisation_id=record.organisation_id,
    )
    return record


def _admin_role_for(supplied: str) -> AdminRole | None:
    """P-6: the role a presented admin credential carries.

    An explicitly configured viewer or operator secret wins. Anything else
    that passes the primary-secret check is admin — which preserves
    today's behaviour for every deployment that has not opted in.
    """
    viewer = os.environ.get("SABIROUTE_ADMIN_VIEWER_KEY")
    if viewer and _constant_time_equal(viewer, supplied):
        return AdminRole.VIEWER
    operator = os.environ.get("SABIROUTE_ADMIN_OPERATOR_KEY")
    if operator and _constant_time_equal(operator, supplied):
        return AdminRole.OPERATOR
    return None


def _oidc_identity_or_none(request: Request, token: str):  # type: ignore[no-untyped-def]
    """Phase 54: resolve an OIDC bearer to an identity, or None.

    Returns None (not an exception) for every failure mode so the caller
    falls through to the uniform 401. Disabled OIDC short-circuits to
    None without touching the network.
    """
    app = getattr(request, "app", None)
    if app is None:
        return None
    state = getattr(app.state, "gateway", None)
    config = getattr(state, "config", None) if state is not None else None
    settings = getattr(config, "oidc", None) if config is not None else None
    if settings is None or not getattr(settings, "enabled", False):
        return None
    if not token or token.count(".") != 2:
        return None
    fetcher = getattr(app.state, "oidc_jwks_fetcher", None)
    if fetcher is None:
        from .oidc import fetch_jwks_from

        fetcher = lambda: fetch_jwks_from(settings)  # noqa: E731
    try:
        return _oidc_login(
            token,
            settings,
            fetch_jwks=fetcher,
            local_admin=lambda: False,
        )
    except OidcError:
        return None
    except Exception:
        return None


async def require_admin_key(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = _bearer_dependency,
) -> None:
    """Require the separate, environment-provisioned administrative secret."""
    expected = os.environ.get("SABIROUTE_ADMIN_KEY")
    if not expected:
        raise _unavailable(
            "Administrative authentication is unavailable.",
            "authentication_unavailable",
        )
    internal_key = os.environ.get("LITELLM_MASTER_KEY")
    if expected.startswith("sr_live_") or (
        internal_key and _constant_time_equal(expected, internal_key)
    ):
        raise _unavailable(
            "Administrative authentication is unavailable.",
            "authentication_unavailable",
        )
    supplied = _credentials(credentials)
    role = _admin_role_for(supplied)
    actor = role.value if role is not None else "admin"
    if role is None and not _constant_time_equal(expected, supplied):
        # Phase 54 slice 2: an OIDC bearer may authenticate when enabled.
        # Local keys above stay the fallback (D-P6-B); a failed OIDC login
        # without a local fallback is a plain 401, never a silent pass.
        identity = _oidc_identity_or_none(request, supplied)
        if identity is None:
            raise _unauthorized()
        role = identity.role
        actor = identity.subject
    if role is None:
        role = AdminRole.ADMIN
    if not allows(role, request.method, request.url.path):
        raise _forbidden()
    state = getattr(request, "state", None)
    if state is not None:
        state.admin_role = role
        state.admin_actor = actor
