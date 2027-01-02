"""P-6 slice 1 (phase 54) — admin roles on the admin router.

Per ``docs/planning/parking-lot/P-6_tenant_rbac_sso.md`` §1 and §4:

* ``viewer`` reads, ``operator`` writes keys/budgets/cooldowns, ``admin``
  additionally does the sensitive writes (gateway restart/shutdown).
* A viewer credential cannot write: proven here on a real admin write.
* Unconfigured deployments keep today's behaviour: the single
  ``SABIROUTE_ADMIN_KEY`` is admin, so nothing changes unless an operator
  deliberately provisions a viewer/operator secret.
* The client ``/v1`` path is untouched (no change to client keys).
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
    with_deferred_features,
)
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient

from sabiroute.config.models import ResponseCacheSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.auth import require_admin_key
from sabiroute.security.permissions import AdminRole, allows, required_role

ADMIN_KEY = "test-admin-p6-secret"
VIEWER_KEY = "test-admin-p6-viewer-secret"
OPERATOR_KEY = "test-admin-p6-operator-secret"


# ---------------------------------------------------------------------------
# Pure classification
# ---------------------------------------------------------------------------


def test_role_ranking_is_viewer_operator_admin() -> None:
    assert AdminRole.VIEWER.rank < AdminRole.OPERATOR.rank < AdminRole.ADMIN.rank
    assert AdminRole.ADMIN.at_least(AdminRole.VIEWER)
    assert not AdminRole.VIEWER.at_least(AdminRole.OPERATOR)


def test_role_parse_is_tolerant_and_closed() -> None:
    assert AdminRole.parse(" Viewer ") is AdminRole.VIEWER
    assert AdminRole.parse("ADMIN") is AdminRole.ADMIN
    assert AdminRole.parse("superuser") is None
    assert AdminRole.parse(None) is None


def test_reads_are_viewer_writes_are_operator() -> None:
    assert required_role("GET", "/admin/api-keys") is AdminRole.VIEWER
    assert required_role("HEAD", "/metrics") is AdminRole.VIEWER
    assert required_role("POST", "/admin/api-keys") is AdminRole.OPERATOR
    assert required_role("PUT", "/api-keys/x/budget") is AdminRole.OPERATOR
    assert required_role("DELETE", "/admin/cache") is AdminRole.OPERATOR


def test_sensitive_writes_are_admin() -> None:
    assert required_role("POST", "/admin/gateway/restart") is AdminRole.ADMIN
    assert required_role("POST", "/gateway/shutdown") is AdminRole.ADMIN
    assert required_role("POST", "/admin/config/policy") is AdminRole.ADMIN


def test_allows_matrix() -> None:
    assert allows(AdminRole.VIEWER, "GET", "/admin/api-keys")
    assert not allows(AdminRole.VIEWER, "POST", "/admin/api-keys")
    assert allows(AdminRole.OPERATOR, "POST", "/admin/api-keys")
    assert not allows(AdminRole.OPERATOR, "POST", "/admin/gateway/restart")
    assert allows(AdminRole.ADMIN, "POST", "/admin/gateway/restart")


# ---------------------------------------------------------------------------
# Dependency: credential -> role
# ---------------------------------------------------------------------------


def _credentials(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def _request(method: str, path: str) -> Any:
    url = SimpleNamespace(path=path)
    return SimpleNamespace(method=method, url=url)


def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    # Lifecycle routes also require loopback + this opt-in; stub the process
    # actions so a permitted restart never touches the test process.
    monkeypatch.setenv("SABIROUTE_ALLOW_LIFECYCLE", "1")
    monkeypatch.delenv("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", raising=False)
    import sabiroute.api.admin as admin_module

    monkeypatch.setattr(admin_module, "_restart_process", lambda: None)
    monkeypatch.setattr(admin_module, "_shutdown_process", lambda: None)
    monkeypatch.setenv("SABIROUTE_ADMIN_VIEWER_KEY", VIEWER_KEY)
    monkeypatch.setenv("SABIROUTE_ADMIN_OPERATOR_KEY", OPERATOR_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)


def test_viewer_credential_reads_but_cannot_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _env(monkeypatch)
    asyncio.run(require_admin_key(_request("GET", "/admin/api-keys"), _credentials(VIEWER_KEY)))
    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(
            require_admin_key(_request("POST", "/admin/api-keys"), _credentials(VIEWER_KEY))
        )
    assert excinfo.value.status_code == 403
    assert excinfo.value.detail["error"]["type"] == "forbidden"


def test_operator_credential_writes_but_not_sensitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _env(monkeypatch)
    asyncio.run(require_admin_key(_request("POST", "/admin/api-keys"), _credentials(OPERATOR_KEY)))
    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(
            require_admin_key(
                _request("POST", "/admin/gateway/restart"), _credentials(OPERATOR_KEY)
            )
        )
    assert excinfo.value.status_code == 403


def test_primary_secret_is_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch)
    asyncio.run(
        require_admin_key(_request("POST", "/admin/gateway/restart"), _credentials(ADMIN_KEY))
    )


def test_viewer_secret_absent_means_no_viewer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("SABIROUTE_ADMIN_VIEWER_KEY", raising=False)
    monkeypatch.delenv("SABIROUTE_ADMIN_OPERATOR_KEY", raising=False)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(require_admin_key(_request("GET", "/admin/api-keys"), _credentials(VIEWER_KEY)))
    assert excinfo.value.status_code == 401


# ---------------------------------------------------------------------------
# Gateway path: role enforcement on real admin routes, client path unchanged
# ---------------------------------------------------------------------------


def _app(monkeypatch: pytest.MonkeyPatch) -> Any:
    _env(monkeypatch)
    config = make_config()
    priced = [
        entry.model_copy(
            update={
                "input_cost_per_million_tokens": Decimal("1"),
                "output_cost_per_million_tokens": Decimal("2"),
            }
        )
        for entry in config.model_list
    ]
    config = with_deferred_features(
        config.model_copy(
            update={
                "model_list": priced,
                "response_cache": ResponseCacheSettings(enabled=True),
            }
        ),
        admin_extensions=True,
    )
    client = StubLiteLLMClient()
    state = build_gateway_state(config=config, client=client, key_store=InMemoryApiKeyStore())
    key = provision_test_key(state)
    app = create_app(state=state)
    app.state.stub_client = client
    app.state.test_key = key
    return app


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_viewer_cannot_write_over_http_but_admin_can(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """§4: role enforcement on every admin route; viewer cannot write."""
    app = _app(monkeypatch)
    with TestClient(app, headers=_bearer(app.state.test_key)) as client:
        # Viewer reads.
        assert client.get("/admin/api-keys", headers=_bearer(VIEWER_KEY)).status_code == 200
        # Viewer cannot clear the cache (a write).
        denied = client.delete("/admin/cache", headers=_bearer(VIEWER_KEY))
        assert denied.status_code == 403
        assert denied.json()["detail"]["error"]["type"] == "forbidden"
        # Operator can.
        assert client.delete("/admin/cache", headers=_bearer(OPERATOR_KEY)).status_code == 200
        # The primary secret (admin) can do both.
        assert client.get("/admin/api-keys", headers=_bearer(ADMIN_KEY)).status_code == 200
        assert client.delete("/admin/cache", headers=_bearer(ADMIN_KEY)).status_code == 200


def test_operator_cannot_restart_the_gateway_over_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch)
    with TestClient(
        app, client=("127.0.0.1", 51234), headers=_bearer(app.state.test_key)
    ) as client:
        denied = client.post("/admin/gateway/restart", headers=_bearer(OPERATOR_KEY))
    assert denied.status_code == 403


def test_client_v1_path_is_unchanged_by_roles(monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-goal: no change to the client API-key path."""
    app = _app(monkeypatch)
    with TestClient(app, headers=_bearer(app.state.test_key)) as client:
        response = client.post(
            "/v1/chat/completions",
            json={
                "model": "primary",
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
    assert response.status_code == 200


def test_without_role_secrets_everything_is_admin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unconfigured deployments behave exactly as before this slice."""
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("SABIROUTE_ADMIN_VIEWER_KEY", raising=False)
    monkeypatch.delenv("SABIROUTE_ADMIN_OPERATOR_KEY", raising=False)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    monkeypatch.setenv("SABIROUTE_ALLOW_LIFECYCLE", "1")
    monkeypatch.delenv("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", raising=False)
    import sabiroute.api.admin as admin_module

    monkeypatch.setattr(admin_module, "_restart_process", lambda: None)
    monkeypatch.setattr(admin_module, "_shutdown_process", lambda: None)
    config = with_deferred_features(make_config(), admin_extensions=True)
    state = build_gateway_state(
        config=config,
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    app = create_app(state=state)
    with TestClient(app, client=("127.0.0.1", 51234)) as client:
        assert client.get("/admin/api-keys", headers=_bearer(ADMIN_KEY)).status_code == 200
        assert client.post("/admin/gateway/restart", headers=_bearer(ADMIN_KEY)).status_code == 202
