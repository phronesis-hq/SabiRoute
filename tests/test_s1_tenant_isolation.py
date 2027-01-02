"""S1 (WP-02, Phase 58) — tenant isolation and session race tests.

Accepted scope: ``docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md`` §7. Two
organisations exist in every test; ids from the other organisation must return
404 with the same body as an unknown id, never 403 and never a hint.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, with_deferred_features
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from sabiroute.api.tenant_admin import CSRF_HEADER
from sabiroute.config.models import CloudAccountSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.store import ensure_schema
from sabiroute.security.tenancy_store import SqlTenancyStore
from sabiroute.security.tenant_auth import hash_password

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
    def __init__(self) -> None:
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        ensure_schema(self.engine, groups="full")
        self.store = SqlTenancyStore(self.engine)
        self.clock = Clock()
        config = with_deferred_features(
            make_config().model_copy(
                update={"cloud_account": CloudAccountSettings(enabled=True)}
            ),
            tenant=True,
        )
        state = build_gateway_state(
            config=config, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
        )
        state.tenancy_store = self.store  # type: ignore[attr-defined]
        self.app = create_app(state=state)
        self.app.state.tenant_clock = self.clock

    def new_client(self) -> TestClient:
        return TestClient(self.app, base_url="https://testserver")

    def org_with_owner(self, slug: str, email: str, name: str) -> dict[str, Any]:
        org, ws = self.store.create_organisation(name, slug, now=self.clock.now)
        member = self.store.create_member(org.id, email, now=self.clock.now)
        self.store.set_member_password(org.id, member.id, hash_password(PASSWORD))
        self.store.update_member_status(org.id, member.id, "active")
        self.store.grant_role(org.id, member.id, "org_owner", now=self.clock.now)
        return {"org": org, "ws": ws, "member": member}

    def login(self, email: str, slug: str) -> TestClient:
        client = self.new_client()
        r = client.post(
            "/admin/auth/login",
            json={"email": email, "password": PASSWORD, "organisation_slug": slug},
        )
        assert r.status_code == 200, r.text
        return client


@pytest.fixture()
def env() -> Env:
    return Env()


def test_cross_tenant_member_workspace_session_audit_ids_return_404(env: Env) -> None:
    a = env.org_with_owner("alpha", "a@example.com", "Alpha")
    b = env.org_with_owner("beta", "b@example.com", "Beta")
    beta_ws = env.store.create_workspace(b["org"].id, "Beta WS", "beta-ws", now=env.clock.now)
    beta_member = env.store.create_member(b["org"].id, "beta2@example.com", now=env.clock.now)
    env.store.set_member_password(b["org"].id, beta_member.id, hash_password(PASSWORD))
    env.store.update_member_status(b["org"].id, beta_member.id, "active")
    env.store.grant_role(b["org"].id, beta_member.id, "org_viewer", now=env.clock.now)
    beta_client = env.login("beta2@example.com", "beta")
    beta_session_id = beta_client.get("/admin/auth/sessions").json()[0]["id"]
    beta_audit = env.store.write_audit(b["org"].id, "org.updated", actor_member_id=b["member"].id)

    alpha = env.login("a@example.com", "alpha")
    # member id from beta
    assert (
        alpha.patch(
            f"/admin/org/members/{beta_member.id}", json={"status": "disabled"}, headers=CSRF
        ).status_code
        == 404
    )
    assert alpha.delete(f"/admin/org/members/{beta_member.id}", headers=CSRF).status_code == 404
    # workspace id from beta
    assert alpha.get(f"/admin/org/workspaces/{beta_ws.id}").status_code == 404
    assert (
        alpha.patch(
            f"/admin/org/workspaces/{beta_ws.id}", json={"name": "Hijack"}, headers=CSRF
        ).status_code
        == 404
    )
    assert (
        alpha.post(f"/admin/org/workspaces/{beta_ws.id}/archive", headers=CSRF).status_code == 404
    )
    assert alpha.get(f"/admin/workspaces/{beta_ws.id}/members").status_code == 404
    assert (
        alpha.put(
            f"/admin/workspaces/{beta_ws.id}/members/{beta_member.id}",
            json={"role": "workspace_viewer"},
            headers=CSRF,
        ).status_code
        == 404
    )
    assert (
        alpha.delete(
            f"/admin/workspaces/{beta_ws.id}/members/{beta_member.id}", headers=CSRF
        ).status_code
        == 404
    )
    # session id from beta
    assert alpha.delete(f"/admin/auth/sessions/{beta_session_id}", headers=CSRF).status_code == 404
    # unknown ids return the same body as foreign ids
    foreign = alpha.get(f"/admin/org/workspaces/{beta_ws.id}")
    unknown = alpha.get("/admin/org/workspaces/00000000-0000-0000-0000-000000000000")
    assert foreign.status_code == unknown.status_code == 404
    assert foreign.json() == unknown.json()
    # audit rows never mix
    alpha_rows = env.store.list_audit(a["org"].id)
    assert all(row.organisation_id == a["org"].id for row in alpha_rows)
    assert beta_audit.id not in {row.id for row in alpha_rows}
    # beta's member is untouched
    still = env.store.get_member(b["org"].id, beta_member.id)
    assert still is not None and still.status == "active"


def test_session_from_org_a_cannot_read_org_b_lists(env: Env) -> None:
    a = env.org_with_owner("alpha", "a@example.com", "Alpha")
    b = env.org_with_owner("beta", "b@example.com", "Beta")
    alpha = env.login("a@example.com", "alpha")
    members = alpha.get("/admin/org/members").json()["items"]
    assert {m["email"] for m in members} == {"a@example.com"}
    workspaces = alpha.get("/admin/org/workspaces").json()["items"]
    assert {w["id"] for w in workspaces} == {a["ws"].id}
    assert b["ws"].id not in {w["id"] for w in workspaces}
    me = alpha.get("/admin/auth/me").json()
    assert me["organisation"]["id"] == a["org"].id
    assert me["organisation"]["id"] != b["org"].id


def test_two_orgs_audit_rows_never_mix(env: Env) -> None:
    a = env.org_with_owner("alpha", "a@example.com", "Alpha")
    b = env.org_with_owner("beta", "b@example.com", "Beta")
    alpha = env.login("a@example.com", "alpha")
    beta = env.login("b@example.com", "beta")
    assert alpha.patch("/admin/org", json={"name": "Alpha 2"}, headers=CSRF).status_code == 200
    assert beta.patch("/admin/org", json={"name": "Beta 2"}, headers=CSRF).status_code == 200
    a_rows = alpha.get("/admin/org/audit").json()["items"]
    b_rows = beta.get("/admin/org/audit").json()["items"]
    assert {r["action"] for r in a_rows} <= {"auth.login", "org.updated"}
    assert {r["action"] for r in b_rows} <= {"auth.login", "org.updated"}
    a_ids = {r["id"] for r in a_rows}
    b_ids = {r["id"] for r in b_rows}
    assert a_ids.isdisjoint(b_ids)
    assert len(a_rows) == 2 and len(b_rows) == 2
    # the org.updated row of alpha names alpha's organisation
    assert all(r["actor_member_id"] == a["member"].id for r in a_rows)
    assert all(r["actor_member_id"] == b["member"].id for r in b_rows)


def test_invitation_cannot_join_another_orgs_workspace(env: Env) -> None:
    a = env.org_with_owner("alpha", "a@example.com", "Alpha")
    b = env.org_with_owner("beta", "b@example.com", "Beta")
    alpha = env.login("a@example.com", "alpha")
    r = alpha.post(
        "/admin/org/members/invitations",
        json={"email": "new@example.com", "org_role": "org_viewer", "workspace_ids": [b["ws"].id]},
        headers=CSRF,
    )
    assert r.status_code == 422
    assert r.json()["detail"]["error"]["message"] == "workspace_not_in_organisation"
    # nothing was created in either organisation
    assert env.store.get_member_by_email(a["org"].id, "new@example.com") is None
    assert env.store.get_member_by_email(b["org"].id, "new@example.com") is None


def test_revoked_session_cannot_be_resurrected_by_concurrent_touch(env: Env) -> None:
    a = env.org_with_owner("alpha", "a@example.com", "Alpha")
    client = env.login("a@example.com", "alpha")
    member = env.store.get_member(a["org"].id, a["member"].id)
    assert member is not None
    session = env.store.list_member_sessions(a["org"].id, member.id)[0]
    env.clock.advance(minutes=5)
    assert env.store.revoke_session(a["org"].id, member.id, session.id, now=env.clock.now) is True
    env.clock.advance(minutes=5)
    # a touch after revocation must not refresh or revive the row
    assert env.store.touch_session(session.id, now=env.clock.now) is False
    after = env.store.get_session_by_token_hash(session.token_hash or "")
    assert after is not None and after.revoked_at is not None
    assert after.last_seen_at.replace(tzinfo=UTC) == session.last_seen_at.replace(tzinfo=UTC)
    assert client.get("/admin/auth/me").status_code == 401
