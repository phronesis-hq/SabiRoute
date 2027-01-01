"""U-02 route inventory and authorization regression evidence."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from test_s2_tenant_scoped_keys import Env as TenantEnv
from test_s2_tenant_scoped_keys import _matrix_env
from test_s3_workspace_budgets import CSRF
from test_s3_workspace_budgets import Env as BudgetEnv
from test_s4a_entitlement_wiring import _env as wallet_env

from sabiroute.agent_protocols.a2a import A2ASettings, A2ATask
from sabiroute.config.models import (
    AgentProtocolsSettings,
    BillingSettings,
    CloudAccountSettings,
    DeferredFeaturesSettings,
    HarnessPlaneSettings,
    OutcomeSettings,
    PlaygroundSettings,
)
from sabiroute.context_intelligence.config import ContextIntelligenceSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.protocols.messages import FLAG_ENV
from sabiroute.security.auth import require_client_key
from sabiroute.security.keys import issue_api_key

ADMIN_KEY = "test-u02-admin-key"

PUBLIC_ROUTES = frozenset(
    {
        ("GET", "/health"),
        ("GET", "/health/live"),
        ("GET", "/health/ready"),
        ("POST", "/v1/auth/register"),
        ("POST", "/v1/auth/login"),
        ("GET", "/pricing"),
        ("GET", "/legal/{slug}"),
    }
)

ROUTE_INVENTORY = frozenset(
    {
        ("GET", "/health"),
        ("GET", "/health/live"),
        ("GET", "/health/ready"),
        ("POST", "/v1/chat/completions"),
        ("GET", "/internal/context/policies"),
        ("GET", "/internal/context/cache-alignment"),
        ("GET", "/internal/context/recovery/stats"),
        ("POST", "/internal/context/recovery/retrieve"),
        ("POST", "/internal/context/recovery/purge"),
        ("DELETE", "/internal/context/recovery/{reference}"),
        ("POST", "/internal/context/mcp/declare"),
        ("GET", "/internal/context/mcp/tools"),
        ("GET", "/internal/context/mcp/tools/{server}/{name}/schema"),
        ("POST", "/internal/context/mcp/responses/project"),
        ("GET", "/internal/context/retrieval/status"),
        ("POST", "/internal/context/retrieval/query"),
        ("POST", "/internal/context/retrieval/retrieve"),
        ("GET", "/internal/context/codebase/status"),
        ("POST", "/internal/context/codebase/index"),
        ("POST", "/internal/context/codebase/retrieve"),
        ("POST", "/internal/context/codebase/map"),
        ("GET", "/internal/context/conversation/status"),
        ("POST", "/internal/context/conversation/manage"),
        ("POST", "/internal/context/conversation/original"),
        ("GET", "/internal/context/semantic/status"),
        ("GET", "/internal/control/hooks"),
        ("GET", "/v1/models"),
        ("GET", "/admin/health"),
        ("GET", "/admin/routing/health"),
        ("GET", "/admin/combos"),
        ("GET", "/admin/metrics"),
        ("GET", "/admin/latency"),
        ("GET", "/admin/webhooks"),
        ("GET", "/admin/api-endpoints"),
        ("GET", "/admin/errors"),
        ("GET", "/admin/usage"),
        ("GET", "/admin/feature-flags"),
        ("GET", "/admin/usage/daily"),
        ("GET", "/admin/requests/recent"),
        ("GET", "/admin/requests"),
        ("POST", "/admin/translate"),
        ("GET", "/admin/translate/scenarios"),
        ("GET", "/admin/insights"),
        ("POST", "/admin/transform/preview"),
        ("GET", "/admin/transform/policy"),
        ("POST", "/admin/chaos"),
        ("GET", "/admin/pricing"),
        ("GET", "/admin/costs"),
        ("POST", "/admin/gateway/restart"),
        ("POST", "/admin/gateway/shutdown"),
        ("GET", "/admin/gateway/capabilities"),
        ("GET", "/admin/api-keys"),
        ("POST", "/admin/api-keys"),
        ("GET", "/admin/api-keys/{key_id}"),
        ("POST", "/admin/api-keys/{key_id}/rotate"),
        ("POST", "/admin/api-keys/{key_id}/reconcile-lineage"),
        ("POST", "/admin/api-keys/{key_id}/revoke"),
        ("PUT", "/admin/api-keys/{key_id}/rate-limit"),
        ("GET", "/admin/api-keys/{key_id}/rate-limit"),
        ("DELETE", "/admin/api-keys/{key_id}/rate-limit"),
        ("GET", "/admin/usage/savings"),
        ("GET", "/admin/api-keys/{key_id}/usage"),
        ("PUT", "/admin/api-keys/{key_id}/budget"),
        ("GET", "/admin/api-keys/{key_id}/budget"),
        ("DELETE", "/admin/api-keys/{key_id}/budget"),
        ("GET", "/admin/capabilities"),
        ("GET", "/admin/decisions/{logical_request_id}"),
        ("GET", "/admin/decisions"),
        ("GET", "/admin/cost/reconciliation"),
        ("GET", "/admin/agent-protocols"),
        ("GET", "/admin/console"),
        ("GET", "/admin/config/policy"),
        ("GET", "/admin/config/summary"),
        ("GET", "/admin/memory/status"),
        ("GET", "/admin/memory/counts"),
        ("GET", "/admin/memory/search"),
        ("GET", "/admin/memory/facts"),
        ("GET", "/admin/memory/export"),
        ("PUT", "/admin/memory/settings"),
        ("POST", "/admin/memory/facts/{fact_id}/accept"),
        ("PUT", "/admin/memory/facts/{fact_id}"),
        ("DELETE", "/admin/memory/facts/{fact_id}"),
        ("DELETE", "/admin/memory/projects/{project_id}"),
        ("POST", "/v1/memory/proposals"),
        ("GET", "/admin/cache/status"),
        ("GET", "/admin/cache"),
        ("DELETE", "/admin/cache"),
        ("POST", "/admin/jobs"),
        ("GET", "/admin/jobs"),
        ("GET", "/admin/jobs/{job_id}"),
        ("POST", "/admin/jobs/{job_id}/pause"),
        ("POST", "/admin/jobs/{job_id}/resume"),
        ("POST", "/admin/jobs/{job_id}/cancel"),
        ("GET", "/admin/audit"),
        ("GET", "/admin/audit/status"),
        ("GET", "/admin/conversations"),
        ("GET", "/admin/conversations/{conversation_id}"),
        ("DELETE", "/admin/conversations/{conversation_id}"),
        ("GET", "/admin/radar"),
        ("GET", "/admin/tool-catalog"),
        ("GET", "/admin/models"),
        ("POST", "/v1/auth/register"),
        ("POST", "/v1/auth/login"),
        ("POST", "/v1/auth/logout"),
        ("GET", "/v1/auth/me"),
        ("GET", "/v1/chat/quota-summary"),
        ("POST", "/v1/conversations"),
        ("GET", "/v1/conversations"),
        ("GET", "/v1/conversations/{conversation_id}"),
        ("POST", "/v1/conversations/{conversation_id}/messages"),
        ("POST", "/mcp"),
        ("GET", "/admin/shared-inference"),
        ("PUT", "/admin/shared-inference"),
        ("GET", "/pricing"),
        ("GET", "/legal/{slug}"),
    }
)

DEFERRED_ROUTES = frozenset(
    {
        ("GET", "/internal/context/policies"),
        ("GET", "/internal/context/cache-alignment"),
        ("GET", "/internal/context/recovery/stats"),
        ("POST", "/internal/context/recovery/retrieve"),
        ("POST", "/internal/context/recovery/purge"),
        ("DELETE", "/internal/context/recovery/{reference}"),
        ("POST", "/internal/context/mcp/declare"),
        ("GET", "/internal/context/mcp/tools"),
        ("GET", "/internal/context/mcp/tools/{server}/{name}/schema"),
        ("POST", "/internal/context/mcp/responses/project"),
        ("GET", "/internal/context/retrieval/status"),
        ("POST", "/internal/context/retrieval/query"),
        ("POST", "/internal/context/retrieval/retrieve"),
        ("GET", "/internal/context/codebase/status"),
        ("POST", "/internal/context/codebase/index"),
        ("POST", "/internal/context/codebase/retrieve"),
        ("POST", "/internal/context/codebase/map"),
        ("GET", "/internal/context/conversation/status"),
        ("POST", "/internal/context/conversation/manage"),
        ("POST", "/internal/context/conversation/original"),
        ("GET", "/internal/context/semantic/status"),
        ("GET", "/internal/control/hooks"),
        ("GET", "/admin/capabilities"),
        ("GET", "/admin/decisions/{logical_request_id}"),
        ("GET", "/admin/decisions"),
        ("GET", "/admin/cost/reconciliation"),
        ("GET", "/admin/agent-protocols"),
        ("GET", "/admin/console"),
        ("GET", "/admin/config/policy"),
        ("GET", "/admin/config/summary"),
        ("GET", "/admin/memory/status"),
        ("GET", "/admin/memory/counts"),
        ("GET", "/admin/memory/search"),
        ("GET", "/admin/memory/facts"),
        ("GET", "/admin/memory/export"),
        ("PUT", "/admin/memory/settings"),
        ("POST", "/admin/memory/facts/{fact_id}/accept"),
        ("PUT", "/admin/memory/facts/{fact_id}"),
        ("DELETE", "/admin/memory/facts/{fact_id}"),
        ("DELETE", "/admin/memory/projects/{project_id}"),
        ("POST", "/v1/memory/proposals"),
        ("GET", "/admin/cache/status"),
        ("GET", "/admin/cache"),
        ("DELETE", "/admin/cache"),
        ("POST", "/admin/jobs"),
        ("GET", "/admin/jobs"),
        ("GET", "/admin/jobs/{job_id}"),
        ("POST", "/admin/jobs/{job_id}/pause"),
        ("POST", "/admin/jobs/{job_id}/resume"),
        ("POST", "/admin/jobs/{job_id}/cancel"),
        ("GET", "/admin/audit"),
        ("GET", "/admin/audit/status"),
        ("GET", "/admin/conversations"),
        ("GET", "/admin/conversations/{conversation_id}"),
        ("DELETE", "/admin/conversations/{conversation_id}"),
        ("GET", "/admin/radar"),
        ("GET", "/admin/tool-catalog"),
        ("GET", "/admin/models"),
        ("POST", "/mcp"),
        ("GET", "/admin/shared-inference"),
        ("PUT", "/admin/shared-inference"),
        ("GET", "/pricing"),
        ("GET", "/legal/{slug}"),
    }
)

ADMIN_STATE_CHANGING_ROUTES = (
    ("POST", "/admin/translate"),
    ("POST", "/admin/transform/preview"),
    ("POST", "/admin/chaos"),
    ("POST", "/admin/gateway/restart"),
    ("POST", "/admin/gateway/shutdown"),
    ("POST", "/admin/api-keys"),
    ("POST", "/admin/api-keys/key/rotate"),
    ("POST", "/admin/api-keys/key/reconcile-lineage"),
    ("POST", "/admin/api-keys/key/revoke"),
    ("PUT", "/admin/api-keys/key/rate-limit"),
    ("DELETE", "/admin/api-keys/key/rate-limit"),
    ("PUT", "/admin/api-keys/key/budget"),
    ("DELETE", "/admin/api-keys/key/budget"),
    ("PUT", "/admin/memory/settings"),
    ("POST", "/admin/memory/facts/key/accept"),
    ("PUT", "/admin/memory/facts/key"),
    ("DELETE", "/admin/memory/facts/key"),
    ("DELETE", "/admin/memory/projects/key"),
    ("DELETE", "/admin/cache"),
    ("POST", "/admin/jobs"),
    ("POST", "/admin/jobs/key/pause"),
    ("POST", "/admin/jobs/key/resume"),
    ("POST", "/admin/jobs/key/cancel"),
    ("DELETE", "/admin/conversations/key"),
    ("PUT", "/admin/shared-inference"),
)


@pytest.fixture
def auth_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, Any, str]]:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    state = build_gateway_state(
        config=make_config().model_copy(
            update={
                "deferred_features": DeferredFeaturesSettings(
                    admin_extensions=True,
                    shared_inference=True,
                ),
                "queue": make_config().queue.model_copy(
                    update={"enabled": True}
                ),
            }
        ),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    _, plaintext = issue_api_key(state.key_store, project_id="u02", name="client")
    with TestClient(create_app(state=state)) as client:
        yield client, state, plaintext


def _enable_deferred(env: Any, **flags: bool) -> None:
    env.state.config = env.state.config.model_copy(
        update={
            "deferred_features": DeferredFeaturesSettings(**flags),
        }
    )
    env.app = create_app(state=env.state)
    env.app.state.tenant_clock = lambda: env.clock_now
    env.client = TestClient(env.app, base_url="https://testserver")


def test_default_app_route_inventory_and_auth_dependency() -> None:
    app = create_app()
    document = app.openapi()
    observed: set[tuple[str, str]] = set()
    for path, item in document["paths"].items():
        for method, operation in item.items():
            if method.upper() not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                continue
            route = (method.upper(), path)
            observed.add(route)
            security = operation.get("security", [])
            if route in PUBLIC_ROUTES:
                assert security == [], (route, security)
            else:
                assert security == [{"HTTPBearer": []}], (route, security)
    assert observed == ROUTE_INVENTORY - DEFERRED_ROUTES


def _configured_app(**overrides: Any) -> TestClient:
    config = make_config().model_copy(update=overrides)
    state = build_gateway_state(
        config=config,
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    return TestClient(create_app(state=state))


def test_deferred_router_groups_are_opt_in() -> None:
    default = _configured_app()
    default_routes = {
        (method.upper(), path)
        for path, item in default.app.openapi()["paths"].items()
        for method in item
        if method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}
    }
    assert default_routes == ROUTE_INVENTORY - DEFERRED_ROUTES
    default.close()

    scie = _configured_app(
        deferred_features=DeferredFeaturesSettings(scie=True),
        context_intelligence=make_config().context_intelligence.model_copy(
            update={"enabled": True}
        ),
    )
    assert "/internal/context/policies" in scie.app.openapi()["paths"]
    scie.close()

    mcp = _configured_app(
        deferred_features=DeferredFeaturesSettings(mcp=True),
    )
    assert "/mcp" in mcp.app.openapi()["paths"]
    mcp.close()

    admin = _configured_app(
        deferred_features=DeferredFeaturesSettings(admin_extensions=True),
        queue=make_config().queue.model_copy(update={"enabled": True}),
    )
    admin_paths = admin.app.openapi()["paths"]
    assert "/admin/jobs" in admin_paths
    assert "/admin/memory/status" in admin_paths
    assert "/admin/radar" in admin_paths
    admin.close()

    shared = _configured_app(
        deferred_features=DeferredFeaturesSettings(
            admin_extensions=True, shared_inference=True
        ),
    )
    assert "/admin/shared-inference" in shared.app.openapi()["paths"]
    shared.close()

    tenant = _configured_app(
        deferred_features=DeferredFeaturesSettings(tenant=True),
        cloud_account=CloudAccountSettings(enabled=True),
    )
    assert "/admin/org" in tenant.app.openapi()["paths"]
    tenant.close()

    billing = _configured_app(
        deferred_features=DeferredFeaturesSettings(tenant=True, billing=True),
        cloud_account=CloudAccountSettings(enabled=True),
        billing=BillingSettings(enabled=True),
    )
    assert "/admin/org/wallet" in billing.app.openapi()["paths"]
    billing.close()


def test_scie_requires_the_strict_deferred_opt_in() -> None:
    base = make_config()

    context_only = base.model_copy(
        update={
            "context_intelligence": ContextIntelligenceSettings(enabled=True),
            "deferred_features": DeferredFeaturesSettings(scie=False),
        }
    )
    with pytest.raises(ValueError):
        type(base).model_validate(context_only.model_dump())

    scie_only = base.model_copy(
        update={
            "context_intelligence": ContextIntelligenceSettings(enabled=False),
            "deferred_features": DeferredFeaturesSettings(scie=True),
        }
    )
    with pytest.raises(ValueError):
        type(base).model_validate(scie_only.model_dump())

    legal = _configured_app(
        deferred_features=DeferredFeaturesSettings(legal=True),
    )
    assert "/pricing" in legal.app.openapi()["paths"]
    legal.close()


def test_scie_mount_fails_closed_for_unvalidated_injected_config() -> None:
    disabled_context = make_config().context_intelligence.model_copy(
        update={"enabled": False}
    )
    invalid = _configured_app(
        deferred_features=DeferredFeaturesSettings(scie=True),
        context_intelligence=disabled_context,
    )
    invalid_document = invalid.app.openapi()
    invalid_operations = sum(
        method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}
        for item in invalid_document["paths"].values()
        for method in item
    )
    assert invalid_operations == 52
    assert not any(
        path.startswith("/internal/context") for path in invalid_document["paths"]
    )
    assert "/internal/control/hooks" not in invalid_document["paths"]
    invalid.close()

    valid = _configured_app(
        deferred_features=DeferredFeaturesSettings(scie=True),
        context_intelligence=make_config().context_intelligence.model_copy(
            update={"enabled": True}
        ),
    )
    valid_document = valid.app.openapi()
    valid_operations = sum(
        method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}
        for item in valid_document["paths"].values()
        for method in item
    )
    assert valid_operations == 74
    assert "/internal/context/policies" in valid_document["paths"]
    valid.close()


def test_deferred_feature_configuration_fails_closed() -> None:
    base = make_config()
    invalid = (
        {"deferred_features": DeferredFeaturesSettings(shared_inference=True)},
        {
            "deferred_features": DeferredFeaturesSettings(tenant=True),
            "cloud_account": CloudAccountSettings(enabled=False),
        },
        {
            "deferred_features": DeferredFeaturesSettings(billing=True),
            "billing": BillingSettings(enabled=False),
        },
    )
    for update in invalid:
        raw = base.model_dump()
        raw.update(update)
        with pytest.raises(ValueError):
            type(base).model_validate(raw)


@pytest.mark.parametrize(("method", "path"), ADMIN_STATE_CHANGING_ROUTES)
def test_admin_state_changing_routes_reject_no_and_client_credentials(
    auth_env: tuple[TestClient, Any, str],
    method: str,
    path: str,
) -> None:
    client, _, plaintext = auth_env
    unauthenticated = client.request(method, path, json={})
    assert unauthenticated.status_code == 401, (method, path, unauthenticated.text)

    client_key = client.request(
        method,
        path,
        json={},
        headers={"Authorization": f"Bearer {plaintext}"},
    )
    assert client_key.status_code in {401, 403}, (method, path, client_key.text)


def test_admin_credential_reaches_a_local_state_change(
    auth_env: tuple[TestClient, Any, str],
) -> None:
    client, _, _ = auth_env
    response = client.delete(
        "/admin/cache",
        headers={"Authorization": f"Bearer {ADMIN_KEY}"},
    )
    assert response.status_code != 401, response.text
    assert response.status_code in {200, 503}, response.text


def test_tenant_foreign_key_is_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    env = TenantEnv(
        config=make_config().model_copy(
            update={
                "deferred_features": DeferredFeaturesSettings(
                    tenant=True,
                ),
                "cloud_account": CloudAccountSettings(enabled=True),
            }
        )
    )
    data = _matrix_env(env)
    owner = env.login("owner@acme.example")
    foreign = owner.get(f"/admin/api-keys/{data['keys']['foreign'].key_id}")
    assert foreign.status_code == 404


def test_tenant_foreign_workspace_is_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    env = TenantEnv(
        config=make_config().model_copy(
            update={
                "deferred_features": DeferredFeaturesSettings(
                    tenant=True,
                ),
                "cloud_account": CloudAccountSettings(enabled=True),
            }
        )
    )
    data = _matrix_env(env)
    other_owner = env.login("owner@other.example")
    response = other_owner.get(
        f"/admin/workspaces/{data['ws1'].id}/budgets"
    )
    assert response.status_code == 404


def test_a2a_task_reads_are_scoped_to_the_submitting_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    config = make_config().model_copy(
        update={
            "agent_protocols": AgentProtocolsSettings(
                a2a=A2ASettings(enabled=True)
            ),
        }
    )
    state = build_gateway_state(
        config=config,
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    owner_record, key_one = issue_api_key(
        state.key_store,
        project_id="project-one",
        name="task-owner",
    )
    _, key_two = issue_api_key(
        state.key_store,
        project_id="project-two",
        name="other-key",
    )
    with TestClient(create_app(state=state)) as client:
        submitted = client.post(
            "/a2a/tasks",
            headers={"Authorization": f"Bearer {key_one}"},
            json={"model": "primary", "input": {}},
        )
        assert submitted.status_code == 200
        task_id = submitted.json()["id"]
        owner_read = client.get(
            f"/a2a/tasks/{task_id}",
            headers={"Authorization": f"Bearer {key_one}"},
        )
        cross_tenant_read = client.get(
            f"/a2a/tasks/{task_id}",
            headers={"Authorization": f"Bearer {key_two}"},
        )
        unknown_read = client.get(
            "/a2a/tasks/unknown-task-id",
            headers={"Authorization": f"Bearer {key_one}"},
        )
        state.a2a_tasks.put(
            A2ATask(
                id="legacy-ownerless-task",
                state="completed",
                model="primary",
                created_at=time.monotonic(),
                result={"marker": "private-result"},
            )
        )
        ownerless_read = client.get(
            "/a2a/tasks/legacy-ownerless-task",
            headers={"Authorization": f"Bearer {key_one}"},
        )
    stored_task = state.a2a_tasks.get(task_id, owner_key_id=owner_record.key_id)
    assert stored_task is not None
    assert stored_task.owner_key_id == owner_record.key_id
    assert owner_read.status_code == 200
    assert owner_read.json()["result"]["choices"][0]["message"]["content"] == "ok"
    assert cross_tenant_read.status_code == 404
    assert unknown_read.status_code == 404
    assert ownerless_read.status_code == 404
    assert cross_tenant_read.json() == unknown_read.json() == ownerless_read.json()


def test_a2a_submission_without_authenticated_identity_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    config = make_config().model_copy(
        update={
            "agent_protocols": AgentProtocolsSettings(
                a2a=A2ASettings(enabled=True)
            ),
        }
    )
    state = build_gateway_state(
        config=config,
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    _, key = issue_api_key(
        state.key_store,
        project_id="project-one",
        name="identity-missing",
    )
    app = create_app(state=state)

    def authenticated_without_identity() -> None:
        return None

    app.dependency_overrides[require_client_key] = authenticated_without_identity
    with TestClient(app) as client:
        response = client.post(
            "/a2a/tasks",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": "primary", "input": {}},
        )

    assert response.status_code == 401
    assert state.a2a_tasks.status()["tasks"] == 0


def test_a2a_admin_status_is_aggregate_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    config = make_config().model_copy(
        update={
            "agent_protocols": AgentProtocolsSettings(
                a2a=A2ASettings(enabled=True)
            ),
            "deferred_features": DeferredFeaturesSettings(admin_extensions=True),
        }
    )
    state = build_gateway_state(
        config=config,
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    app = create_app(state=state)
    state.a2a_tasks.put(
        A2ATask(
            id="admin-hidden-task-id",
            state="completed",
            model="primary",
            created_at=0.0,
            owner_key_id="task-owner",
            result={"marker": "private-task-result"},
        )
    )

    with TestClient(app) as client:
        unauthenticated = client.get("/admin/agent-protocols")
        admin_status = client.get(
            "/admin/agent-protocols",
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        )

    assert unauthenticated.status_code == 401
    assert admin_status.status_code == 200
    assert admin_status.json()["a2a"]["tasks"] == 1
    assert "admin-hidden-task-id" not in admin_status.text
    assert "private-task-result" not in admin_status.text


def test_disabled_tenant_member_login_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    env = TenantEnv()
    data = env.org_with_owner()
    member = env.add_member(
        data["org"].id,
        "disabled@acme.example",
        [("org_viewer", None)],
    )
    env.tenancy.update_member_status(
        data["org"].id,
        member.id,
        "disabled",
    )
    client = env.new_client()
    response = client.post(
        "/admin/auth/login",
        json={"email": "disabled@acme.example", "password": "correct horse battery"},
    )
    assert response.status_code == 401




def test_tenant_wrong_capability_is_refused_for_budget_and_wallet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    env = BudgetEnv(enabled=True)
    _enable_deferred(env, tenant=True)
    owner = env.owner()
    env.member(
        owner["org"].id,
        "workspace_viewer@acme.example",
        "workspace_viewer",
        owner["ws"].id,
    )
    workspace_viewer = env.login("workspace_viewer@acme.example")
    denied_budget = workspace_viewer.put(
        f"/admin/workspaces/{owner['ws'].id}/budgets",
        json={"budgets": []},
        headers=CSRF,
    )
    assert denied_budget.status_code == 403

    wallet = wallet_env()
    _enable_deferred(wallet, tenant=True, billing=True)
    owned = wallet.owner()
    wallet.member(
        owned["org"].id,
        "org_viewer@acme.example",
        "org_viewer",
        None,
    )
    wallet_member = wallet.login("org_viewer@acme.example")
    denied_wallet = wallet_member.post(
        "/admin/org/wallet/adjustments",
        json={
            "amount_micro_usd": 1,
            "reason": "denied",
            "idempotency_key": "u02-denied",
        },
        headers=CSRF,
    )
    assert denied_wallet.status_code == 403


def test_tenant_foreign_budget_and_workspace_are_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    env = TenantEnv(
        config=make_config().model_copy(
            update={
                "deferred_features": DeferredFeaturesSettings(
                    tenant=True,
                ),
                "cloud_account": CloudAccountSettings(enabled=True),
            }
        )
    )
    data = _matrix_env(env)
    foreign_owner = env.login("owner@other.example")
    budget = foreign_owner.get(f"/admin/workspaces/{data['ws1'].id}/budgets")
    workspace = foreign_owner.get(f"/admin/org/workspaces/{data['ws1'].id}")
    assert budget.status_code == 404
    assert workspace.status_code == 404


def test_conditional_routes_reject_unauthenticated_callers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv(FLAG_ENV, "1")
    config = make_config().model_copy(
        update={
            "outcomes": OutcomeSettings(enabled=True),
            "harness_plane": HarnessPlaneSettings(enabled=True),
            "playground": PlaygroundSettings(enabled=True),
        }
    )
    state = build_gateway_state(
        config=config,
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    state.a2a_settings = A2ASettings(enabled=True)
    app = create_app(state=state)
    with TestClient(app) as client:
        checks: tuple[tuple[str, str, dict[str, Any]], ...] = (
            ("POST", "/v1/outcomes", {}),
            ("POST", "/api/seats/s1/memory/propose", {}),
            ("POST", "/admin/playground", {}),
            ("POST", "/v1/messages", {}),
            ("POST", "/a2a/tasks", {}),
        )
        for method, path, body in checks:
            response = client.request(method, path, json=body)
            assert response.status_code == 401, (method, path, response.text)
