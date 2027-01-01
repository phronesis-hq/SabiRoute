"""S4a (WP-05, Phase 84) — wallet entitlement wiring, routes and isolation."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text
from test_s3_workspace_budgets import CSRF, Env, _priced_config, _v1

from sabiroute.billing.ledger_store import WalletLedgerStore
from sabiroute.config.models import (
    BillingSettings,
    CloudAccountSettings,
    DeferredFeaturesSettings,
)
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.keys import issue_api_key
from sabiroute.security.workspace_budgets import admission_order


class _DeniedDecision:
    admitted = False
    retry_after_seconds = 5


class _DenyAllLimiter:
    async def admit(self, key: str, limit: Any) -> Any:
        del key, limit
        return _DeniedDecision()


def _env(*, billing: bool = True, limiter: Any = None, cloud: bool = True) -> Env:
    env = Env(enabled=cloud)
    cfg = _priced_config().model_copy(
        update={
            "cloud_account": CloudAccountSettings(enabled=cloud),
            "billing": BillingSettings(enabled=billing),
            "deferred_features": DeferredFeaturesSettings(
                tenant=True,
                billing=billing,
                shared_inference=True,
                admin_extensions=True,
            ),
        }
    )
    env.wallet_store = WalletLedgerStore(
        "sqlite://", engine=env.engine, clock=lambda: env.clock_now
    )
    env.state = build_gateway_state(
        config=cfg,
        client=env.state.client,
        key_store=env.key_store,
        rate_limiter=limiter,
        wallet_store=env.wallet_store,
    )
    env.state.tenancy_store = env.tenancy  # type: ignore[attr-defined]
    env.app = create_app(state=env.state)
    env.app.state.tenant_clock = lambda: env.clock_now
    env.client = TestClient(env.app, base_url="https://testserver")
    return env


def _tenant_key(env: Env, ws: str, org_id: str, project: str | None = None) -> tuple[str, str]:
    rec, secret = issue_api_key(
        env.key_store,
        project_id=project or ws,
        name="ws-key",
        organisation_id=org_id,
        workspace_id=ws,
    )
    return rec.key_id, secret


def _og(env: Env, slug: str = "acme") -> tuple[str, str]:
    o = env.owner(slug)
    return o["org"].id, o["ws"].id


def test_admission_order_includes_wallet_only_when_enabled() -> None:
    assert admission_order(cloud_account_enabled=True, workspace_id="ws", wallet_enabled=True) == (
        "workspace_budget",
        "key_budget",
        "wallet",
        "rate_limit",
        "routing",
    )
    assert admission_order(cloud_account_enabled=True, workspace_id="ws") == (
        "workspace_budget",
        "key_budget",
        "rate_limit",
        "routing",
    )
    assert admission_order(cloud_account_enabled=False, workspace_id="ws", wallet_enabled=True) == (
        "rate_limit",
        "routing",
        "key_budget",
    )


def test_wallet_insufficient_402_body_and_no_hold() -> None:
    env = _env()
    org, ws = _og(env)
    _key_id, secret = _tenant_key(env, ws, org)
    r = _v1(env, secret, max_tokens=5)
    assert r.status_code == 402, r.text
    body = r.json()["detail"]
    assert body["type"] == "wallet_insufficient_funds" and body["scope"] == "wallet"
    assert body["balance_micro_usd"] == 0 and body["required_micro_usd"] > 0
    with env.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM sabiroute_wallet_reservations")).scalar_one() == 0  # noqa: E501


def test_budgets_still_first_and_wallet_never_bypasses() -> None:
    env = _env()
    org, ws = _og(env)
    _key_id, secret = _tenant_key(env, ws, org)
    env.wallet_store.append_entry(
        org, kind="grant", amount_micro_usd=10**12, idempotency_key="g", now=env.clock_now
    )
    env.key_store.set_workspace_budgets(
        ws, [("daily", 1)], actor_member_id=None, now=env.clock_now
    )
    r = _v1(env, secret, max_tokens=5)
    assert r.status_code == 403 and r.json()["detail"]["type"] == "budget_exceeded"
    assert env.wallet_store.balance(org) == 10**12


def test_wallet_hold_released_after_routing_refusal() -> None:
    env = _env()
    org, ws = _og(env)
    _key_id, secret = _tenant_key(env, ws, org)
    env.wallet_store.append_entry(
        org, kind="grant", amount_micro_usd=10**9, idempotency_key="g", now=env.clock_now
    )
    for _ in range(3):
        env.state.health.mark_failure("primary")
    r = _v1(env, secret, max_tokens=5)
    assert r.status_code == 503 and r.json()["error"]["type"] == "no_healthy_deployment"
    with env.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM sabiroute_wallet_reservations")).scalar_one() == 0  # noqa: E501


def test_spend_row_written_from_cost_provenance_after_settlement() -> None:
    env = _env()
    org, ws = _og(env)
    _key_id, secret = _tenant_key(env, ws, org)
    env.wallet_store.append_entry(
        org, kind="grant", amount_micro_usd=10**9, idempotency_key="g", now=env.clock_now
    )
    r = _v1(env, secret, max_tokens=5)
    assert r.status_code == 200, r.text
    items, _ = env.wallet_store.list_entries(org)
    spends = [i for i in items if i["kind"] == "spend"]
    assert len(spends) == 1 and spends[0]["signed_amount_micro_usd"] < 0
    with env.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM sabiroute_wallet_reservations")).scalar_one() == 0  # noqa: E501
    assert env.wallet_store.balance(org) == 10**9 + spends[0]["signed_amount_micro_usd"]


def test_unknown_cost_never_zero() -> None:
    env = _env()
    org = _og(env)[0]
    env.wallet_store.append_entry(
        org, kind="grant", amount_micro_usd=1_000, idempotency_key="g", now=env.clock_now
    )
    assert env.wallet_store.reserve_wallet(org, "req-u", 100, env.clock_now) is None
    assert env.wallet_store.settle_wallet_spend(org, "req-u", None) is None
    items, _ = env.wallet_store.list_entries(org)
    assert all(i["kind"] != "spend" for i in items)
    assert env.wallet_store.balance(org) == 1_000
    # Once provenance is known the spend is written exactly once.
    first = env.wallet_store.settle_wallet_spend(org, "req-u", 250)
    second = env.wallet_store.settle_wallet_spend(org, "req-u", 250)
    assert first is not None and second is not None and first["entry_id"] == second["entry_id"]
    assert env.wallet_store.balance(org) == 750


def test_flag_off_routes_absent_and_request_path_unchanged() -> None:
    env = _env(billing=False)
    org, ws = _og(env)
    _key_id, secret = _tenant_key(env, ws, org)
    owner = env.login("owner@acme.example")
    for method, path in (
        ("GET", "/admin/org/wallet"),
        ("GET", "/admin/org/wallet/ledger"),
        ("GET", "/admin/org/wallet/invoices"),
        ("POST", "/admin/org/wallet/checkout-intents"),
        ("POST", "/admin/org/wallet/adjustments"),
    ):
        r = owner.request(method, path, json={})
        assert r.status_code in (403, 404), (path, r.status_code)
    r = env.client.post("/admin/billing/paystack/webhook", content=b"{}")
    assert r.status_code in (403, 404)
    ok = _v1(env, secret, max_tokens=5)
    assert ok.status_code == 200, ok.text
    with env.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM sabiroute_wallet_ledger")).scalar_one() == 0


def test_role_matrix_and_capabilities() -> None:
    env = _env()
    org, ws = _og(env)
    owner = env.login("owner@acme.example")
    assert owner.get("/admin/org/wallet").status_code == 200
    assert owner.post(
        "/admin/org/wallet/adjustments",
        json={"amount_micro_usd": 100_000, "reason": "credit", "idempotency_key": "adj-1"},
        headers=CSRF,
    ).status_code in (200, 201)
    for role, can_read, can_manage in (
        ("org_admin", True, False),
        ("org_viewer", True, False),
        ("workspace_admin", False, False),
        ("workspace_member", False, False),
        ("workspace_viewer", False, False),
    ):
        email = f"{role}@acme.example"
        env.member(org, email, role, ws if role.startswith("workspace_") else None)
        c = env.login(email)
        assert (c.get("/admin/org/wallet").status_code == 200) == can_read, role
        w = c.post(
            "/admin/org/wallet/adjustments",
            json={"amount_micro_usd": 100_000, "reason": "x", "idempotency_key": f"k-{role}"},
            headers=CSRF,
        )
        assert (w.status_code in (200, 201)) == can_manage, (role, w.status_code, w.text)
    # operator credential never opens tenant wallet routes
    op = env.client.get("/admin/org/wallet", headers={"X-Admin-Key": "test-admin-secret-for-s3"})
    assert op.status_code in (401, 403)


def test_tenant_isolation_cross_org_reference_404_identical() -> None:
    env = _env()
    org_a, ws_a = _og(env, "acme")
    org_b, _ws_b = _og(env, "beta")
    env.wallet_store.append_entry(
        org_a, kind="grant", amount_micro_usd=1_000, idempotency_key="g", reference="sbr-abc", now=env.clock_now  # noqa: E501
    )
    env.wallet_store.append_entry(
        org_b, kind="grant", amount_micro_usd=2_000, idempotency_key="g2", reference="sbr-def", now=env.clock_now  # noqa: E501
    )
    client_a = env.login("owner@acme.example")
    ledger_a = client_a.get("/admin/org/wallet/ledger").json()["items"]
    refs_a = {i["reference"] for i in ledger_a}
    assert refs_a == {"sbr-abc"}
    assert client_a.get("/admin/org/wallet").json()["balance_micro_usd"] == 1_000
    assert client_a.get("/admin/org/wallet/ledger?reference=sbr-def").json()["items"] == []
    unknown = client_a.get("/admin/org/wallet/checkout-intents/sbr-nope")
    assert unknown.status_code == 404
    other = client_a.get("/admin/org/wallet/checkout-intents/sbr-def")
    assert other.status_code == 404 and other.json() == unknown.json()


def test_activity_and_audit_rows_writes_only() -> None:
    env = _env()
    org, ws = _og(env)
    owner = env.login("owner@acme.example")
    before = [r.action for r in env.tenancy.list_audit(org)]
    owner.get("/admin/org/wallet")
    owner.get("/admin/org/wallet/ledger")
    owner.get("/admin/org/wallet/invoices")
    assert [r.action for r in env.tenancy.list_audit(org)] == before
    owner.post(
        "/admin/org/wallet/adjustments",
        json={"amount_micro_usd": 100_000, "reason": "credit", "idempotency_key": "adj-1"},
        headers=CSRF,
    )
    after = [r.action for r in env.tenancy.list_audit(org)]
    assert after.count("wallet.adjustment_recorded") == 1
    assert sorted(after) == sorted([*before, "wallet.adjustment_recorded"])
    assert ws
