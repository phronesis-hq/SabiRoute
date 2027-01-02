"""S2 (WP-03, Phase 80) — tenant-scoped API keys and ``allowed_providers``.

Accepted scope: ``docs/planning/S2_TENANT_KEYS_SCOPE_SPEC.md`` §7. Every
tenant path is exercised through the real app with ``cloud_account.enabled``
in this test only; the default stays false everywhere else. The operator
credential path is exercised unchanged alongside it.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from sabiroute.api.completions import ChatCompletionRequest, chat_completions
from sabiroute.api.tenant_admin import COOKIE_NAME, CSRF_HEADER
from sabiroute.config.models import (
    CloudAccountSettings,
    ConsoleSettings,
    DeferredFeaturesSettings,
    SabiRouteConfig,
)
from sabiroute.config.validation import validate_config
from sabiroute.freepool.eligibility import FreePoolPolicy
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.key_audit import CONSOLE_HEADER
from sabiroute.security.keys import (
    ApiKeyIdentity,
    ApiKeyRecord,
    authenticate_api_key,
    declared_provider_identities,
    deployment_declared_tokens,
    issue_api_key,
    normalise_allowed_providers,
    provider_allowed,
)
from sabiroute.security.store import (
    _API_KEYS,
    REVERSE_SQL_0013,
    check_schema,
    ensure_schema,
)
from sabiroute.security.tenancy_store import SqlTenancyStore
from sabiroute.security.tenant_auth import hash_password

PASSWORD = "correct horse battery"
CSRF = {CSRF_HEADER: "1"}
ADMIN_KEY = "test-admin-secret-for-s2"
ADMIN = {"Authorization": f"Bearer {ADMIN_KEY}"}

ROLE_NAMES = (
    "org_owner",
    "org_admin",
    "org_viewer",
    "workspace_admin",
    "workspace_member",
    "workspace_viewer",
)

#: §5.2 role matrix: action -> roles allowed.
ALLOWED = {
    "read": {"org_owner", "org_admin", "org_viewer", "workspace_admin", "workspace_member"},
    "create": {"org_owner", "org_admin", "workspace_admin", "workspace_member"},
    "rotate": {"org_owner", "org_admin", "workspace_admin", "workspace_member"},
    "revoke": {"org_owner", "org_admin", "workspace_admin", "workspace_member"},
    "budget": {"org_owner", "org_admin", "workspace_admin"},
    "rate_limit": {"org_owner", "org_admin", "workspace_admin"},
}


def provider_config() -> SabiRouteConfig:
    """One declared aggregator and one first-party deployment (C0 labels)."""
    return validate_config(
        SabiRouteConfig.from_mapping(
            {
                "model_list": [
                    {
                        "model_name": "sabiroute-openrouter",
                        "capabilities": {"chat": True, "streaming": True},
                        "litellm_params": {
                            "model": "openrouter/google/gemini-3.8-flash",
                            "api_key": "os.environ/OPENROUTER_API_KEY",
                        },
                        "source_type": "upstream_aggregator",
                        "aggregator": "openrouter",
                        "credential_owner": "sabiroute",
                        "price_source": "config_declared",
                    },
                    {
                        "model_name": "plain-primary",
                        "capabilities": {"chat": True, "streaming": True},
                        "litellm_params": {
                            "model": "openai/gpt-4o-mini",
                            "api_key": "os.environ/OPENAI_API_KEY",
                        },
                    },
                ]
            }
        ),
        allow_test_credentials=True,
    )


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: Any) -> None:
        self.now = self.now + timedelta(**kwargs)


class Env:
    def __init__(
        self,
        *,
        enabled: bool = True,
        config: SabiRouteConfig | None = None,
        free_pool: FreePoolPolicy | None = None,
    ) -> None:
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        ensure_schema(self.engine, groups="full")
        self.tenancy = SqlTenancyStore(self.engine)
        self.clock = Clock()
        self.key_store = InMemoryApiKeyStore()
        base = config or make_config()
        self.config = base.model_copy(
            update={
                "cloud_account": CloudAccountSettings(enabled=enabled),
                "deferred_features": DeferredFeaturesSettings(
                    tenant=True,
                    billing=True,
                    shared_inference=True,
                    admin_extensions=True,
                ),
            }
        )
        kwargs: dict[str, Any] = {
            "config": self.config,
            "client": StubLiteLLMClient(),
            "key_store": self.key_store,
        }
        if free_pool is not None:
            kwargs["free_pool"] = free_pool
        self.state = build_gateway_state(**kwargs)
        self.state.tenancy_store = self.tenancy  # type: ignore[attr-defined]
        self.app = create_app(state=self.state)
        self.app.state.tenant_clock = self.clock
        self.client = TestClient(self.app, base_url="https://testserver")

    def new_client(self) -> TestClient:
        return TestClient(self.app, base_url="https://testserver")

    def org_with_owner(self, slug: str = "acme", name: str = "Acme") -> dict[str, Any]:
        org, ws = self.tenancy.create_organisation(name, slug, now=self.clock.now)
        member = self.tenancy.create_member(org.id, f"owner@{slug}.example", now=self.clock.now)
        self.tenancy.set_member_password(org.id, member.id, hash_password(PASSWORD))
        self.tenancy.update_member_status(org.id, member.id, "active")
        self.tenancy.grant_role(org.id, member.id, "org_owner", now=self.clock.now)
        return {"org": org, "ws": ws, "member": member}

    def add_member(
        self,
        org_id: str,
        email: str,
        roles: list[tuple[str, str | None]],
    ) -> Any:
        member = self.tenancy.create_member(org_id, email, now=self.clock.now)
        self.tenancy.set_member_password(org_id, member.id, hash_password(PASSWORD))
        self.tenancy.update_member_status(org_id, member.id, "active")
        for role, scope in roles:
            self.tenancy.grant_role(org_id, member.id, role, scope_id=scope, now=self.clock.now)
        return member

    def add_workspace(self, org_id: str, slug: str, name: str) -> Any:
        return self.tenancy.create_workspace(org_id, name, slug, now=self.clock.now)

    def login(self, email: str) -> TestClient:
        client = self.new_client()
        r = client.post("/admin/auth/login", json={"email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        return client

    def key(
        self,
        *,
        name: str,
        organisation_id: str | None = None,
        workspace_id: str | None = None,
        owner_member_id: str | None = None,
        allowed_providers: tuple[str, ...] | None = None,
        allowed_models: tuple[str, ...] | None = None,
        expires_at: datetime | None = None,
        revoked: bool = False,
    ) -> tuple[ApiKeyRecord, str]:
        record, plaintext = issue_api_key(
            self.key_store,
            project_id=workspace_id or "proj",
            name=name,
            organisation_id=organisation_id,
            workspace_id=workspace_id,
            owner_member_id=owner_member_id,
            allowed_providers=allowed_providers,
            allowed_models=allowed_models,
            expires_at=expires_at,
        )
        if revoked:
            self.key_store.revoke(record.key_id, self.clock.now)
            record = self.key_store.get(record.key_id)  # type: ignore[assignment]
        return record, plaintext


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")


@pytest.fixture()
def env() -> Env:
    return Env()


def _detail(response: Any) -> dict[str, Any]:
    return response.json()["detail"]["error"]


# ---------------------------------------------------------------------------
# Role × capability matrix (§5.2)
# ---------------------------------------------------------------------------


def _matrix_env(env: Env) -> dict[str, Any]:
    data = env.org_with_owner()
    org, ws1, owner = data["org"], data["ws"], data["member"]
    ws2 = env.add_workspace(org.id, "second", "Second")
    members: dict[str, Any] = {"org_owner": owner}
    for role, email in (
        ("org_admin", "orgadmin@acme.example"),
        ("org_viewer", "orgviewer@acme.example"),
    ):
        members[role] = env.add_member(org.id, email, [(role, None)])
    for role, email in (
        ("workspace_admin", "wsadmin@acme.example"),
        ("workspace_member", "wsmember@acme.example"),
        ("workspace_viewer", "wsviewer@acme.example"),
    ):
        members[role] = env.add_member(org.id, email, [(role, ws1.id)])
    k_owner_ws1, _ = env.key(
        name="owner-ws1", organisation_id=org.id, workspace_id=ws1.id, owner_member_id=owner.id
    )
    k_member_ws1, _ = env.key(
        name="member-ws1",
        organisation_id=org.id,
        workspace_id=ws1.id,
        owner_member_id=members["workspace_member"].id,
    )
    k_ws2, _ = env.key(
        name="owner-ws2", organisation_id=org.id, workspace_id=ws2.id, owner_member_id=owner.id
    )
    other = env.org_with_owner(slug="other", name="Other")
    k_foreign, _ = env.key(
        name="foreign",
        organisation_id=other["org"].id,
        workspace_id=other["ws"].id,
        owner_member_id=other["member"].id,
    )
    return {
        "org": org,
        "ws1": ws1,
        "ws2": ws2,
        "members": members,
        "keys": {
            "owner_ws1": k_owner_ws1,
            "member_ws1": k_member_ws1,
            "ws2": k_ws2,
            "foreign": k_foreign,
        },
        "other_owner": other,
    }


def _visible_ids(role: str, keys: dict[str, ApiKeyRecord]) -> set[str]:
    if role in {"org_owner", "org_admin", "org_viewer"}:
        return {keys["owner_ws1"].key_id, keys["member_ws1"].key_id, keys["ws2"].key_id}
    if role == "workspace_admin":
        return {keys["owner_ws1"].key_id, keys["member_ws1"].key_id}
    if role == "workspace_member":
        return {keys["member_ws1"].key_id}
    return set()


def test_own_workspace_all_visibility_by_role(env: Env) -> None:
    data = _matrix_env(env)
    keys = data["keys"]
    emails = {
        "org_owner": "owner@acme.example",
        "org_admin": "orgadmin@acme.example",
        "org_viewer": "orgviewer@acme.example",
        "workspace_admin": "wsadmin@acme.example",
        "workspace_member": "wsmember@acme.example",
        "workspace_viewer": "wsviewer@acme.example",
    }
    for role in ROLE_NAMES:
        client = env.login(emails[role])
        listing = client.get("/admin/api-keys")
        if role not in ALLOWED["read"]:
            assert listing.status_code == 403, role
            continue
        assert listing.status_code == 200, role
        ids = {item["key_id"] for item in listing.json()["items"]}
        assert ids == _visible_ids(role, keys), role
        assert keys["foreign"].key_id not in ids
        for label, record in keys.items():
            response = client.get(f"/admin/api-keys/{record.key_id}")
            if record.key_id in _visible_ids(role, keys):
                assert response.status_code == 200, (role, label)
                body = response.json()
                assert body["key_id"] == record.key_id
                assert "key_hash" not in response.text
                assert "api_key" not in body
            else:
                assert response.status_code == 404, (role, label)
                assert _detail(response)["type"] == "key_not_found"
        foreign = client.get(f"/admin/api-keys/{keys['foreign'].key_id}")
        unknown = client.get("/admin/api-keys/does-not-exist")
        assert foreign.status_code == unknown.status_code == 404
        assert foreign.json() == unknown.json()


def test_own_workspace_all_writes_by_role(env: Env) -> None:
    data = _matrix_env(env)
    org, ws1, owner = data["org"], data["ws1"], data["members"]["org_owner"]
    emails = {
        "org_owner": "owner@acme.example",
        "org_admin": "orgadmin@acme.example",
        "org_viewer": "orgviewer@acme.example",
        "workspace_admin": "wsadmin@acme.example",
        "workspace_member": "wsmember@acme.example",
        "workspace_viewer": "wsviewer@acme.example",
    }
    for role in ROLE_NAMES:
        client = env.login(emails[role])
        body = {"project_id": ws1.id, "name": f"k-{role}", "workspace_id": ws1.id}
        created = client.post("/admin/api-keys", json=body, headers=CSRF)
        if role in ALLOWED["create"]:
            assert created.status_code == 201, (role, created.text)
            assert set(created.json()) == {"id", "project_id", "name", "created_at", "api_key"}
        else:
            assert created.status_code == 403, (role, created.text)
        fresh_owner = data["members"].get(role, owner).id
        fresh, _ = env.key(
            name=f"fresh-{role}",
            organisation_id=org.id,
            workspace_id=ws1.id,
            owner_member_id=fresh_owner,
        )
        rotate = client.post(f"/admin/api-keys/{fresh.key_id}/rotate", headers=CSRF)
        assert rotate.status_code == (201 if role in ALLOWED["rotate"] else 403), role
        fresh2, _ = env.key(
            name=f"fresh2-{role}",
            organisation_id=org.id,
            workspace_id=ws1.id,
            owner_member_id=fresh_owner,
        )
        revoke = client.post(f"/admin/api-keys/{fresh2.key_id}/revoke", headers=CSRF)
        assert revoke.status_code == (200 if role in ALLOWED["revoke"] else 403), role
        fresh3, _ = env.key(
            name=f"fresh3-{role}",
            organisation_id=org.id,
            workspace_id=ws1.id,
            owner_member_id=fresh_owner,
        )
        budget_put = client.put(
            f"/admin/api-keys/{fresh3.key_id}/budget",
            json={"daily_tokens": 100},
            headers=CSRF,
        )
        assert budget_put.status_code == (200 if role in ALLOWED["budget"] else 403), role
        budget_del = client.delete(f"/admin/api-keys/{fresh3.key_id}/budget", headers=CSRF)
        assert budget_del.status_code == (200 if role in ALLOWED["budget"] else 403), role
        rl_put = client.put(
            f"/admin/api-keys/{fresh3.key_id}/rate-limit",
            json={"requests_per_minute": 5, "burst_capacity": 5},
            headers=CSRF,
        )
        assert rl_put.status_code == (200 if role in ALLOWED["rate_limit"] else 403), role
        rl_del = client.delete(f"/admin/api-keys/{fresh3.key_id}/rate-limit", headers=CSRF)
        assert rl_del.status_code == (200 if role in ALLOWED["rate_limit"] else 403), role
        if role == "workspace_member":
            other_key = data["keys"]["owner_ws1"]
            for method, path, kwargs in (
                ("post", f"/admin/api-keys/{other_key.key_id}/rotate", {"headers": CSRF}),
                ("post", f"/admin/api-keys/{other_key.key_id}/revoke", {"headers": CSRF}),
                ("get", f"/admin/api-keys/{other_key.key_id}/usage", {}),
                ("get", f"/admin/api-keys/{other_key.key_id}/budget", {}),
                ("get", f"/admin/api-keys/{other_key.key_id}/rate-limit", {}),
            ):
                r = getattr(client, method)(path, **kwargs)
                assert r.status_code == 404, (role, path)
                assert _detail(r)["type"] == "key_not_found"
    oa = env.login("orgadmin@acme.example")
    missing = oa.post("/admin/api-keys", json={"project_id": "p", "name": "x"}, headers=CSRF)
    assert missing.status_code == 422
    assert _detail(missing)["type"] == "validation_error"
    bad = oa.post(
        "/admin/api-keys",
        json={"project_id": "p", "name": "x", "workspace_id": "no-such-workspace"},
        headers=CSRF,
    )
    assert bad.status_code == 422
    assert _detail(bad)["type"] == "validation_error"
    mismatch = oa.post(
        "/admin/api-keys",
        json={"project_id": "p", "name": "mismatch", "workspace_id": ws1.id},
        headers=CSRF,
    )
    assert mismatch.status_code == 422
    assert _detail(mismatch)["type"] == "validation_error"
    wm = env.login("wsmember@acme.example")
    defaulted = wm.post(
        "/admin/api-keys",
        json={"project_id": ws1.id, "name": "d"},
        headers=CSRF,
    )
    assert defaulted.status_code == 201


def test_cross_tenant_key_id_404(env: Env) -> None:
    data = _matrix_env(env)
    foreign_id = data["keys"]["foreign"].key_id
    client = env.login("owner@acme.example")
    unknown_id = "000000000000000000000000"
    checks = [
        ("get", f"/admin/api-keys/{foreign_id}", {}),
        ("get", f"/admin/api-keys/{foreign_id}/usage", {}),
        ("get", f"/admin/api-keys/{foreign_id}/budget", {}),
        ("get", f"/admin/api-keys/{foreign_id}/rate-limit", {}),
        ("post", f"/admin/api-keys/{foreign_id}/rotate", {"headers": CSRF}),
        ("post", f"/admin/api-keys/{foreign_id}/revoke", {"headers": CSRF}),
        (
            "put",
            f"/admin/api-keys/{foreign_id}/budget",
            {"json": {"daily_tokens": 5}, "headers": CSRF},
        ),
        ("delete", f"/admin/api-keys/{foreign_id}/budget", {"headers": CSRF}),
        (
            "put",
            f"/admin/api-keys/{foreign_id}/rate-limit",
            {"json": {"requests_per_minute": 5, "burst_capacity": 5}, "headers": CSRF},
        ),
        ("delete", f"/admin/api-keys/{foreign_id}/rate-limit", {"headers": CSRF}),
    ]
    for method, path, kwargs in checks:
        foreign = getattr(client, method)(path, **kwargs)
        unknown = getattr(client, method)(path.replace(foreign_id, unknown_id), **kwargs)
        assert foreign.status_code == 404, (method, path)
        assert foreign.json() == unknown.json(), (method, path)


# ---------------------------------------------------------------------------
# Legacy keys, secrets, expiry, last_used_at, revoke idempotency
# ---------------------------------------------------------------------------


def test_legacy_null_tenant_keys_behave_as_before(env: Env) -> None:
    data = _matrix_env(env)
    legacy, _plaintext = env.key(name="legacy")
    assert legacy.organisation_id is None
    listing = env.client.get("/admin/api-keys", headers=ADMIN)
    assert listing.status_code == 200
    items = {item["key_id"]: item for item in listing.json()["items"]}
    assert legacy.key_id in items
    assert items[legacy.key_id]["organisation_id"] is None
    assert items[legacy.key_id]["allowed_providers"] is None
    assert items[legacy.key_id]["expires_at"] is None
    assert items[legacy.key_id]["last_used_at"] is None
    assert env.client.get(f"/admin/api-keys/{legacy.key_id}", headers=ADMIN).status_code == 200
    assert env.client.put(
        f"/admin/api-keys/{legacy.key_id}/budget", json={"daily_tokens": 10}, headers=ADMIN
    ).status_code == 200
    rotated = env.client.post(f"/admin/api-keys/{legacy.key_id}/rotate", headers=ADMIN)
    assert rotated.status_code == 201
    assert (
        env.client.post(
            f"/admin/api-keys/{rotated.json()['id']}/revoke", headers=ADMIN
        ).status_code
        == 200
    )
    owner = env.login("owner@acme.example")
    listing = owner.get("/admin/api-keys").json()
    assert legacy.key_id not in {item["key_id"] for item in listing["items"]}
    assert owner.get(f"/admin/api-keys/{legacy.key_id}").status_code == 404
    assert data["org"].id


def test_key_hash_and_secret_never_in_reads_or_dom(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    data = _matrix_env(env)
    owner = env.login("owner@acme.example")
    created = owner.post(
        "/admin/api-keys",
        json={"project_id": data["ws1"].id, "name": "secretive", "workspace_id": data["ws1"].id},
        headers=CSRF,
    )
    assert created.status_code == 201
    secret = created.json()["api_key"]
    record = env.key_store.get(created.json()["id"])
    assert record is not None
    with caplog.at_level(logging.DEBUG):
        for client, headers in ((env.client, ADMIN), (owner, {})):
            for path in (
                "/admin/api-keys",
                f"/admin/api-keys/{record.key_id}",
                f"/admin/api-keys/{record.key_id}/usage",
                f"/admin/api-keys/{record.key_id}/budget",
                f"/admin/api-keys/{record.key_id}/rate-limit",
            ):
                response = client.get(path, headers=headers)
                assert response.status_code == 200, path
                assert secret not in response.text
                assert record.key_hash not in response.text
                assert "api_key" not in response.text
    assert secret not in caplog.text


def test_mismatched_tenant_project_record_fails_closed(env: Env) -> None:
    data = env.org_with_owner()
    mismatch_secret = "sr_live_" + "a" * 24 + "_" + "b" * 43
    mismatch = ApiKeyRecord(
        key_id="a" * 24,
        key_hash=hashlib.sha256(mismatch_secret.encode("utf-8")).hexdigest(),
        project_id="foreign-project",
        name="mismatch",
        created_at=env.clock.now,
        organisation_id=data["org"].id,
        workspace_id=data["ws"].id,
    )
    env.key_store.create(mismatch)
    assert mismatch.organisation_id == data["org"].id
    assert authenticate_api_key(env.key_store, mismatch_secret) is None

    response = env.client.post(
        "/v1/chat/completions",
        json={"model": "primary", "messages": [{"role": "user", "content": "hi"}]},
        headers={"Authorization": f"Bearer {mismatch_secret}"},
    )
    assert response.status_code == 401


def test_missing_tenant_ownership_store_fails_closed(env: Env) -> None:
    data = env.org_with_owner()
    record, secret = issue_api_key(
        env.key_store,
        project_id=data["ws"].id,
        name="ownership-unavailable",
        organisation_id=data["org"].id,
        workspace_id=data["ws"].id,
    )
    env.state.tenancy_store = None  # type: ignore[attr-defined]
    response = env.client.post(
        "/v1/chat/completions",
        json={"model": "primary", "messages": [{"role": "user", "content": "hi"}]},
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["error"]["type"] == "tenant_project_ownership_unavailable"


def test_archived_tenant_workspace_refuses_existing_key(env: Env) -> None:
    data = env.org_with_owner()
    ws = env.add_workspace(data["org"].id, "archivable", "Archivable")
    record, secret = issue_api_key(
        env.key_store,
        project_id=ws.id,
        name="archived-workspace",
        organisation_id=data["org"].id,
        workspace_id=ws.id,
    )
    assert authenticate_api_key(env.key_store, secret) is not None
    archived = env.tenancy.archive_workspace(data["org"].id, ws.id)
    assert archived is not None
    response = env.client.post(
        "/v1/chat/completions",
        json={"model": "primary", "messages": [{"role": "user", "content": "hi"}]},
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert response.status_code == 401


def test_expired_key_refused_401_on_v1(env: Env) -> None:
    now = datetime.now(UTC)
    expired, expired_secret = env.key(name="expired", expires_at=now - timedelta(seconds=1))
    revoked, revoked_secret = env.key(name="revoked", revoked=True)
    live, live_secret = env.key(name="live", expires_at=now + timedelta(hours=1))
    assert authenticate_api_key(env.key_store, expired_secret) is None
    assert authenticate_api_key(env.key_store, revoked_secret) is None
    assert authenticate_api_key(env.key_store, live_secret) is not None
    body = {"model": "primary", "messages": [{"role": "user", "content": "hi"}]}
    r_expired = env.client.post(
        "/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {expired_secret}"}
    )
    r_revoked = env.client.post(
        "/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {revoked_secret}"}
    )
    assert r_expired.status_code == r_revoked.status_code == 401
    assert r_expired.json() == r_revoked.json()
    listing = env.client.get("/admin/api-keys", headers=ADMIN).json()
    item = next(i for i in listing["items"] if i["key_id"] == expired.key_id)
    assert item["expires_at"] is not None
    assert (
        env.client.post(
            f"/admin/api-keys/{expired.key_id}/rotate", headers=ADMIN
        ).status_code
        == 404
    )
    assert live.key_id and revoked.key_id


def test_last_used_at_set_on_auth_and_throttled(env: Env) -> None:
    record, secret = env.key(name="used")
    t0 = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    assert authenticate_api_key(env.key_store, secret, now=t0) is not None
    after_first = env.key_store.get(record.key_id)
    assert after_first is not None
    assert after_first.last_used_at == t0
    assert authenticate_api_key(env.key_store, secret, now=t0 + timedelta(seconds=30)) is not None
    after_second = env.key_store.get(record.key_id)
    assert after_second is not None
    assert after_second.last_used_at == t0
    t1 = t0 + timedelta(seconds=61)
    assert authenticate_api_key(env.key_store, secret, now=t1) is not None
    after_third = env.key_store.get(record.key_id)
    assert after_third is not None
    assert after_third.last_used_at == t1
    detail = env.client.get(f"/admin/api-keys/{record.key_id}", headers=ADMIN).json()
    assert detail["last_used_at"] is not None

    class FaultyTouch(InMemoryApiKeyStore):
        def touch_last_used(self, key_id: str, at: datetime) -> bool:
            raise RuntimeError("touch failed")

    faulty = FaultyTouch()
    faulty.create(record)
    assert authenticate_api_key(faulty, secret, now=t0 + timedelta(hours=2)) is not None


def test_revoke_is_idempotent_200_for_visible_key(env: Env) -> None:
    data = _matrix_env(env)
    owner = env.login("owner@acme.example")
    key, _ = env.key(
        name="revoke-me",
        organisation_id=data["org"].id,
        workspace_id=data["ws1"].id,
        owner_member_id=data["members"]["org_owner"].id,
    )
    first = owner.post(f"/admin/api-keys/{key.key_id}/revoke", headers=CSRF)
    second = owner.post(f"/admin/api-keys/{key.key_id}/revoke", headers=CSRF)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() == {"id": key.key_id, "status": "revoked"}
    op_first = env.client.post(f"/admin/api-keys/{key.key_id}/revoke", headers=ADMIN)
    op_second = env.client.post(f"/admin/api-keys/{key.key_id}/revoke", headers=ADMIN)
    assert op_first.status_code == op_second.status_code == 200
    assert owner.post("/admin/api-keys/nope/revoke", headers=CSRF).status_code == 404
    # operator is unrestricted and may revoke any organisation's key
    foreign = env.client.post(
        f"/admin/api-keys/{data['keys']['foreign'].key_id}/revoke", headers=ADMIN
    )
    assert foreign.status_code == 200
    assert env.client.post("/admin/api-keys/unknown-id/revoke", headers=ADMIN).status_code == 404


# ---------------------------------------------------------------------------
# allowed_providers: namespace, validation, enforcement
# ---------------------------------------------------------------------------


def test_allowed_providers_none_is_unrestricted(env: Env) -> None:
    record, secret = env.key(name="unrestricted")
    assert record.allowed_providers is None
    assert provider_allowed(None, env.state.registry.get("primary")) is True
    body = {"model": "primary", "messages": [{"role": "user", "content": "hi"}]}
    response = env.client.post(
        "/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {secret}"}
    )
    assert response.status_code == 200
    evaluation = env.state.router.evaluate_candidates(["primary"], allowed_providers=None)
    assert evaluation.capability_eligible_deployments == ("primary",)


def test_allowed_providers_declared_tokens_decision_table() -> None:
    from sabiroute.providers.registry import registry_from_config

    registry = registry_from_config(provider_config())
    openrouter = registry.get("sabiroute-openrouter")
    plain = registry.get("plain-primary")
    assert deployment_declared_tokens(openrouter) == frozenset(
        {"sabiroute-openrouter", "openrouter", "upstream_aggregator"}
    )
    assert deployment_declared_tokens(plain) == frozenset({"plain-primary", "first_party"})
    identities = declared_provider_identities(registry)
    assert "openrouter" in identities
    assert "google" not in identities
    table = [
        ("openrouter", True, False),
        ("sabiroute-openrouter", True, False),
        ("upstream_aggregator", True, False),
        ("first_party", False, True),
        ("plain-primary", False, True),
        ("google", False, False),
    ]
    for entry, matches_or, matches_plain in table:
        assert provider_allowed((entry,), openrouter) is matches_or, entry
        assert provider_allowed((entry,), plain) is matches_plain, entry
    assert normalise_allowed_providers(["OpenRouter", " openrouter "]) == ("openrouter",)
    with pytest.raises(ValueError):
        normalise_allowed_providers([])


def test_allowed_providers_rejects_unknown_value_422(env: Env) -> None:
    bad = env.client.post(
        "/admin/api-keys",
        json={"project_id": "p", "name": "x", "allowed_providers": ["google"]},
        headers=ADMIN,
    )
    assert bad.status_code == 422
    error = _detail(bad)
    assert error["type"] == "validation_error"
    assert "google" in error["message"]
    assert sorted(error["available_providers"]) == sorted(
        declared_provider_identities(env.state.registry)
    )
    empty = env.client.post(
        "/admin/api-keys",
        json={"project_id": "p", "name": "x", "allowed_providers": []},
        headers=ADMIN,
    )
    assert empty.status_code == 422
    assert _detail(empty)["type"] == "validation_error"
    models = env.client.post(
        "/admin/api-keys",
        json={"project_id": "p", "name": "x", "allowed_models": ["nope"]},
        headers=ADMIN,
    )
    assert models.status_code == 422
    assert _detail(models)["type"] == "invalid_request_error"


def test_allowed_providers_validated_against_c0_declared_identities_at_issue_and_rotate() -> None:
    env = Env(config=provider_config())
    ok = env.client.post(
        "/admin/api-keys",
        json={
            "project_id": "p",
            "name": "agg",
            "allowed_providers": ["OpenRouter", "openrouter"],
        },
        headers=ADMIN,
    )
    assert ok.status_code == 201
    secret_response = ok.json()
    assert set(secret_response) == {"id", "project_id", "name", "created_at", "api_key"}
    assert "allowed_providers" not in json.dumps(secret_response)
    detail = env.client.get(f"/admin/api-keys/{ok.json()['id']}", headers=ADMIN).json()
    assert detail["allowed_providers"] == ["openrouter"]
    inherited = env.client.post(f"/admin/api-keys/{detail['key_id']}/rotate", headers=ADMIN)
    assert inherited.status_code == 201
    detail2 = env.client.get(f"/admin/api-keys/{inherited.json()['id']}", headers=ADMIN).json()
    assert detail2["allowed_providers"] == ["openrouter"]
    overridden = env.client.post(
        f"/admin/api-keys/{detail2['key_id']}/rotate",
        json={"allowed_providers": ["first_party", "plain-primary"]},
        headers=ADMIN,
    )
    assert overridden.status_code == 201
    detail3 = env.client.get(f"/admin/api-keys/{overridden.json()['id']}", headers=ADMIN).json()
    assert detail3["allowed_providers"] == ["first_party", "plain-primary"]
    bad_rotate = env.client.post(
        f"/admin/api-keys/{detail3['key_id']}/rotate",
        json={"allowed_providers": ["google"]},
        headers=ADMIN,
    )
    assert bad_rotate.status_code == 422
    assert _detail(bad_rotate)["type"] == "validation_error"
    empty_rotate = env.client.post(
        f"/admin/api-keys/{detail3['key_id']}/rotate",
        json={"allowed_providers": []},
        headers=ADMIN,
    )
    assert empty_rotate.status_code == 422
    assert _detail(empty_rotate)["type"] == "validation_error"
    assert env.client.get(f"/admin/api-keys/{detail3['key_id']}", headers=ADMIN).status_code == 200


def test_allowed_providers_never_uses_real_upstream_identity() -> None:
    from sabiroute.providers.registry import registry_from_config

    openrouter = registry_from_config(provider_config()).get("sabiroute-openrouter")
    assert provider_allowed(("openrouter",), openrouter) is True
    assert provider_allowed(("google",), openrouter) is False


def test_allowed_providers_filters_before_selection_fail_closed() -> None:
    env = Env(config=provider_config())
    router = env.state.router
    evaluation = router.evaluate_candidates(
        ["sabiroute-openrouter", "plain-primary"], allowed_providers=("openrouter",)
    )
    assert evaluation.capability_eligible_deployments == ("sabiroute-openrouter",)
    assert evaluation.capability_excluded_deployments == {
        "plain-primary": ("provider:first_party",)
    }
    excluded = router.evaluate_candidates(
        ["sabiroute-openrouter", "plain-primary"], allowed_providers=("unknown-provider",)
    )
    assert excluded.capability_eligible_deployments == ()
    assert set(excluded.capability_excluded_deployments) == {
        "sabiroute-openrouter",
        "plain-primary",
    }
    assert excluded.available_deployments == ()
    env.state.health.mark_failure("plain-primary")
    healthy = router.evaluate_candidates(
        ["sabiroute-openrouter", "plain-primary"], allowed_providers=("openrouter",)
    )
    assert healthy.capability_eligible_deployments == ("sabiroute-openrouter",)
    assert healthy.capability_excluded_deployments == {"plain-primary": ("provider:first_party",)}


def test_allowed_providers_enforced_on_v1_completions() -> None:
    env = Env(config=provider_config())
    allowed, allowed_secret = env.key(name="agg-only", allowed_providers=("openrouter",))
    denied, denied_secret = env.key(name="plain-only", allowed_providers=("first_party",))
    body_agg = {
        "model": "sabiroute-openrouter",
        "messages": [{"role": "user", "content": "hi"}],
    }
    ok = env.client.post(
        "/v1/chat/completions",
        json=body_agg,
        headers={"Authorization": f"Bearer {allowed_secret}"},
    )
    assert ok.status_code == 200
    calls_before = len(env.state.client.calls)
    refused = env.client.post(
        "/v1/chat/completions",
        json={"model": "plain-primary", "messages": [{"role": "user", "content": "hi"}]},
        headers={"Authorization": f"Bearer {allowed_secret}"},
    )
    assert refused.status_code == 503
    error = refused.json()["error"]
    assert error["type"] == "no_capable_deployment"
    assert error["allowed_providers"] == ["openrouter"]
    assert len(env.state.client.calls) == calls_before
    both, both_secret = env.key(
        name="both", allowed_providers=("first_party",), allowed_models=("plain-primary",)
    )
    wrong_model = env.client.post(
        "/v1/chat/completions",
        json=body_agg,
        headers={"Authorization": f"Bearer {both_secret}"},
    )
    assert wrong_model.status_code == 403
    assert wrong_model.json()["error"]["type"] == "model_not_allowed"
    right_model = env.client.post(
        "/v1/chat/completions",
        json={"model": "plain-primary", "messages": [{"role": "user", "content": "hi"}]},
        headers={"Authorization": f"Bearer {both_secret}"},
    )
    assert right_model.status_code == 200
    assert allowed.key_id and denied.key_id and denied_secret


def test_allowed_providers_enforced_on_free_pool_path() -> None:
    store = InMemoryApiKeyStore()
    store.shared_inference = True
    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(),
        key_store=store,
        free_pool=FreePoolPolicy(enabled=True, eligible_deployments=frozenset({"primary"})),
    )
    record, _secret = issue_api_key(store, project_id="proj", name="agg-only")
    app = create_app(state=state)
    request = Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/v1/chat/completions",
            "raw_path": b"/v1/chat/completions",
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "client": ("127.0.0.1", 1),
            "server": ("test", 80),
            "app": app,
            "state": {
                "api_identity": ApiKeyIdentity(
                    key_id=record.key_id,
                    project_id=record.project_id,
                    allowed_providers=("openrouter",),
                )
            },
        }
    )
    payload = ChatCompletionRequest.model_validate(
        {
            "model": "primary",
            "messages": [{"role": "user", "content": "hello"}],
            "sabi_route_free_chat": True,
        }
    )
    response = asyncio.run(chat_completions(payload, request))
    assert response.status_code == 503
    body = json.loads(response.body)
    assert body["error"]["type"] == "free_pool_no_capable_deployment"
    assert state.client.calls == []


def test_allowed_providers_survives_rotate_and_not_in_secret_response() -> None:
    env = Env(config=provider_config())
    created = env.client.post(
        "/admin/api-keys",
        json={"project_id": "p", "name": "agg", "allowed_providers": ["openrouter"]},
        headers=ADMIN,
    )
    assert created.status_code == 201
    old_id = created.json()["id"]
    rotated = env.client.post(f"/admin/api-keys/{old_id}/rotate", headers=ADMIN)
    assert rotated.status_code == 201
    new = rotated.json()
    assert set(new) == {"id", "project_id", "name", "created_at", "api_key"}
    assert "openrouter" not in json.dumps(new)
    detail = env.client.get(f"/admin/api-keys/{new['id']}", headers=ADMIN).json()
    assert detail["allowed_providers"] == ["openrouter"]
    old = env.key_store.get(old_id)
    assert old is not None
    assert detail["lineage_id"] == old.lineage_id


# ---------------------------------------------------------------------------
# Tenant audit (P-S2-18)
# ---------------------------------------------------------------------------


def test_tenant_key_write_writes_one_tenant_audit_row_without_secret(env: Env) -> None:
    data = _matrix_env(env)
    org, ws1 = data["org"], data["ws1"]
    owner = env.login("owner@acme.example")
    created = owner.post(
        "/admin/api-keys",
        json={"project_id": ws1.id, "name": "audited", "workspace_id": ws1.id},
        headers=CSRF,
    )
    assert created.status_code == 201
    secret = created.json()["api_key"]
    key_id = created.json()["id"]
    assert owner.put(
        f"/admin/api-keys/{key_id}/budget", json={"daily_tokens": 10}, headers=CSRF
    ).status_code == 200
    assert owner.put(
        f"/admin/api-keys/{key_id}/rate-limit",
        json={"requests_per_minute": 5, "burst_capacity": 5},
        headers=CSRF,
    ).status_code == 200
    rotated = owner.post(f"/admin/api-keys/{key_id}/rotate", headers=CSRF)
    assert rotated.status_code == 201
    new_id = rotated.json()["id"]
    assert owner.post(f"/admin/api-keys/{new_id}/revoke", headers=CSRF).status_code == 200
    rows = env.tenancy.list_audit(org.id)
    actions = {row.action for row in rows}
    assert {
        "key.created",
        "key.rotated",
        "key.revoked",
        "key.budget_updated",
        "key.rate_limit_updated",
    } <= actions
    key_rows = [row for row in rows if row.action.startswith("key.")]
    assert len(key_rows) == 5
    for row in key_rows:
        assert row.target_type == "api_key"
        assert row.actor_member_id == data["members"]["org_owner"].id
        assert row.request_id
        assert secret not in repr(row)
    before = len(env.tenancy.list_audit(org.id))
    owner.post(f"/admin/api-keys/{new_id}/revoke", headers=CSRF)
    assert len(env.tenancy.list_audit(org.id)) == before
    env.client.post("/admin/api-keys", json={"project_id": "p", "name": "op"}, headers=ADMIN)
    assert len(env.tenancy.list_audit(org.id)) == before


# ---------------------------------------------------------------------------
# Flags, separation, TBR-14
# ---------------------------------------------------------------------------


def test_tenant_routes_absent_or_403_when_cloud_account_disabled() -> None:
    env = Env(enabled=False)
    env.org_with_owner()
    r = env.client.post(
        "/admin/auth/login", json={"email": "owner@acme.example", "password": PASSWORD}
    )
    assert r.status_code == 404  # tenant routes are not registered while off
    r2 = env.client.get("/admin/api-keys", cookies={COOKIE_NAME: "anything"})
    assert r2.status_code == 401
    assert env.client.get("/admin/api-keys", headers=ADMIN).status_code == 200


def test_operator_admin_key_does_not_open_tenant_path_and_vice_versa(env: Env) -> None:
    env.org_with_owner()
    assert env.client.get("/admin/org", headers=ADMIN).status_code == 401
    owner = env.login("owner@acme.example")
    assert owner.get("/admin/api-keys").status_code == 200
    assert owner.get("/admin/health").status_code == 401
    assert owner.get("/admin/console").status_code == 401
    assert (
        owner.post("/admin/api-keys/whatever/reconcile-lineage", headers=CSRF).status_code
        == 401
    )


def test_tbr14_flag_off_behaviour_unchanged(env: Env) -> None:
    from sabiroute.api import admin as admin_module
    from sabiroute.security.permissions import AdminRole, required_role

    routes = [(r.path, r.methods) for r in admin_module.router.routes]
    assert len(routes) == 39
    cooldown_reset = next(
        route
        for route in admin_module.router.routes
        if route.path == "/admin/routing/auth-cooldowns/reset"
    )
    assert cooldown_reset.methods == {"POST"}
    assert cooldown_reset.include_in_schema is False
    assert (
        required_role("POST", "/admin/routing/auth-cooldowns/reset")
        is AdminRole.ADMIN
    )
    assert (
        "/admin/routing/auth-cooldowns/reset" not in env.app.openapi()["paths"]
    )
    assert ("/admin/api-keys/{key_id}", {"GET"}) in routes
    assert not any("PATCH" in (m or set()) for _, m in routes)
    mutating = {(m, p) for p, methods in routes for m in (methods or set()) if m != "GET"}
    assert ("POST", "/admin/api-keys") in mutating
    assert ("POST", "/admin/api-keys/{key_id}/rotate") in mutating
    assert ("POST", "/admin/api-keys/{key_id}/revoke") in mutating
    assert ("PUT", "/admin/api-keys/{key_id}/budget") in mutating
    assert ("DELETE", "/admin/api-keys/{key_id}/budget") in mutating
    assert ("PUT", "/admin/api-keys/{key_id}/rate-limit") in mutating
    assert ("DELETE", "/admin/api-keys/{key_id}/rate-limit") in mutating
    config = make_config().model_copy(
        update={"console": ConsoleSettings(writes_enabled=False)}
    )
    state = build_gateway_state(
        config=config, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    client = TestClient(create_app(state=state))
    refused = client.post(
        "/admin/api-keys",
        json={"project_id": "p", "name": "n"},
        headers={**ADMIN, CONSOLE_HEADER: "1"},
    )
    assert refused.status_code == 403
    assert _detail(refused)["type"] == "console_writes_disabled"
    assert client.post(
        "/admin/api-keys", json={"project_id": "p", "name": "n"}, headers=ADMIN
    ).status_code == 201


# ---------------------------------------------------------------------------
# Migration 0013 (P-S2-03/15/17)
# ---------------------------------------------------------------------------


def test_revision_0013_upgrade_twice_check_schema_and_reverse_sql() -> None:
    engine = create_engine("sqlite:///:memory:")
    ensure_schema(engine, groups="full")
    ensure_schema(engine, groups="full")
    cols = {c["name"] for c in inspect(engine).get_columns(_API_KEYS.name)}
    assert {"allowed_providers", "expires_at", "last_used_at"} <= cols
    nullable = {
        c["name"]: c["nullable"]
        for c in inspect(engine).get_columns(_API_KEYS.name)
        if c["name"] in {"allowed_providers", "expires_at", "last_used_at"}
    }
    assert all(nullable.values())
    check_schema(engine)
    with engine.begin() as conn:
        for statement in REVERSE_SQL_0013:
            conn.execute(text(statement))
    after = {c["name"] for c in inspect(engine).get_columns(_API_KEYS.name)}
    assert not ({"allowed_providers", "expires_at", "last_used_at"} & after)
    with engine.begin() as conn:
        revisions = [
            r[0] for r in conn.execute(text("SELECT revision FROM sabiroute_schema_versions"))
        ]
    assert "0013-wp03-api-key-tenant-extensions" in revisions


def test_migration_0013_on_legacy_table_without_columns() -> None:
    engine = create_engine("sqlite:///:memory:")
    ensure_schema(engine, groups="full")
    with engine.begin() as conn:
        for statement in REVERSE_SQL_0013:
            conn.execute(text(statement))
    assert not (
        {"allowed_providers", "expires_at", "last_used_at"}
        & {c["name"] for c in inspect(engine).get_columns(_API_KEYS.name)}
    )
    ensure_schema(engine, groups="full")
    cols = {c["name"] for c in inspect(engine).get_columns(_API_KEYS.name)}
    assert {"allowed_providers", "expires_at", "last_used_at"} <= cols
    check_schema(engine)
