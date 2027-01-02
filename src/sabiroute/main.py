"""SabiRoute application factory and console entry point."""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
from collections.abc import Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .api.admin import router as admin_router
from .api.body_limit import BodySizeMiddleware, request_max_body_bytes
from .api.chat import router as chat_router
from .api.completions import router as completions_router
from .api.cost_admin import router as cost_admin_router
from .api.dashboard import mount_dashboard
from .api.deadline import DeadlineMiddleware, request_deadline_seconds
from .api.decisions_admin import router as decisions_admin_router
from .api.health import router as health_router
from .api.legal import legal_router
from .api.model_discovery import router as model_discovery_router
from .api.portal import mount_portal
from .api.shutdown import router as shutdown_router
from .config.remote_access import resolve_bind_host
from .context_intelligence.api.routes import router as scie_policy_router
from .context_intelligence.codebase.api import router as scie_codebase_router
from .context_intelligence.control_plane.api import (
    router as scie_control_plane_router,
)
from .context_intelligence.conversation.api import (
    router as scie_conversation_router,
)
from .context_intelligence.mcp.api import router as scie_mcp_router
from .context_intelligence.recovery.api import router as scie_recovery_router
from .context_intelligence.retrieval.api import router as scie_retrieval_router
from .context_intelligence.semantic.api import (
    router as scie_semantic_router,
)
from .gateway import GatewayState, build_gateway_state, empty_gateway_state
from .security.audit import AuditTrail
from .security.redaction import redact_secrets
from .security.store import (
    check_sabichat_schema,
    check_schema,
    check_shared_inference_schema,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

logger = logging.getLogger(__name__)

#: F-13: a same-origin-only policy for the zero-build UI. ``/app`` and
#: ``/admin/dashboard`` load their JavaScript and CSS from their own mount and
#: build DOM with ``textContent``/CSSOM, so no inline script or style is
#: needed. ``img-src`` allows the ``data:`` favicons both pages declare.
CONTENT_SECURITY_POLICY = "; ".join(
    (
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
)

#: Emitted on every response. Browsers ignore STS received over plain HTTP
#: (RFC 6797 §8.1), so this is harmless on a local HTTP deployment and takes
#: effect as soon as the origin is served over TLS. ``includeSubDomains`` is
#: deliberately omitted: this is a local-first gateway and must not upgrade
#: unrelated sibling hosts.
STRICT_TRANSPORT_SECURITY = "max-age=31536000"

#: The opt-in developer docs (``SABIROUTE_DOCS_ENABLED``) bootstrap Swagger UI
#: and ReDoc from a CDN with an inline script, which the strict policy would
#: block, so those two prefixes are exempt. Everything else — including both
#: static UIs — keeps the strict policy.
_CSP_EXEMPT_PREFIXES = ("/docs", "/redoc")


class SecurityHeadersMiddleware:
    """Attach baseline security response headers to every HTTP response.

    Pure ASGI, matching the other boundary middleware, so streamed and static
    responses are covered too. An existing header of the same name is never
    overwritten.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers: list[tuple[bytes, bytes]] = [
            (b"x-content-type-options", b"nosniff"),
            (b"strict-transport-security", STRICT_TRANSPORT_SECURITY.encode("ascii")),
        ]
        if not str(scope.get("path", "")).startswith(_CSP_EXEMPT_PREFIXES):
            headers.append((b"content-security-policy", CONTENT_SECURITY_POLICY.encode("ascii")))

        async def send_with_headers(message: Any) -> None:
            if message.get("type") == "http.response.start":
                current = list(message.get("headers", []))
                present = {name.lower() for name, _ in current}
                for name, value in headers:
                    if name not in present:
                        current.append((name, value))
                message["headers"] = current
            await send(message)

        await self.app(scope, receive, send_with_headers)


def _web_dir() -> Path | None:
    """Locate the static UI directory, or None when it is absent.

    ``SABIROUTE_WEB_DIR`` wins when set (containers set it explicitly).
    Otherwise the repository layout is probed. A wheel install relocates the
    package without its sibling directories, so no single relative path is
    correct everywhere — hence the explicit override plus probing, and no
    silent mount of a wrong directory.
    """
    override = (os.environ.get("SABIROUTE_WEB_DIR") or "").strip()
    if override:
        candidate = Path(override)
        return candidate if candidate.is_dir() else None
    here = Path(__file__).resolve()
    for base in (here.parents[2], Path("/srv/sabiroute")):
        candidate = base / "web"
        if candidate.is_dir():
            return candidate
    return None


def _harness_plane_enabled(state: GatewayState | None = None) -> bool:
    """Whether the harness plane is switched on.

    FS-007 H0's guard is that "the flag is off" means "the surface is absent",
    so seat-facing routers are included only when this is true. Injected state
    wins, because that is the config the app will actually serve with; without
    it the config file is loaded. A config that cannot be read leaves the plane
    off: the request path must not fail because an optional surface could not
    decide whether to exist.
    """

    config = getattr(state, "config", None)
    if config is not None:
        return bool(config.harness_plane.enabled)
    try:
        from sabiroute.config.loader import load_config

        return bool(load_config().harness_plane.enabled)
    except Exception:  # noqa: BLE001 - absence is the safe answer here
        return False


def _outcomes_enabled(state: GatewayState | None = None) -> bool:
    """Whether outcome capture is switched on (FS-011 phase 42).

    Same posture as ``_harness_plane_enabled``: the flag off means the surface
    is absent, not merely idle, so a client gets the same 404 it would get on a
    build without the feature. Injected state wins; without it the config file
    is read, and a config that cannot be read leaves capture off.
    """

    config = getattr(state, "config", None)
    if config is not None:
        return bool(getattr(config.outcomes, "enabled", False))
    try:
        from sabiroute.config.loader import load_config

        return bool(load_config().outcomes.enabled)
    except Exception:  # noqa: BLE001 - absence is the safe answer here
        return False


def _seat_dashboard_enabled(state: GatewayState | None = None) -> bool:
    """Whether the FS-014 seat dashboard is switched on (phase 46).

    Same posture as ``_harness_plane_enabled``: flag off means the routes
    are absent, so the phase-15 dashboard is byte-identical to before.
    Both the harness plane and the seat-dashboard flag must be on.
    """

    config = getattr(state, "config", None)
    if config is not None:
        return bool(
            config.harness_plane.enabled and getattr(config.seat_dashboard, "enabled", False)
        )
    try:
        from sabiroute.config.loader import load_config

        loaded = load_config(os.environ.get("SABIROUTE_CONFIG_PATH") or None)
        return bool(loaded.harness_plane.enabled and loaded.seat_dashboard.enabled)
    except Exception:  # noqa: BLE001 - absence is the safe answer here
        return False



def _resolve_cors_settings(state: Any) -> Any:
    """SEC-A14: loaded CORS policy, or None. Unreadable config fails closed."""
    config = getattr(state, "config", None)
    if config is None:
        try:
            from sabiroute.config.loader import load_config

            config = load_config(os.environ.get("SABIROUTE_CONFIG_PATH") or None)
        except Exception: # noqa: BLE001 - CORS stays same-origin only
            return None
    return getattr(config, "cors", None)

def create_app(state: GatewayState | None = None) -> FastAPI:
    """Create the SabiRoute app.

    Pass ``state`` to inject pre-built gateway state (tests, embedders);
    otherwise state is built from configuration when the server starts.
    """

    async def _purge_expired_sessions_once() -> None:
        """Best-effort purge of expired chat sessions at startup/shutdown.

        Runs the store's idempotent purge on a bounded worker via the
        gateway store executor so event-loop blocking is avoided. Never
        raises: purge is hygiene, not admission — failures are logged.
        """
        gateway_obj = getattr(app.state, "gateway", None)
        store = getattr(gateway_obj, "chat_store", None)
        purge = getattr(store, "purge_expired_sessions", None)
        if not callable(purge):
            return
        executor = getattr(gateway_obj, "store_executor", None)
        run = getattr(executor, "run", None)
        try:
            if callable(run):
                await run(purge)
            else:
                purge()
        except Exception as exc:  # noqa: BLE001 — hygiene must not break lifespan
            logger.warning("Session purge skipped: %s", type(exc).__name__)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if state is not None:
            gateway: Any = state
            # Read-only schema compatibility check for injected state.
            try:
                if gateway.key_store is not None and hasattr(gateway.key_store, "_engine"):
                    check_schema(gateway.key_store._engine)
                    check_shared_inference_schema(gateway.key_store._engine)
                if gateway.chat_store is not None and hasattr(gateway.chat_store, "_engine"):
                    check_sabichat_schema(gateway.chat_store._engine)
            except Exception as exc:
                # D-R3-3: the schema check talks to PostgreSQL, so its failure
                # text is a connection-error text and may embed the DSN.
                logger.warning("Gateway schema incompatible: %s", redact_secrets(exc))
                gateway.startup_error = redact_secrets(exc)
                for _name in ("key_store", "chat_store"):
                    setattr(gateway, _name, None)
            app.state.gateway = gateway
            # FS-005: report the policy that was actually loaded, not one a
            # caller injected, so the endpoint is a consequence of the load.
            app.state.policy = getattr(gateway, "policy", None)
            app.state.policy_loaded_at = None
        else:
            try:
                app.state.gateway = build_gateway_state()
            except Exception as exc:
                # Keep liveness/admin endpoints up in a degraded state;
                # completions returns 503 with the startup error.
                # D-R3-3: gateway construction opens the PostgreSQL/Redis
                # connections, so a startup failure can carry a credential.
                logger.warning("Gateway startup failed: %s", redact_secrets(exc))
                degraded = empty_gateway_state()
                degraded.startup_error = redact_secrets(exc)
                app.state.gateway = degraded
        try:
            await _purge_expired_sessions_once()
            # FS-002: start the webhook delivery worker. A no-op when the
            # section is absent or disabled, so an unconfigured gateway
            # starts no background traffic.
            dispatcher = getattr(app.state.gateway, "webhooks", None)
            start = getattr(dispatcher, "start", None)
            if callable(start):
                start()
            import os

            from fastapi import Request

            from sabiroute.api.completions import chat_completions
            from sabiroute.jobs.batch import JobQueue
            from sabiroute.jobs.store import PostgresJobStore
            from sabiroute.jobs.worker import JobWorker, WorkerSettings
            from sabiroute.security.keys import ApiKeyIdentity

            worker_task: Any = None
            batch_gateway: Any = getattr(app.state, "gateway", None)
            batch_settings = getattr(getattr(batch_gateway, "config", None), "batch_worker", None)
            if batch_settings is not None and getattr(batch_settings, "enabled", False):
                try:
                    url = os.environ.get("SABIROUTE_JOB_DATABASE_URL") or os.environ.get(
                        "SABIROUTE_TEST_PG_URL", ""
                    )
                    if not url:
                        raise ValueError("SABIROUTE_JOB_DATABASE_URL is not set")
                    job_store = PostgresJobStore(url)
                    key_store = getattr(batch_gateway, "key_store", None)
                    records = tuple(key_store.list_keys()) if key_store is not None else ()
                    if not records:
                        raise ValueError("no admin key exists for the worker tenant")
                    tenant_id = records[0].project_id
                    identity = ApiKeyIdentity(
                        key_id=records[0].key_id,
                        project_id=records[0].project_id,
                        lineage_id=records[0].lineage_id,
                        allowed_models=records[0].allowed_models,
                    )

                    def worker_request(tenant: str) -> Request:
                        del tenant
                        scope: dict[str, Any] = {
                            "type": "http",
                            "asgi": {"version": "3.0"},
                            "http_version": "1.1",
                            "method": "POST",
                            "scheme": "http",
                            "path": "/v1/chat/completions",
                            "raw_path": b"/v1/chat/completions",
                            "query_string": b"",
                            "headers": [],
                        }
                        scope["app"] = app
                        request = Request(scope)
                        request.state.api_identity = identity
                        return request

                    models = getattr(getattr(batch_gateway, "config", None), "model_list", [])
                    worker = JobWorker(
                        queue=JobQueue(1000, store=job_store, tenant_id=tenant_id),
                        store=job_store,
                        tenant_id=tenant_id,
                        pipeline=chat_completions,
                        request_factory=worker_request,
                        model=models[0].model_name if models else "primary",
                        settings=WorkerSettings(
                            enabled=True,
                            concurrency=batch_settings.concurrency,
                            poll_interval_seconds=batch_settings.poll_interval_seconds,
                        ),
                    )
                    app.state.batch_worker = worker
                    worker_task = asyncio.create_task(worker.run_forever())
                except Exception as exc:
                    logger.warning("Batch worker not started: %s", redact_secrets(exc))
            yield
        finally:
            batch_worker: Any = getattr(app.state, "batch_worker", None)
            if batch_worker is not None:
                batch_worker.stop()
            if worker_task is not None:
                await worker_task
            dispatcher = getattr(app.state.gateway, "webhooks", None)
            stop = getattr(dispatcher, "stop", None)
            if callable(stop):
                await stop()
            await _purge_expired_sessions_once()
            gateway = getattr(app.state, "gateway", None)
            sabichat = getattr(app.state, "sabichat", None)
            aclose = getattr(sabichat, "aclose", None)
            if callable(aclose):
                try:
                    await aclose()
                except Exception as exc:  # noqa: BLE001 — shutdown must not fail
                    logger.warning("SabiChat shutdown failed: %s", type(exc).__name__)
            if state is None:
                for executor_name in ("store_executor", "password_executor"):
                    executor = getattr(gateway, executor_name, None)
                    shutdown = getattr(executor, "shutdown", None)
                    if callable(shutdown):
                        try:
                            await asyncio.to_thread(shutdown, wait=True)
                        except Exception as exc:  # noqa: BLE001 — continue resource cleanup
                            logger.warning(
                                "%s shutdown failed: %s",
                                executor_name,
                                type(exc).__name__,
                            )
            for resource_name in ("key_store", "rate_limiter", "chat_store"):
                resource = getattr(gateway, resource_name, None)
                close = getattr(resource, "close", None)
                if callable(close):
                    result = close()
                    if inspect.isawaitable(result):
                        await result

    docs_enabled = (os.environ.get("SABIROUTE_DOCS_ENABLED") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    doc_kwargs: dict[str, object] = (
        {}
        if docs_enabled
        else {
            "docs_url": None,
            "redoc_url": None,
            "openapi_url": None,
        }
    )
    app = FastAPI(
        title="SabiRoute",
        description="Intelligent LLM routing gateway.",
        version="0.1.0",
        lifespan=lifespan,
        **doc_kwargs,  # type: ignore[arg-type]
    )

    if state is not None:
        # Injected state is available immediately, not only once the
        # server starts, so test clients and embedders see it either way.
        app.state.gateway = state

    app.include_router(health_router)
    app.include_router(completions_router)
    config = getattr(state, "config", None)
    deferred = getattr(config, "deferred_features", None)
    context_intelligence = getattr(config, "context_intelligence", None)

    scie_enabled = bool(
        deferred is not None
        and getattr(deferred, "scie", False)
        and getattr(context_intelligence, "enabled", False)
    )
    admin_extensions_enabled = bool(
        deferred is not None and getattr(deferred, "admin_extensions", False)
    )
    shared_inference_enabled = bool(
        deferred is not None
        and admin_extensions_enabled
        and getattr(deferred, "shared_inference", False)
    )
    mcp_enabled = bool(deferred is not None and getattr(deferred, "mcp", False))
    tenant_enabled = bool(
        deferred is not None
        and getattr(deferred, "tenant", False)
        and getattr(getattr(config, "cloud_account", None), "enabled", False)
    )
    billing_enabled = bool(
        deferred is not None
        and tenant_enabled
        and getattr(deferred, "billing", False)
        and getattr(getattr(config, "billing", None), "enabled", False)
    )
    legal_enabled = bool(deferred is not None and getattr(deferred, "legal", False))

    # SCIE-01 (phase 64): read-only effective-policy endpoint. Carries its own
    # require_admin_key dependency, so it is admin-authenticated like its
    # neighbours; no new auth logic.
    if scie_enabled:
        app.include_router(scie_policy_router)
        # SCIE-05 (phase 68): admin-authenticated recovery store routes
        # (retrieve/stats/purge/delete). Same require_admin_key dependency.
        app.include_router(scie_recovery_router)
        app.include_router(scie_mcp_router)
        # SCIE-08 (phase 71): admin-authenticated query-aware retrieval routes.
        app.include_router(scie_retrieval_router)
        # SCIE-09 (phase 72): admin-authenticated codebase intelligence routes.
        app.include_router(scie_codebase_router)
        # SCIE-10 (phase 73): admin-authenticated conversation context routes.
        app.include_router(scie_conversation_router)
        app.include_router(scie_semantic_router)
        # SCIE-12 (phase 75): read-only self-host control-plane hook status.
        app.include_router(scie_control_plane_router)
    app.include_router(model_discovery_router)
    app.include_router(admin_router)
    # FS-002. Read-only capability and decision-record surface; carries its own
    # require_admin_key dependency, so it is admin-authenticated like admin_router.
    if admin_extensions_enabled:
        app.include_router(decisions_admin_router)
        app.include_router(cost_admin_router)
    # TBR-10: three read-only memory admin routes (status/counts/search), carrying
    # the same require_admin_key dependency as every other /admin surface.
    from sabiroute.api.agent_admin import router as agent_admin_router
    from sabiroute.api.cache_admin import router as cache_admin_router
    from sabiroute.api.config_admin import router as config_admin_router
    from sabiroute.api.config_summary_admin import router as config_summary_admin_router
    from sabiroute.api.conversations_admin import router as conversations_admin_router
    from sabiroute.api.memory_admin import router as memory_admin_router

    # FS-006 phase 34: durable memory lifecycle surfaces (admin CRUD/export/
    # settings) plus the client proposal endpoint; same auth dependencies as
    # every other surface.
    from sabiroute.api.memory_lifecycle_admin import (
        proposal_router as memory_proposal_router,
    )
    from sabiroute.api.memory_lifecycle_admin import (
        router as memory_lifecycle_router,
    )

    # TBR-19 WP-03 (D3): the logical-model read — routes + combos joined to radar rows.
    from sabiroute.api.models_admin import router as models_admin_router
    from sabiroute.api.radar_admin import router as radar_admin_router

    if admin_extensions_enabled:
        app.include_router(agent_admin_router)
        app.include_router(config_admin_router)
        app.include_router(config_summary_admin_router)
        app.include_router(memory_admin_router)
        app.include_router(memory_lifecycle_router)
        app.include_router(memory_proposal_router)
    # FS-008 S2 (11): seat-scoped proposals. Seats propose; only admins accept.
    # Gated on the harness-plane flag: while it is off the seat surface must be
    # absent, not merely hidden (see test_harness_plane_adds_no_routes_or_commands).
    # FS-011 (phase 42): outcome capture. Off by default; while it is off the
    # routes are absent, so POST /v1/outcomes is the same 404 a build without
    # the feature returns and nothing is ever stored.
    from sabiroute.api.outcomes import router as outcomes_router
    from sabiroute.api.seat_memory import router as seat_memory_router

    if _outcomes_enabled(state):
        app.include_router(outcomes_router)
    if _harness_plane_enabled(state):
        app.include_router(seat_memory_router)
    # FS-014 (phase 46): read-only seat dashboard over files + ledger.
    # Flag off means the routes are absent entirely (404), exactly the
    # phase-15 dashboard.
    if _seat_dashboard_enabled(state):
        from sabiroute.api.seat_dashboard import plugins_router as seat_plugins_router
        from sabiroute.api.seat_dashboard import router as seat_dashboard_router

        app.include_router(seat_dashboard_router)
        app.include_router(seat_plugins_router)
        from sabiroute.api.seat_dashboard import SeatDashboard405LogMiddleware

        app.add_middleware(SeatDashboard405LogMiddleware)
    # TBR-12 / TBR-13: read-only cache status and conversation metadata/delete.
    if admin_extensions_enabled:
        app.include_router(cache_admin_router)
    # P-7 slice 3: submit / poll / cancel / pause over HTTP. The routes refuse
    # with a typed 503 unless queue.enabled is set, so an unconfigured
    # deployment has no job surface.
    from sabiroute.api.jobs_admin import router as jobs_admin_router

    queue_enabled = bool(getattr(getattr(config, "queue", None), "enabled", False))
    if admin_extensions_enabled and queue_enabled:
        app.include_router(jobs_admin_router)
    # P-6 slice 3: the admin audit trail's read surface. The middleware that
    # fills it is added below, and only when SABIROUTE_ADMIN_AUDIT is set.
    from sabiroute.api.audit_admin import (
        AdminAuditMiddleware,
        audit_enabled,
    )
    from sabiroute.api.audit_admin import (
        router as audit_admin_router,
    )

    if admin_extensions_enabled:
        app.include_router(audit_admin_router)
        app.include_router(conversations_admin_router)
        app.include_router(radar_admin_router)
        app.include_router(models_admin_router)
    app.include_router(chat_router)
    from sabiroute.protocols.messages import (
        messages_protocol_enabled,
    )
    from sabiroute.protocols.messages import (
        router as messages_router,
    )

    if messages_protocol_enabled():
        app.include_router(messages_router)

    # TBR-15: A2A registers no route at all unless the config enables it, so
    # an unconfigured gateway has no agent surface rather than a disabled one.
    from sabiroute.agent_protocols.a2a import build_router as build_a2a_router

    a2a_settings = getattr(state, "a2a_settings", None)
    if a2a_settings is not None and a2a_settings.enabled:
        app.include_router(build_a2a_router(state, a2a_settings))

    # TBR-17: the playground mounts only when the config enables it, so an
    # unconfigured gateway has no playground route rather than a refused one.
    from sabiroute.api.playground import build_router as build_playground_router

    playground_settings = getattr(
        getattr(getattr(app.state, "gateway", None), "config", None),
        "playground",
        None,
    )
    if playground_settings is not None and getattr(playground_settings, "enabled", False):
        app.include_router(build_playground_router(state, playground_settings))

    from sabiroute.mcp.server import router as mcp_router
    from sabiroute.protocols.responses import responses_protocol_enabled
    from sabiroute.protocols.responses import router as responses_router

    if responses_protocol_enabled():
        app.include_router(responses_router)
    if mcp_enabled:
        app.include_router(mcp_router)
    if shared_inference_enabled:
        app.include_router(shutdown_router)
    # S1 (WP-02, Phase 58): tenant member routes, registered only when
    # cloud_account.enabled is true (default false -> routes absent).
    if tenant_enabled:
        from sabiroute.api.tenant_admin import tenant_auth_router, tenant_org_router
        from sabiroute.api.tenant_budgets import router as tenant_budgets_router

        app.include_router(tenant_auth_router)
        app.include_router(tenant_org_router)
        app.include_router(tenant_budgets_router)

        # S4a (WP-05, Phase 84): wallet/checkout routes require BOTH flags.
        if billing_enabled:
            from sabiroute.api.tenant_wallet import router as tenant_wallet_router
            from sabiroute.api.tenant_wallet import webhook_router as billing_webhook_router

            app.include_router(tenant_wallet_router)
            app.include_router(billing_webhook_router)

    web_dir = _web_dir()
    if web_dir is not None:
        # Zero-build static UI (HTML/CSS/vanilla JS, no bundler, no secrets).
        # Mounted under /app so API routes and docs are untouched; the same
        # directory deploys to static hosting unchanged.
        app.mount("/app", StaticFiles(directory=web_dir, html=True), name="sabichat-web")
        # Phase 15: read-only admin dashboard over the existing /admin
        # endpoints. Mounted beside, not over, the admin router.
        mount_dashboard(app, web_dir)
        # C-WP-02: customer console. Always served as a secret-free shell;
        # the S1 tenant routers above stay gated by cloud_account.enabled and
        # the shell renders the honest disabled state when they are absent.
        mount_portal(app, web_dir)
        # S4b (WP-06, Phase 85): public legal/pricing pages. GET-only router
        # beside the static mounts, outside the cloud_account/billing gates;
        # it reads owner-approved content records (docs/legal/) per request,
        # so an unapproved page stays 404 even with every flag on. No new flag.
        if legal_enabled:
            app.include_router(legal_router)
    app.add_middleware(DeadlineMiddleware, deadline_seconds=request_deadline_seconds())
    app.add_middleware(BodySizeMiddleware, max_body_bytes=request_max_body_bytes())
    # P-6 slice 3: audit admin writes when the owner opts in. Off by default,
    # so an unconfigured deployment's request path is unchanged.
    if audit_enabled(config=getattr(state, "config", None) if state is not None else None):
        trail = AuditTrail()
        app.state.audit_trail = trail
        app.add_middleware(AdminAuditMiddleware, trail=trail)
    # SEC-A14: same-origin by default (no CORS middleware at all). An explicit
    # allowlist adds the middleware; wildcard origins are rejected by config.
    cors_settings = _resolve_cors_settings(state)
    if cors_settings is not None and cors_settings.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cors_settings.allowed_origins),
            allow_methods=list(cors_settings.allowed_methods),
            allow_headers=list(cors_settings.allowed_headers),
            allow_credentials=bool(cors_settings.allow_credentials),
            max_age=int(cors_settings.max_age_seconds),
        )
    # Added last so it is the outermost user middleware: the headers are
    # attached to responses produced by the body-limit and deadline layers too.
    app.add_middleware(SecurityHeadersMiddleware)

    return app


CLI_USAGE = """Usage: sabiroute [OPTIONS]

Run the SabiRoute API with uvicorn. Configuration comes from environment
variables (see .env.example); this command takes no positional arguments.

Options:
  -h, --help  Show help without starting the server.
  setup       Print a client configuration that points at SabiRoute.
              Dry run by default; see `sabiroute setup --help`.
  config      Manage the local config file.
  free-tiers  Rank recorded capability probes; no network and no writes.
  models Discover provider models and propose a config patch; read-only.
  seat        Connect a harness to an isolated seat; see `sabiroute seat --help`.
 plugins List harness-plane plugins (SabiCrew); see `sabiroute plugins --help`.
"""


def main(argv: Sequence[str] | None = None) -> None:
    """Console-script entry point (``sabiroute``): run the API with uvicorn."""
    import sys

    import uvicorn

    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(CLI_USAGE)
        return
    # FS-005: subcommands dispatch before the server starts, so `sabiroute
    # setup` and `sabiroute config ...` never bind a port or start traffic.
    # PL-11: `sabiroute registry ...` is read-only and lives in the same CLI.
    if args and args[0] in {"config", "setup", "registry", "doctor"}:
        from sabiroute.commands import dispatch

        raise SystemExit(dispatch(args))
    if args and args[0] == "free-tiers":
        # TBR-01: read-only ranking over an existing probe JSON file.
        from .freepool.rankings import run_free_tiers

        raise SystemExit(run_free_tiers(args[1:]))
    if args and args[0] == "models":
        # P-1 (phase 50): read-only discovery; never writes config.
        from .onboarding import run_models_discover

        raise SystemExit(run_models_discover(args[1:]))
    if args and args[0] == "seat":
        from .seat_cli import run as run_seat_cli

        raise SystemExit(run_seat_cli(args[1:]))
    if args and args[0] in {"help", "--help", "-h"}:
        print(CLI_USAGE)
        return
    if args and args[0] in {"version", "--version", "-V"}:
        # Stable line for scripts/checkouts; works from a source checkout
        # without install, mirroring ``sabicrew --version``.
        from importlib.metadata import PackageNotFoundError, version

        try:
            version_line = version("sabiroute")
        except PackageNotFoundError:
            version_line = "0.1.0"
        print(f"sabiroute {version_line}")
        return
    if args and args[0] == "plugins":
        from .harness.plugin import run_plugins_command

        raise SystemExit(run_plugins_command(args[1:]))
    if args:
        print(CLI_USAGE, file=sys.stderr)
        raise SystemExit(f"Unknown arguments: {' '.join(args)}")

    uvicorn.run(
        "sabiroute.main:app",
        host=resolve_bind_host(),
        port=int(os.environ.get("SABIROUTE_API_PORT", "8000")),
        proxy_headers=False,
    )


app = create_app()
