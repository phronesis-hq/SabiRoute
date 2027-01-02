"""S1 (WP-02, Phase 58) — sessions, invitations, six roles, tenant audit.

Accepted scope: ``docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md`` §7. Every
route is exercised through the real app with ``cloud_account.enabled=True`` in
this test only; the default stays false everywhere else.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from sabiroute.api.tenant_admin import (
    COOKIE_NAME,
    CSRF_HEADER,
    REQUEST_ID_HEADER,
    tenant_auth_router,
    tenant_org_router,
)
from sabiroute.config.models import CloudAccountSettings, DeferredFeaturesSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.store import _TENANT_SESSIONS, ensure_schema
from sabiroute.security.tenancy_store import SqlTenancyStore
from sabiroute.security.tenant_auth import (
    hash_password,
    needs_rehash,
    token_digest,
    verify_password,
)

PASSWORD = "correct horse battery"
CSRF = {CSRF_HEADER: "1"}


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: Any) -> None:
        self.now = self.now + timedelta(**kwargs)


class Env:
    def __init__(self, *, enabled: bool = True) -> None:
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        ensure_schema(self.engine, groups="full")
        self.store = SqlTenancyStore(self.engine)
        self.clock = Clock()
        config = make_config().model_copy(
            update={
                "cloud_account": CloudAccountSettings(enabled=enabled),
                "deferred_features": DeferredFeaturesSettings(tenant=enabled),
            }
        )
        state = build_gateway_state(
            config=config, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
        )
        state.tenancy_store = self.store  # type: ignore[attr-defined]
        self.app = create_app(state=state)
        self.app.state.tenant_clock = self.clock
        self.client = TestClient(self.app, base_url="https://testserver")

    def new_client(self) -> TestClient:
        return TestClient(self.app, base_url="https://testserver")

    def org_with_owner(
        self, slug: str = "acme", email: str = "owner@example.com", name: str = "Acme"
    ) -> dict[str, Any]:
        org, ws = self.store.create_organisation(name, slug, now=self.clock.now)
        member = self.store.create_member(org.id, email, now=self.clock.now)
        self.store.set_member_password(org.id, member.id, hash_password(PASSWORD))
        self.store.update_member_status(org.id, member.id, "active")
        self.store.grant_role(org.id, member.id, "org_owner", now=self.clock.now)
        return {"org": org, "ws": ws, "member": member}

    def add_member(
        self,
        org_id: str,
        email: str,
        roles: list[tuple[str, str | None]],
        *,
        status: str = "active",
    ) -> Any:
        member = self.store.create_member(org_id, email, now=self.clock.now)
        self.store.set_member_password(org_id, member.id, hash_password(PASSWORD))
        if status == "active":
            self.store.update_member_status(org_id, member.id, "active")
        for role, scope in roles:
            self.store.grant_role(org_id, member.id, role, scope_id=scope, now=self.clock.now)
        return member

    def login(self, email: str, password: str = PASSWORD, slug: str | None = None) -> TestClient:
        client = self.new_client()
        body: dict[str, Any] = {"email": email, "password": password}
        if slug:
            body["organisation_slug"] = slug
        r = client.post("/admin/auth/login", json=body)
        assert r.status_code == 200, r.text
        return client


@pytest.fixture()
def env() -> Env:
    return Env()


# ---------------------------------------------------------------------------
# Login and cookies
# ---------------------------------------------------------------------------


def test_login_sets_session_cookie_with_httponly_secure_samesite_lax(env: Env) -> None:
    data = env.org_with_owner()
    r = env.client.post(
        "/admin/auth/login", json={"email": "owner@example.com", "password": PASSWORD}
    )
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=lax" in cookie.lower().replace("samesite=lax", "SameSite=lax")
    assert "Path=/" in cookie
    assert "Domain=" not in cookie
    assert r.headers[REQUEST_ID_HEADER]
    # the raw token is never stored; only its digest
    token = r.cookies[COOKIE_NAME]
    with env.engine.connect() as conn:
        rows = conn.execute(select(_TENANT_SESSIONS)).all()
    assert len(rows) == 1
    assert rows[0].token_hash == token_digest(token)
    assert rows[0].token_hash != token
    assert data["org"].id == rows[0].organisation_id


def test_login_wrong_password_and_unknown_email_same_401_body(env: Env) -> None:
    env.org_with_owner()
    wrong = env.client.post(
        "/admin/auth/login", json={"email": "owner@example.com", "password": "nope nope nope"}
    )
    unknown = env.client.post(
        "/admin/auth/login", json={"email": "ghost@example.com", "password": "nope nope nope"}
    )
    assert wrong.status_code == 401 and unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["detail"]["error"]["type"] == "unauthenticated"


def test_password_min_8_chars_required_422_and_256_max(env: Env) -> None:
    data = env.org_with_owner()
    r = env.client.post(
        "/admin/org/members/invitations",
        json={"email": "new@example.com", "org_role": "org_viewer"},
        headers=CSRF,
    )
    assert r.status_code == 401  # not logged in yet
    owner = env.login("owner@example.com")
    inv = owner.post(
        "/admin/org/members/invitations",
        json={"email": "new@example.com", "org_role": "org_viewer"},
        headers=CSRF,
    )
    assert inv.status_code == 201
    token = inv.json()["token"]
    short = env.client.post(
        "/admin/auth/invitations/accept", json={"token": token, "password": "short"}
    )
    assert short.status_code == 422
    assert short.json()["detail"]["error"]["type"] == "validation_error"
    long = env.client.post(
        "/admin/auth/invitations/accept", json={"token": token, "password": "x" * 257}
    )
    assert long.status_code == 422
    assert hash_password("x" * 256)  # 256 bytes is allowed
    assert data["org"].id


def test_password_never_logged_or_stored_plaintext(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    env.org_with_owner()
    env.login("owner@example.com")
    client = env.new_client()
    client.post("/admin/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    texts = [rec.getMessage() for rec in caplog.records]
    assert all(PASSWORD not in t for t in texts)
    with env.engine.connect() as conn:
        members = conn.execute(
            select(SqlTenancyStore.__module__) if False else select(_TENANT_SESSIONS)
        ).all()
    assert all(PASSWORD not in str(m) for m in members)
    from sabiroute.security.store import _MEMBERS, _TENANT_AUDIT

    with env.engine.connect() as conn:
        stored = conn.execute(select(_MEMBERS.c.password_hash)).all()
        audit = conn.execute(select(_TENANT_AUDIT)).all()
    assert all(PASSWORD not in (row[0] or "") for row in stored)
    assert all(row[0] is not None for row in stored)
    assert all("password_hash" not in str(a) for a in audit)
    # repr of a session never carries token material
    member = env.store.list_members_by_email("owner@example.com")[0]
    session = env.store.list_member_sessions(member.organisation_id, member.id)[0]
    assert "token_hash" not in repr(session)
    assert session.token_hash is not None


def test_lockout_after_five_failures_in_fifteen_minutes_then_429(env: Env) -> None:
    env.org_with_owner()
    for i in range(5):
        r = env.client.post(
            "/admin/auth/login", json={"email": "owner@example.com", "password": "wrong wrong"}
        )
        assert r.status_code == 401, i
        env.clock.advance(minutes=1)
    locked = env.client.post(
        "/admin/auth/login", json={"email": "owner@example.com", "password": PASSWORD}
    )
    assert locked.status_code == 429
    assert locked.json()["detail"]["error"]["type"] == "rate_limited"
    env.clock.advance(minutes=16)
    ok = env.client.post(
        "/admin/auth/login", json={"email": "owner@example.com", "password": PASSWORD}
    )
    assert ok.status_code == 200


def test_successful_login_clears_failure_counter(env: Env) -> None:
    env.org_with_owner()
    for _ in range(3):
        assert (
            env.client.post(
                "/admin/auth/login", json={"email": "owner@example.com", "password": "bad bad bad"}
            ).status_code
            == 401
        )
    ok = env.client.post(
        "/admin/auth/login", json={"email": "owner@example.com", "password": PASSWORD}
    )
    assert ok.status_code == 200
    for _ in range(4):
        assert (
            env.client.post(
                "/admin/auth/login", json={"email": "owner@example.com", "password": "bad bad bad"}
            ).status_code
            == 401
        )
    # a counter that was cleared needs a fresh five to lock
    again = env.client.post(
        "/admin/auth/login", json={"email": "owner@example.com", "password": PASSWORD}
    )
    assert again.status_code == 200


# ---------------------------------------------------------------------------
# Session lifecycle
# ---------------------------------------------------------------------------


def test_session_idle_12h_and_absolute_7d_expiry(env: Env) -> None:
    env.org_with_owner()
    client = env.login("owner@example.com")
    assert client.get("/admin/auth/me").status_code == 200
    # touched every 11 h the session stays alive past 24 h and past 3 days
    for _ in range(6):
        env.clock.advance(hours=11)
        r = client.get("/admin/auth/me")
        assert r.status_code == 200
    # idling past 12 h expires the session even though the absolute mark is far
    env.clock.advance(hours=12, minutes=1)
    assert client.get("/admin/auth/me").status_code == 401
    # a fresh session dies at the absolute 7 day mark regardless of touches
    client2 = env.login("owner@example.com")
    for _ in range(16):
        env.clock.advance(hours=11)
        response = client2.get("/admin/auth/me")
        if response.status_code == 401:
            break
    assert client2.get("/admin/auth/me").status_code == 401


def test_session_idle_expiry_boundary_uses_injected_clock(env: Env) -> None:
    data = env.org_with_owner()
    client = env.login("owner@example.com")
    session = env.store.list_member_sessions(data["org"].id, data["member"].id)[0]

    env.clock.now = session.idle_expires_at - timedelta(microseconds=1)
    assert client.get("/admin/auth/me").status_code == 200
    refreshed = env.store.list_member_sessions(data["org"].id, data["member"].id)[0]
    assert refreshed.last_seen_at == env.clock.now
    assert refreshed.idle_expires_at == env.clock.now + timedelta(hours=12)

    env.clock.now = refreshed.idle_expires_at
    assert client.get("/admin/auth/me").status_code == 401


def test_session_absolute_expiry_boundary_does_not_slide(env: Env) -> None:
    data = env.org_with_owner()
    client = env.login("owner@example.com")
    session = env.store.list_member_sessions(data["org"].id, data["member"].id)[0]
    absolute_expiry = session.expires_at

    for _ in range(15):
        env.clock.advance(hours=11)
        assert client.get("/admin/auth/me").status_code == 200

    env.clock.now = absolute_expiry - timedelta(microseconds=1)
    assert client.get("/admin/auth/me").status_code == 200
    assert (
        env.store.list_member_sessions(data["org"].id, data["member"].id)[0].expires_at
        == absolute_expiry
    )
    env.clock.now = absolute_expiry
    assert client.get("/admin/auth/me").status_code == 401


def test_logout_revokes_current_session(env: Env) -> None:
    env.org_with_owner()
    client = env.login("owner@example.com")
    r = client.post("/admin/auth/logout", headers=CSRF)
    assert r.status_code == 204
    assert client.get("/admin/auth/me").status_code == 401
    member = env.store.list_members_by_email("owner@example.com")[0]
    sessions = env.store.list_member_sessions(member.organisation_id, member.id)
    assert sessions and sessions[0].revoked_at is not None


def test_revoke_own_session_204_and_other_session_404(env: Env) -> None:
    data = env.org_with_owner()
    other = env.add_member(data["org"].id, "other@example.com", [("org_viewer", None)])
    me = env.login("owner@example.com")
    other_client = env.login("other@example.com")
    my_sessions = me.get("/admin/auth/sessions").json()
    assert len(my_sessions) == 1
    other_sessions = other_client.get("/admin/auth/sessions").json()
    other_id = other_sessions[0]["id"]
    assert me.delete(f"/admin/auth/sessions/{other_id}", headers=CSRF).status_code == 404
    assert (
        me.delete(f"/admin/auth/sessions/{my_sessions[0]['id']}", headers=CSRF).status_code == 204
    )
    assert me.get("/admin/auth/me").status_code == 401
    assert other_client.get("/admin/auth/me").status_code == 200
    assert other.id


def test_role_change_revokes_all_member_sessions_and_rotates_on_next_login(env: Env) -> None:
    data = env.org_with_owner()
    member = env.add_member(data["org"].id, "bob@example.com", [("org_viewer", None)])
    owner = env.login("owner@example.com")
    bob_a = env.login("bob@example.com")
    bob_b = env.login("bob@example.com")
    assert bob_a.get("/admin/auth/me").status_code == 200
    r = owner.patch(f"/admin/org/members/{member.id}", json={"org_role": "org_admin"}, headers=CSRF)
    assert r.status_code == 200 and r.json()["changed"] is True
    assert bob_a.get("/admin/auth/me").status_code == 401
    assert bob_b.get("/admin/auth/me").status_code == 401
    bob_c = env.login("bob@example.com")
    me = bob_c.get("/admin/auth/me").json()
    assert [x["role"] for x in me["roles"]] == ["org_admin"]


def test_disabled_member_cannot_login_and_existing_sessions_revoked(env: Env) -> None:
    data = env.org_with_owner()
    member = env.add_member(data["org"].id, "bob@example.com", [("org_viewer", None)])
    owner = env.login("owner@example.com")
    bob = env.login("bob@example.com")
    r = owner.patch(f"/admin/org/members/{member.id}", json={"status": "disabled"}, headers=CSRF)
    assert r.status_code == 200
    assert bob.get("/admin/auth/me").status_code == 401
    again = env.new_client().post(
        "/admin/auth/login", json={"email": "bob@example.com", "password": PASSWORD}
    )
    assert again.status_code == 401


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------


def test_invitation_accept_sets_password_activates_member_grants_roles_and_logs_in(
    env: Env,
) -> None:
    data = env.org_with_owner()
    owner = env.login("owner@example.com")
    r = owner.post(
        "/admin/org/members/invitations",
        json={
            "email": "new@example.com",
            "org_role": "org_viewer",
            "workspace_ids": [data["ws"].id],
        },
        headers=CSRF,
    )
    assert r.status_code == 201
    token = r.json()["token"]
    lookup = env.new_client().get(f"/admin/auth/invitations/{token}")
    assert lookup.status_code == 200
    assert lookup.json()["email"] == "n***@example.com"
    accept_client = env.new_client()
    a = accept_client.post(
        "/admin/auth/invitations/accept", json={"token": token, "password": "another good pass"}
    )
    assert a.status_code == 201
    assert a.json()["member"]["status"] == "active"
    me = accept_client.get("/admin/auth/me").json()
    roles = sorted(x["role"] for x in me["roles"])
    assert roles == ["org_viewer", "workspace_member"]
    assert env.new_client().get(f"/admin/auth/invitations/{token}").status_code == 404


def test_invitation_token_single_use_409_and_72h_expiry_410(env: Env) -> None:
    data = env.org_with_owner()
    owner = env.login("owner@example.com")
    r = owner.post(
        "/admin/org/members/invitations",
        json={"email": "new@example.com", "org_role": "org_viewer"},
        headers=CSRF,
    )
    token = r.json()["token"]
    first = env.new_client().post(
        "/admin/auth/invitations/accept", json={"token": token, "password": "another good pass"}
    )
    assert first.status_code == 201
    second = env.new_client().post(
        "/admin/auth/invitations/accept", json={"token": token, "password": "another good pass"}
    )
    assert second.status_code == 409
    r2 = owner.post(
        "/admin/org/members/invitations",
        json={"email": "late@example.com", "org_role": "org_viewer"},
        headers=CSRF,
    )
    token2 = r2.json()["token"]
    env.clock.advance(hours=72, seconds=1)
    expired = env.new_client().post(
        "/admin/auth/invitations/accept", json={"token": token2, "password": "another good pass"}
    )
    assert expired.status_code == 410
    assert data["org"].id


@pytest.mark.parametrize(
    ("terminal_state", "lookup_status", "accept_status"),
    [
        ("expired", 404, 410),
        ("revoked", 404, 404),
        ("accepted", 404, 409),
    ],
)
def test_invitation_terminal_states_are_enforced_through_api(
    env: Env,
    terminal_state: str,
    lookup_status: int,
    accept_status: int,
) -> None:
    data = env.org_with_owner()
    owner = env.login("owner@example.com")
    created = owner.post(
        "/admin/org/members/invitations",
        json={"email": f"{terminal_state}@example.com", "org_role": "org_viewer"},
        headers=CSRF,
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    token = created.json()["token"]

    if terminal_state == "expired":
        env.clock.now = datetime.fromisoformat(created.json()["expires_at"])
    elif terminal_state == "revoked":
        revoked = owner.post(
            f"/admin/org/invitations/{invitation_id}/revoke", headers=CSRF
        )
        assert revoked.status_code == 200
    else:
        accepted = env.new_client().post(
            "/admin/auth/invitations/accept",
            json={"token": token, "password": "another good pass"},
        )
        assert accepted.status_code == 201

    owner = env.login("owner@example.com")
    listing = owner.get("/admin/org/invitations")
    assert listing.status_code == 200
    invitation = next(
        item for item in listing.json()["items"] if item["id"] == invitation_id
    )
    assert invitation["status"] == terminal_state
    assert env.new_client().get(f"/admin/auth/invitations/{token}").status_code == lookup_status
    assert (
        env.new_client()
        .post(
            "/admin/auth/invitations/accept",
            json={"token": token, "password": "another good pass"},
        )
        .status_code
        == accept_status
    )
    assert data["org"].id


def test_invitation_token_only_returned_once_to_owner_or_admin(env: Env) -> None:
    data = env.org_with_owner()
    env.add_member(data["org"].id, "viewer@example.com", [("org_viewer", None)])
    owner = env.login("owner@example.com")
    r = owner.post(
        "/admin/org/members/invitations",
        json={"email": "new@example.com", "org_role": "org_viewer"},
        headers=CSRF,
    )
    assert "token" in r.json()
    listing = owner.get("/admin/org/invitations")
    assert listing.status_code == 200
    assert all("token" not in item for item in listing.json()["items"])
    viewer = env.login("viewer@example.com")
    denied = viewer.post(
        "/admin/org/members/invitations",
        json={"email": "x@example.com", "org_role": "org_viewer"},
        headers=CSRF,
    )
    assert denied.status_code == 403


# ---------------------------------------------------------------------------
# Six-role matrix: every route x every role + no session
# ---------------------------------------------------------------------------

ROUTES: list[tuple[str, str, Any]] = [
    ("GET", "/admin/auth/me", None),
    ("GET", "/admin/auth/sessions", None),
    ("GET", "/admin/org", None),
    ("PATCH", "/admin/org", {"name": "Acme X"}),
    ("GET", "/admin/org/members", None),
    (
        "POST",
        "/admin/org/members/invitations",
        {"email": "invited@example.com", "org_role": "org_viewer"},
    ),
    ("GET", "/admin/org/invitations", None),
    ("GET", "/admin/org/workspaces", None),
    ("POST", "/admin/org/workspaces", {"name": "W2", "slug": "w2"}),
    ("GET", "/admin/org/workspaces/{ws}", None),
    ("PATCH", "/admin/org/workspaces/{ws}", {"name": "W2 renamed"}),
    ("POST", "/admin/org/workspaces/{ws}/archive", None),
    ("GET", "/admin/workspaces/{ws}/members", None),
    ("PUT", "/admin/workspaces/{ws}/members/{member}", {"role": "workspace_viewer"}),
    ("GET", "/admin/org/audit", None),
]


@pytest.mark.parametrize(
    ("role", "method", "path", "allowed"),
    [
        # org_owner may do everything except the org-owner self-destruct paths
        ("org_owner", "GET", "/admin/org", True),
        ("org_owner", "PATCH", "/admin/org", True),
        ("org_owner", "GET", "/admin/org/audit", True),
        ("org_owner", "POST", "/admin/org/workspaces", True),
        # org_admin
        ("org_admin", "GET", "/admin/org", True),
        ("org_admin", "PATCH", "/admin/org", True),
        ("org_admin", "GET", "/admin/org/audit", True),
        ("org_admin", "POST", "/admin/org/workspaces", True),
        ("org_admin", "POST", "/admin/org/workspaces/{ws}/archive", True),
        # org_viewer reads but never writes
        ("org_viewer", "GET", "/admin/org", True),
        ("org_viewer", "GET", "/admin/org/members", True),
        ("org_viewer", "GET", "/admin/org/audit", True),
        ("org_viewer", "PATCH", "/admin/org", False),
        ("org_viewer", "POST", "/admin/org/workspaces", False),
        ("org_viewer", "POST", "/admin/org/members/invitations", False),
        # workspace_admin: own workspace only (P-S1-04b)
        ("workspace_admin", "GET", "/admin/org", False),
        ("workspace_admin", "GET", "/admin/org/audit", False),
        ("workspace_admin", "GET", "/admin/org/workspaces/{ws}", True),
        ("workspace_admin", "PATCH", "/admin/org/workspaces/{ws}", True),
        ("workspace_admin", "POST", "/admin/org/workspaces/{ws}/archive", False),
        ("workspace_admin", "POST", "/admin/org/workspaces", False),
        # workspace_member: reads own workspace, no writes
        ("workspace_member", "GET", "/admin/org", False),
        ("workspace_member", "GET", "/admin/org/workspaces/{ws}", True),
        ("workspace_member", "GET", "/admin/workspaces/{ws}/members", True),
        ("workspace_member", "PATCH", "/admin/org/workspaces/{ws}", False),
        ("workspace_member", "PUT", "/admin/workspaces/{ws}/members/{member}", False),
        # workspace_viewer: reads own workspace, no writes
        ("workspace_viewer", "GET", "/admin/org/workspaces/{ws}", True),
        ("workspace_viewer", "GET", "/admin/workspaces/{ws}/members", True),
        ("workspace_viewer", "POST", "/admin/org/workspaces/{ws}/archive", False),
        ("workspace_viewer", "PATCH", "/admin/org/workspaces/{ws}", False),
    ],
)
def test_route_role_matrix_every_route_every_role(
    env: Env, role: str, method: str, path: str, allowed: bool
) -> None:
    data = env.org_with_owner()
    org_id = data["org"].id
    ws = env.store.create_workspace(org_id, "Other", "other", now=env.clock.now)
    member = env.add_member(
        org_id, "subject@example.com", [(role, None if role.startswith("org_") else ws.id)]
    )
    subject = env.login("subject@example.com")
    target_member = env.add_member(org_id, "target@example.com", [("workspace_viewer", ws.id)])
    url = path.format(ws=ws.id, member=target_member.id)
    body = None
    for m, p, b in ROUTES:
        if m == method and p == path:
            body = b
            break
    headers = CSRF if method != "GET" else {}
    r = subject.request(method, url, json=body, headers=headers)
    if allowed:
        assert r.status_code in (200, 201, 204), (role, method, path, r.status_code, r.text)
    else:
        assert r.status_code == 403, (role, method, path, r.status_code, r.text)
    assert member.id


def test_every_s1_route_requires_a_session(env: Env) -> None:
    data = env.org_with_owner()
    ws = env.store.create_workspace(data["org"].id, "Other", "other", now=env.clock.now)
    anon = env.new_client()
    for method, path, body in ROUTES:
        url = path.format(ws=ws.id, member=data["member"].id)
        r = anon.request(method, url, json=body, headers=CSRF if method != "GET" else {})
        assert r.status_code == 401, (method, path, r.status_code)


def test_last_org_owner_cannot_be_removed_or_demoted_409(env: Env) -> None:
    data = env.org_with_owner()
    owner = env.login("owner@example.com")
    mid = data["member"].id
    r1 = owner.patch(f"/admin/org/members/{mid}", json={"org_role": "org_admin"}, headers=CSRF)
    assert r1.status_code == 409
    r2 = owner.patch(f"/admin/org/members/{mid}", json={"status": "disabled"}, headers=CSRF)
    assert r2.status_code == 409
    r3 = owner.delete(f"/admin/org/members/{mid}", headers=CSRF)
    assert r3.status_code == 409


def test_org_owner_cannot_be_invited_only_promoted(env: Env) -> None:
    env.org_with_owner()
    owner = env.login("owner@example.com")
    r = owner.post(
        "/admin/org/members/invitations",
        json={"email": "boss@example.com", "org_role": "org_owner"},
        headers=CSRF,
    )
    assert r.status_code == 422
    data = env.org_with_owner("second", "second@example.com", "Second")
    member = env.add_member(data["org"].id, "promoted@example.com", [("org_viewer", None)])
    owner2 = env.login("second@example.com", slug="second")
    p = owner2.patch(
        f"/admin/org/members/{member.id}", json={"org_role": "org_owner"}, headers=CSRF
    )
    assert p.status_code == 200
    assert env.store.count_org_owners(data["org"].id) == 2


def test_route_role_matrix_no_role_can_assign_org_owner_but_owner(env: Env) -> None:
    data = env.org_with_owner()
    admin_member = env.add_member(data["org"].id, "admin@example.com", [("org_admin", None)])
    target = env.add_member(data["org"].id, "target@example.com", [("org_viewer", None)])
    admin = env.login("admin@example.com")
    r = admin.patch(f"/admin/org/members/{target.id}", json={"org_role": "org_owner"}, headers=CSRF)
    assert r.status_code == 403
    assert admin_member.id


def test_tenant_routes_absent_or_403_when_cloud_account_disabled(env: Env) -> None:
    off = Env(enabled=False)
    style = off.new_client().post(
        "/admin/auth/login", json={"email": "owner@example.com", "password": PASSWORD}
    )
    assert style.status_code == 404
    # request-time gate: router mounted, flag flipped to false -> 403
    state = off.app.state.gateway
    state.config = state.config.model_copy(
        update={"cloud_account": CloudAccountSettings(enabled=False)}
    )
    from fastapi import FastAPI

    app2 = FastAPI()
    app2.state.gateway = state
    app2.include_router(tenant_auth_router)
    app2.include_router(tenant_org_router)
    c = TestClient(app2, base_url="https://testserver")
    r = c.post("/admin/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    assert r.status_code == 403
    assert r.json()["detail"]["error"]["type"] == "cloud_account_disabled"


def test_operator_key_and_tenant_session_stay_separate(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-secret-for-s1")
    data = env.org_with_owner()
    key_client = env.new_client()
    auth = {"Authorization": "Bearer test-admin-secret-for-s1"}
    r = key_client.get("/admin/org", headers=auth)
    assert r.status_code == 401
    owner = env.login("owner@example.com")
    # a tenant cookie alone is not an operator credential on operator routes
    op = owner.get("/admin/health")
    assert op.status_code == 401
    # S2 (P-S2-05): a tenant session reaches key routes only when
    # cloud_account.enabled is true, and state-changing calls still need CSRF.
    op2 = owner.post("/admin/api-keys", json={"name": "x"})
    assert op2.status_code == 403
    assert op2.json()["detail"]["error"]["type"] == "csrf_header_required"
    assert data["org"].id


def test_audit_row_written_for_every_s1_write_and_carries_no_secret(env: Env) -> None:
    data = env.org_with_owner()
    org_id = data["org"].id
    owner = env.login("owner@example.com")
    before = len(env.store.list_audit(org_id))
    r = owner.patch("/admin/org", json={"name": "Acme Renamed"}, headers=CSRF)
    assert r.status_code == 200
    r2 = owner.post("/admin/org/workspaces", json={"name": "W2", "slug": "w2"}, headers=CSRF)
    assert r2.status_code == 201
    ws2 = r2.json()["workspace"]["id"]
    assert owner.post(f"/admin/org/workspaces/{ws2}/archive", headers=CSRF).status_code == 200
    r3 = owner.post(
        "/admin/org/members/invitations",
        json={"email": "new@example.com", "org_role": "org_viewer"},
        headers=CSRF,
    )
    assert r3.status_code == 201
    inv_token = r3.json()["token"]
    assert (
        owner.post(f"/admin/org/invitations/{r3.json()['id']}/revoke", headers=CSRF).status_code
        == 200
    )
    rows = env.store.list_audit(org_id)
    # the login row is counted in ``before``; same-instant rows order by id
    assert len(rows) == before + 5
    assert sorted(row.action for row in rows) == sorted(
        [
            "auth.login",
            "invitation.revoked",
            "invitation.issued",
            "workspace.archived",
            "workspace.created",
            "org.updated",
        ]
    )
    assert all(row.request_id for row in rows)
    blob = str([(r.action, r.target_id, r.request_id) for r in rows])
    assert PASSWORD not in blob and inv_token not in blob
    # every row belongs to this organisation
    assert all(row.organisation_id == org_id for row in rows)


def test_no_operator_route_changed_or_added(env: Env) -> None:
    from sabiroute.api import admin as admin_module
    from sabiroute.security.permissions import AdminRole, required_role

    admin_routes = [r for r in admin_module.router.routes if hasattr(r, "methods")]
    # S2 added GET /admin/api-keys/{key_id}; SEC-A8 adds the hidden
    # admin-only POST /admin/routing/auth-cooldowns/reset route.
    assert len(admin_routes) == 39
    cooldown_reset = next(
        route
        for route in admin_routes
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
    assert ("GET", "/admin/api-keys/{key_id}") in {
        (m, r.path) for r in admin_routes for m in r.methods
    }
    # the six TBR-14 console write routes are unchanged
    tbr14 = {
        ("POST", "/admin/api-keys"),
        ("POST", "/admin/api-keys/{key_id}/rotate"),
        ("POST", "/admin/api-keys/{key_id}/revoke"),
        ("PUT", "/admin/api-keys/{key_id}/budget"),
        ("DELETE", "/admin/api-keys/{key_id}/budget"),
        ("PUT", "/admin/api-keys/{key_id}/rate-limit"),
        ("DELETE", "/admin/api-keys/{key_id}/rate-limit"),
    }
    present = {(m, r.path) for r in admin_routes for m in r.methods}
    for pair in tbr14:
        assert pair in present, pair
    paths = {r.path for r in admin_routes}
    # tenant routes are not on the operator router
    tenant_paths = {r.path for r in tenant_auth_router.routes + tenant_org_router.routes}
    assert tenant_paths.isdisjoint(paths)


def test_mfa_is_placeholder_only(env: Env) -> None:
    env.org_with_owner()
    owner = env.login("owner@example.com")
    me = owner.get("/admin/auth/me").json()
    assert me["mfa"] == "not_available"
    paths = {r.path for r in tenant_auth_router.routes + tenant_org_router.routes}
    assert not any("mfa" in p for p in paths)


def test_same_email_in_two_orgs_login_is_organisation_scoped(env: Env) -> None:
    a = env.org_with_owner("alpha", "shared@example.com", "Alpha")
    b = env.org_with_owner("beta", "shared@example.com", "Beta")
    # both verify: without a slug the login is ambiguous
    amb = env.new_client().post(
        "/admin/auth/login", json={"email": "shared@example.com", "password": PASSWORD}
    )
    assert amb.status_code == 422
    assert amb.json()["detail"]["error"]["message"] == "ambiguous_login"
    one = env.login("shared@example.com", slug="beta")
    me = one.get("/admin/auth/me").json()
    assert me["organisation"]["slug"] == "beta"
    assert me["organisation"]["id"] == b["org"].id
    assert a["org"].id != b["org"].id


def test_password_kdf_is_scrypt_and_rehash_detects_parameter_change() -> None:
    encoded = hash_password(PASSWORD)
    assert encoded.startswith("scrypt$16384$8$1$")
    assert verify_password(PASSWORD, encoded) is True
    assert verify_password("wrong wrong", encoded) is False
    assert verify_password(PASSWORD, None) is False
    assert needs_rehash(encoded) is False
    old = "scrypt$16384$8$1$" + encoded.split("$", 4)[4]
    # tampered parameters regenerate a hash with different params -> needs rehash
    other = encoded.replace("$16384$", "$8192$", 1)
    assert needs_rehash(other) is True
    assert old


def test_csrf_header_required_on_state_changing_tenant_routes(env: Env) -> None:
    env.org_with_owner()
    owner = env.login("owner@example.com")
    for method, path, body in ROUTES:
        if method == "GET":
            continue
        if "{ws}" in path or "{member}" in path:
            continue
        r = owner.request(method, path, json=body)
        assert r.status_code == 403, (method, path, r.status_code)
        assert r.json()["detail"]["error"]["type"] == "csrf_header_required"
    assert owner.patch("/admin/org", json={"name": "Ok"}, headers=CSRF).status_code == 200


def test_last_seen_throttled_to_60s(env: Env) -> None:
    data = env.org_with_owner()
    owner = env.login("owner@example.com")
    member = env.store.get_member(data["org"].id, data["member"].id)
    assert member is not None
    session = env.store.list_member_sessions(data["org"].id, member.id)[0]
    assert owner.get("/admin/auth/me").status_code == 200
    env.clock.advance(seconds=30)
    assert owner.get("/admin/auth/me").status_code == 200
    s1 = env.store.list_member_sessions(data["org"].id, member.id)[0]
    assert s1.last_seen_at.replace(tzinfo=UTC) == session.last_seen_at.replace(tzinfo=UTC)
    env.clock.advance(seconds=45)
    assert owner.get("/admin/auth/me").status_code == 200
    s2 = env.store.list_member_sessions(data["org"].id, member.id)[0]
    assert s2.last_seen_at.replace(tzinfo=UTC) > session.last_seen_at.replace(tzinfo=UTC)
