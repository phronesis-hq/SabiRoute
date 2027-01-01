"""S3 (WP-04, Phase 82) — workspace budgets and the single evaluation order.

Accepted scope: docs/planning/S3_WORKSPACE_BUDGETS_SCOPE_SPEC.md.
"""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from conftest import StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

from sabiroute.api.tenant_admin import CSRF_HEADER
from sabiroute.config.models import (
    CloudAccountSettings,
    DeferredFeaturesSettings,
    SabiRouteConfig,
    WebhookEndpointConfig,
    WebhooksConfig,
)
from sabiroute.config.validation import validate_config
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.webhooks import WebhookDispatcher
from sabiroute.security.keys import ApiKeyBudget, ApiKeyRateLimit, issue_api_key
from sabiroute.security.store import (
    _REQUEST_USAGE,
    REVERSE_SQL_0014,
    PostgresApiKeyStore,
    check_schema,
    ensure_schema,
)
from sabiroute.security.tenancy_store import SqlTenancyStore
from sabiroute.security.tenant_auth import hash_password
from sabiroute.security.workspace_budgets import (
    BudgetValidationError,
    WorkspaceBudgetRefusal,
    admission_order,
    evaluate_admission,
    period_bounds,
    usd_to_micro_usd,
    validate_budget_set,
    workspace_refusal_body,
)

PASSWORD = "correct horse battery"
CSRF = {CSRF_HEADER: "1"}
ADMIN_KEY = "test-admin-secret-for-s3"
NEVER = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("SABIROUTE_TEST_WEBHOOK_SECRET", "test")


def _priced_config() -> SabiRouteConfig:
    return validate_config(
        SabiRouteConfig.from_mapping(
            {
                "model_list": [
                    {
                        "model_name": "primary",
                        "capabilities": {"chat": True, "streaming": True},
                        "litellm_params": {
                            "model": "openai/gpt-4o-mini",
                            "api_key": "os.environ/OPENAI_API_KEY",
                        },
                        "input_cost_per_million_tokens": Decimal("1000"),
                        "output_cost_per_million_tokens": Decimal("1000"),
                    }
                ]
            }
        ),
        allow_test_credentials=True,
    )


class Env:
    """Real app + SQL key store + tenancy store on one SQLite engine."""

    def __init__(self, *, enabled: bool = True) -> None:
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        ensure_schema(self.engine, groups="full")
        self.tenancy = SqlTenancyStore(self.engine)
        self.clock_now = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
        self.key_store = PostgresApiKeyStore("sqlite://", engine=self.engine)
        cfg = make_config().model_copy(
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
        self.config = cfg
        self.state = build_gateway_state(
            config=cfg, client=StubLiteLLMClient(), key_store=self.key_store
        )
        self.state.tenancy_store = self.tenancy  # type: ignore[attr-defined]
        self.app = create_app(state=self.state)
        self.clock_now = self.clock_now

        def _clock() -> datetime:
            return self.clock_now

        self.app.state.tenant_clock = _clock
        self.client = TestClient(self.app, base_url="https://testserver")

    def owner(self, slug: str = "acme") -> dict[str, Any]:
        org, ws = self.tenancy.create_organisation("Acme", slug, now=self.clock_now)
        member = self.tenancy.create_member(org.id, f"owner@{slug}.example", now=self.clock_now)
        self.tenancy.set_member_password(org.id, member.id, hash_password(PASSWORD))
        self.tenancy.update_member_status(org.id, member.id, "active")
        self.tenancy.grant_role(org.id, member.id, "org_owner", now=self.clock_now)
        return {"org": org, "ws": ws, "member": member}

    def member(self, org_id: str, email: str, role: str, ws_id: str | None) -> Any:
        member = self.tenancy.create_member(org_id, email, now=self.clock_now)
        self.tenancy.set_member_password(org_id, member.id, hash_password(PASSWORD))
        self.tenancy.update_member_status(org_id, member.id, "active")
        self.tenancy.grant_role(org_id, member.id, role, scope_id=ws_id, now=self.clock_now)
        return member

    def login(self, email: str) -> TestClient:
        client = TestClient(self.app, base_url="https://testserver")
        r = client.post("/admin/auth/login", json={"email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        return client


# ---------------------------------------------------------------------------
# Pure policy
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("items", "ok"),
    [
        ([{"interval": "daily", "limit_micro_usd": 5}, {"interval": "monthly", "limit_micro_usd": 4}], False),  # noqa: E501
        ([{"interval": "daily", "limit_micro_usd": 5}, {"interval": "monthly", "limit_micro_usd": 5}], True),  # noqa: E501
        ([{"interval": "weekly", "limit_micro_usd": 10}, {"interval": "lifetime", "limit_micro_usd": 9}], False),  # noqa: E501
        ([{"interval": "monthly", "limit_micro_usd": 100}], True),
        (
            [
                {"interval": "daily", "limit_micro_usd": 1},
                {"interval": "weekly", "limit_micro_usd": 2},
                {"interval": "monthly", "limit_micro_usd": 3},
                {"interval": "lifetime", "limit_micro_usd": 4},
            ],
            True,
        ),
        ([{"interval": "daily", "limit_micro_usd": 1}, {"interval": "daily", "limit_micro_usd": 2}], False),  # noqa: E501
        ([{"interval": "daily", "limit_micro_usd": 0}], False),
        ([{"interval": "daily", "limit_micro_usd": -1}], False),
        ([{"interval": "daily", "limit_micro_usd": 1.5}], False),
        ([{"interval": "daily", "limit_micro_usd": "5"}], False),
        ([{"interval": "yearly", "limit_micro_usd": 5}], False),
        ([{"interval": "daily", "limit_micro_usd": True}], False),
        ([{"interval": "daily"}], False),
        ([], True),
    ],
)
def test_interval_ordering_validation_table(items: Any, ok: bool) -> None:
    if ok:
        validate_budget_set(items)
    else:
        with pytest.raises(BudgetValidationError):
            validate_budget_set(items)


def test_period_bounds_utc() -> None:
    now = datetime(2026, 12, 23, 15, 30, tzinfo=UTC)  # Wednesday
    assert period_bounds("daily", now) == (
        datetime(2026, 12, 23, tzinfo=UTC),
        datetime(2026, 12, 24, tzinfo=UTC),
    )
    assert period_bounds("weekly", now) == (
        datetime(2026, 12, 21, tzinfo=UTC),
        datetime(2026, 12, 28, tzinfo=UTC),
    )
    assert period_bounds("monthly", now) == (
        datetime(2026, 12, 1, tzinfo=UTC),
        datetime(2027, 1, 1, tzinfo=UTC),
    )
    start, end = period_bounds("lifetime", now)
    assert start == datetime(1970, 1, 1, tzinfo=UTC) and end is None


def test_admission_order_is_single_source() -> None:
    assert admission_order(cloud_account_enabled=False, workspace_id="ws") == (
        "rate_limit",
        "routing",
        "key_budget",
    )
    assert admission_order(cloud_account_enabled=True, workspace_id=None) == (
        "rate_limit",
        "routing",
        "key_budget",
    )
    assert admission_order(cloud_account_enabled=True, workspace_id="ws") == (
        "workspace_budget",
        "key_budget",
        "rate_limit",
        "routing",
    )


def test_evaluate_admission_first_refusal_and_order() -> None:
    calls: list[str] = []

    def gate(name: str, refuse: bool = False) -> Any:
        async def _g() -> Any:
            calls.append(name)
            return f"refused:{name}" if refuse else None

        return _g

    order = admission_order(cloud_account_enabled=True, workspace_id="ws")
    result = asyncio.run(evaluate_admission(order, {"routing": gate("routing"), "rate_limit": gate("rate_limit"), "key_budget": gate("key_budget"), "workspace_budget": gate("workspace_budget")}))  # noqa: E501
    assert result is None
    assert calls == ["workspace_budget", "key_budget", "rate_limit", "routing"]
    calls.clear()
    result = asyncio.run(evaluate_admission(order, {"routing": gate("routing"), "rate_limit": gate("rate_limit"), "key_budget": gate("key_budget", refuse=True), "workspace_budget": gate("workspace_budget")}))  # noqa: E501
    assert result == "refused:key_budget"
    assert calls == ["workspace_budget", "key_budget"]
    calls.clear()
    result = asyncio.run(evaluate_admission(admission_order(cloud_account_enabled=False, workspace_id="ws"), {"routing": gate("routing", refuse=True), "rate_limit": gate("rate_limit"), "key_budget": gate("key_budget")}))  # noqa: E501
    assert result == "refused:routing"
    assert calls == ["rate_limit", "routing"]


def test_workspace_refusal_body_matches_golden_fixture() -> None:
    body = workspace_refusal_body(
        WorkspaceBudgetRefusal(interval="monthly", limit_micro_usd=500_000_000, spent_micro_usd=501_234_567)  # noqa: E501
    )
    assert body == {
        "detail": {
            "type": "budget_exceeded",
            "message": "Workspace monthly budget exceeded",
            "scope": "workspace",
            "interval": "monthly",
            "limit_micro_usd": 500_000_000,
            "spent_micro_usd": 501_234_567,
        }
    }
    assert usd_to_micro_usd(Decimal("0.000001")) == 1
    assert usd_to_micro_usd(None) is None


# ---------------------------------------------------------------------------
# Store + migration 0014
# ---------------------------------------------------------------------------


def _store_env() -> Env:
    env = Env(enabled=True)
    return env


def test_0014_upgrade_twice_check_schema_and_reverse_sql() -> None:
    engine = create_engine("sqlite://", poolclass=StaticPool)
    ensure_schema(engine, groups="full")
    ensure_schema(engine, groups="full")
    check_schema(engine)
    names = set(inspect(engine).get_table_names())
    assert {
        "sabiroute_workspace_budgets",
        "sabiroute_workspace_settings",
        "sabiroute_workspace_budget_reservations",
    } <= names
    with engine.begin() as c:
        for stmt in REVERSE_SQL_0014:
            c.execute(text(stmt))
    names = set(inspect(engine).get_table_names())
    assert "sabiroute_workspace_budgets" not in names
    ensure_schema(engine, groups="full")
    check_schema(engine)
    assert "sabiroute_workspace_budgets" in set(inspect(engine).get_table_names())


def test_store_set_get_spend_reserve_reconcile_release() -> None:
    env = _store_env()
    org, ws = env.tenancy.create_organisation("Acme", "acme", now=NEVER)
    store = env.key_store
    store.set_workspace_budgets(ws.id, [("daily", 1_000), ("monthly", 2_000)], actor_member_id=None, now=NEVER)  # noqa: E501
    rows = store.get_workspace_budgets(ws.id)
    assert sorted(r["interval"] for r in rows) == ["daily", "monthly"]
    assert store.get_workspace_settings(ws.id)["include_byok_spend"] is False
    assert store.reserve_workspace_budget(ws.id, "r1", 600, NEVER) is None
    # 600 + 600 > 1000 -> refused naming daily (not yet over monthly)
    denial = store.reserve_workspace_budget(ws.id, "r2", 600, NEVER)
    assert denial == {"interval": "daily", "limit_micro_usd": 1000, "spent_micro_usd": 600}
    start, _ = period_bounds("daily", NEVER)
    assert store.get_workspace_budget_spend(ws.id, "daily", start) == 600
    store.reconcile_workspace_budget(ws.id, "r1", 150)
    assert store.get_workspace_budget_spend(ws.id, "daily", start) == 150
    assert store.reserve_workspace_budget(ws.id, "r2", 600, NEVER) is None
    store.release_workspace_budget(ws.id, "r2")
    assert store.get_workspace_budget_spend(ws.id, "daily", start) == 150
    # No budgets -> unlimited at that layer.
    org2, ws2 = env.tenancy.create_organisation("Other", "other", now=NEVER)
    assert store.reserve_workspace_budget(ws2.id, "rx", 10**12, NEVER) is None
    assert org.id and org2.id


def test_workspace_refusal_names_broadest_interval() -> None:
    env = _store_env()
    _, ws = env.tenancy.create_organisation("Acme", "acme", now=NEVER)
    store = env.key_store
    store.set_workspace_budgets(ws.id, [("daily", 150), ("monthly", 200)], actor_member_id=None, now=NEVER)  # noqa: E501
    assert store.reserve_workspace_budget(ws.id, "r1", 100, NEVER) is None
    denial = store.reserve_workspace_budget(ws.id, "r2", 110, NEVER)
    # daily: 100+110>150, monthly: 100+110>200 -> broadest (monthly) named.
    assert denial is not None and denial["interval"] == "monthly"
    assert denial["spent_micro_usd"] == 100


def test_race_two_concurrent_reservations_cannot_oversubscribe(tmp_path: Any) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'race.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    ensure_schema(engine, groups="full")
    tenancy = SqlTenancyStore(engine)
    _, ws = tenancy.create_organisation("Acme", "acme", now=NEVER)
    store = PostgresApiKeyStore("sqlite://", engine=engine)
    store.set_workspace_budgets(ws.id, [("daily", 1_000)], actor_member_id=None, now=NEVER)
    results: list[Any] = []
    barrier = threading.Barrier(2)

    def worker(rid: str) -> None:
        barrier.wait()
        try:
            results.append(store.reserve_workspace_budget(ws.id, rid, 600, NEVER))
        except Exception as exc:  # sqlite may raise "database is locked"; treat as errored, not admitted  # noqa: E501
            results.append({"error": type(exc).__name__})

    threads = [threading.Thread(target=worker, args=(f"r{i}",)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    admitted = [r for r in results if r is None]
    refused = [r for r in results if isinstance(r, dict) and "interval" in r]
    assert len(admitted) <= 1
    if len(admitted) == 1:
        assert len(refused) == 1


# ---------------------------------------------------------------------------
# Tenant routes
# ---------------------------------------------------------------------------


def test_flag_off_403_and_routes_absent() -> None:
    env = Env(enabled=False)
    paths = [
        ("GET", "/admin/workspaces/x/budgets"),
        ("PUT", "/admin/workspaces/x/budgets"),
        ("PATCH", "/admin/workspaces/x/settings"),
        ("GET", "/admin/workspaces/x/budgets/activity"),
    ]
    for method, path in paths:
        r = env.client.request(method, path, json={})
        assert r.status_code in (403, 404)
        if r.status_code == 403:
            assert r.json()["detail"]["error"]["type"] == "cloud_account_disabled"


def test_role_matrix_and_audit_and_cross_tenant() -> None:
    env = Env(enabled=True)
    o = env.owner()
    ws = o["ws"].id
    owner_client = env.login("owner@acme.example")
    put = owner_client.put(
        f"/admin/workspaces/{ws}/budgets",
        json={"budgets": [{"interval": "daily", "limit_micro_usd": 5}, {"interval": "monthly", "limit_micro_usd": 4}]},  # noqa: E501
        headers=CSRF,
    )
    assert put.status_code == 422
    assert put.json()["detail"]["error"]["type"] == "validation_error"
    ok = owner_client.put(
        f"/admin/workspaces/{ws}/budgets",
        json={"budgets": [{"interval": "daily", "limit_micro_usd": 5}, {"interval": "monthly", "limit_micro_usd": 9}]},  # noqa: E501
        headers=CSRF,
    )
    assert ok.status_code == 200, ok.text
    assert [b["interval"] for b in ok.json()["budgets"]] == ["monthly", "daily"]
    assert ok.json()["include_byok_spend"] is False

    # members / viewers / workspace_admin can read; only org roles can write.
    for role, can_write, can_activity in [
        ("org_admin", True, True),
        ("workspace_admin", False, True),
        ("workspace_member", False, False),
        ("workspace_viewer", False, False),
        ("org_viewer", False, False),
    ]:
        email = f"{role}@acme.example"
        env.member(o["org"].id, email, role, ws if role.startswith("workspace_") else None)
        c = env.login(email)
        assert c.get(f"/admin/workspaces/{ws}/budgets").status_code == 200, role
        w = c.put(f"/admin/workspaces/{ws}/budgets", json={"budgets": []}, headers=CSRF)
        assert (w.status_code == 200) == can_write, (role, w.text)
        a = c.get(f"/admin/workspaces/{ws}/budgets/activity")
        assert (a.status_code == 200) == can_activity, (role, a.text)
        assert w.status_code in (200, 403)

    # PATCH settings
    patched = owner_client.patch(
        f"/admin/workspaces/{ws}/settings", json={"include_byok_spend": True}, headers=CSRF
    )
    assert patched.status_code == 200 and patched.json() == {"include_byok_spend": True}
    bad = owner_client.patch(
        f"/admin/workspaces/{ws}/settings", json={"other": 1}, headers=CSRF
    )
    assert bad.status_code == 422

    # cross-tenant / unknown -> identical 404
    o2 = env.owner("beta")
    other_client = env.login("owner@beta.example")
    r_unknown = other_client.get("/admin/workspaces/does-not-exist/budgets")
    r_cross = other_client.get(f"/admin/workspaces/{ws}/budgets")
    # beta's owner is org_owner of beta; ws belongs to acme -> 404 either way.
    assert r_unknown.status_code == 404 and r_cross.status_code == 404
    assert r_unknown.json() == r_cross.json()
    r_cross_put = other_client.put(
        f"/admin/workspaces/{ws}/budgets", json={"budgets": []}, headers=CSRF
    )
    assert r_cross_put.status_code == 404
    assert o2["org"].id

    # audit rows: writes only
    rows = list(env.tenancy.list_audit(o["org"].id))
    actions = [row.action for row in rows]
    assert actions.count("workspace.budget_updated") >= 2
    assert actions.count("workspace.settings_updated") == 1
    assert "workspace.budget_updated" in actions


# ---------------------------------------------------------------------------
# Request path: consolidated order and flag-off legacy path
# ---------------------------------------------------------------------------


def _priced_env() -> tuple[Env, Any, str, str]:
    env = Env(enabled=True)
    # swap config for a priced deployment (make_config deployments are unpriced)
    env.config = env.config.model_copy(update={})
    o = env.owner()
    record, secret = issue_api_key(
        env.key_store,
        project_id=o["ws"].id,
        name="ws-key",
        organisation_id=o["org"].id,
        workspace_id=o["ws"].id,
    )
    return env, o, record.key_id, secret


def test_consolidated_workspace_refusal_403_golden_body() -> None:
    env = Env(enabled=True)
    cfg = _priced_config().model_copy(
        update={
            "cloud_account": CloudAccountSettings(enabled=True),
            "deferred_features": DeferredFeaturesSettings(
                tenant=True,
                billing=True,
                shared_inference=True,
                admin_extensions=True,
            ),
        }
    )
    env.config = cfg
    env.state = build_gateway_state(
        config=cfg, client=StubLiteLLMClient(), key_store=env.key_store
    )
    env.state.tenancy_store = env.tenancy  # type: ignore[attr-defined]
    env.app = create_app(state=env.state)
    env.app.state.tenant_clock = lambda: env.clock_now
    env.client = TestClient(env.app, base_url="https://testserver")
    o = env.owner()
    ws = o["ws"].id
    _, secret = issue_api_key(
        env.key_store,
        project_id=ws,
        name="ws-key",
        organisation_id=o["org"].id,
        workspace_id=ws,
    )
    env.key_store.set_workspace_budgets(
        ws, [("daily", 1), ("monthly", 2)], actor_member_id=None, now=env.clock_now
    )
    before = len(env.state.client.calls)
    r = env.client.post(
        "/v1/chat/completions",
        json={"model": "primary", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 5},
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert r.status_code == 403, r.text
    body = r.json()
    assert body["detail"]["type"] == "budget_exceeded"
    assert body["detail"]["scope"] == "workspace"
    assert body["detail"]["interval"] == "monthly"  # broadest exceeded
    assert body["detail"]["limit_micro_usd"] == 2
    assert isinstance(body["detail"]["spent_micro_usd"], int)
    assert body["detail"]["message"] == "Workspace monthly budget exceeded"
    assert len(env.state.client.calls) == before


def test_legacy_key_budget_refusal_unchanged_flag_off() -> None:
    env = Env(enabled=False)
    record, secret = issue_api_key(env.key_store, project_id="proj", name="legacy")
    from sabiroute.security.keys import ApiKeyBudget

    assert env.key_store.set_budget(record.key_id, ApiKeyBudget(daily_tokens=1))
    r = env.client.post(
        "/v1/chat/completions",
        json={"model": "primary", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 5},
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert r.status_code == 429
    assert r.json()["error"]["type"] == "budget_exceeded"
    assert r.json()["error"]["window"] == "daily"


# ---------------------------------------------------------------------------
# Consolidated path: order, release, webhook, output-cap requirement, activity
# ---------------------------------------------------------------------------


class _DeniedDecision:
    admitted = False
    retry_after_seconds = 5


class _DenyAllLimiter:
    async def admit(self, key: str, limit: Any) -> Any:
        del key, limit
        return _DeniedDecision()


def _consolidated_env(*, limiter: Any = None, webhooks: Any = None) -> tuple[Env, str, str, str, str]:  # noqa: E501
    env = Env(enabled=True)
    cfg = _priced_config().model_copy(
        update={
            "cloud_account": CloudAccountSettings(enabled=True),
            "deferred_features": DeferredFeaturesSettings(
                tenant=True,
                billing=True,
                shared_inference=True,
                admin_extensions=True,
            ),
        }
    )
    env.state = build_gateway_state(
        config=cfg,
        client=StubLiteLLMClient(),
        key_store=env.key_store,
        rate_limiter=limiter,
    )
    if webhooks is not None:
        env.state.webhooks = webhooks
    env.state.tenancy_store = env.tenancy  # type: ignore[attr-defined]
    env.app = create_app(state=env.state)
    env.app.state.tenant_clock = lambda: env.clock_now
    env.client = TestClient(env.app, base_url="https://testserver")
    o = env.owner()
    ws = o["ws"].id
    rec, secret = issue_api_key(
        env.key_store,
        project_id=ws,
        name="ws-key",
        organisation_id=o["org"].id,
        workspace_id=ws,
    )
    return env, ws, rec.key_id, secret, o["org"].id


def _v1(env: Env, secret: str, **extra: Any) -> Any:
    body: dict[str, Any] = {"model": "primary", "messages": [{"role": "user", "content": "hi"}]}
    body.update(extra)
    return env.client.post(
        "/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {secret}"}
    )


def test_consolidated_key_budget_refused_before_rate_limit() -> None:
    env, ws, key_id, secret, _org = _consolidated_env(limiter=_DenyAllLimiter())
    assert env.key_store.set_rate_limit(
        key_id, ApiKeyRateLimit(requests_per_minute=1, burst_capacity=1)
    )
    assert env.key_store.set_budget(key_id, ApiKeyBudget(daily_tokens=1))
    env.key_store.set_workspace_budgets(
        ws, [("daily", 10**12)], actor_member_id=None, now=env.clock_now
    )
    r = _v1(env, secret, max_tokens=5)
    assert r.status_code == 429, r.text
    assert r.json()["error"]["type"] == "budget_exceeded"
    assert r.json()["error"]["window"] == "daily"
    key_limit = env.key_store.get_rate_limit(key_id)
    assert key_limit is not None


def test_consolidated_workspace_reservation_released_after_routing_refusal() -> None:
    env, ws, key_id, secret, _org = _consolidated_env()
    env.key_store.set_workspace_budgets(
        ws, [("daily", 10**9)], actor_member_id=None, now=env.clock_now
    )
    for _ in range(3):
        env.state.health.mark_failure("primary")
    r = _v1(env, secret, max_tokens=5)
    assert r.status_code == 503, r.text
    assert r.json()["error"]["type"] == "no_healthy_deployment"
    start, _end = period_bounds("daily", env.clock_now)
    assert env.key_store.get_workspace_budget_spend(ws, "daily", start) == 0
    assert env.key_store.get_workspace_budget_spend(ws, "daily", start) == 0


def test_consolidated_workspace_exhaustion_emits_budget_exhausted_payload() -> None:
    cfg = WebhooksConfig(
        enabled=True,
        endpoints=(
            WebhookEndpointConfig(
                name="t",
                url="https://example.invalid/hook",
                secret_env="SABIROUTE_TEST_WEBHOOK_SECRET",
                events=("budget.exhausted",),
            ),
        ),
    )
    dispatcher = WebhookDispatcher(config=cfg)
    env, ws, key_id, secret, _org = _consolidated_env(webhooks=dispatcher)
    env.key_store.set_workspace_budgets(
        ws, [("daily", 1), ("monthly", 2)], actor_member_id=None, now=env.clock_now
    )
    r = _v1(env, secret, max_tokens=5)
    assert r.status_code == 403, r.text
    events = list(dispatcher._queue)  # type: ignore[attr-defined]
    assert len(events) == 1
    payload = events[0].payload if hasattr(events[0], "payload") else events[0]
    assert payload["event"] == "budget.exhausted"
    assert payload["scope"] == "workspace"
    assert payload["workspace_id"] == ws
    assert payload["key_id"] == key_id
    assert payload["window"] == "monthly"
    assert payload["limit_micro_usd"] == 2
    assert isinstance(payload["spent_micro_usd"], int)
    assert payload["request_id"]


def test_consolidated_workspace_budget_requires_positive_max_tokens() -> None:
    env, ws, key_id, secret, _org = _consolidated_env()
    env.key_store.set_workspace_budgets(
        ws, [("daily", 10**9)], actor_member_id=None, now=env.clock_now
    )
    r = _v1(env, secret)
    assert r.status_code == 400, r.text
    assert r.json()["error"]["type"] == "budget_output_cap_required"
    start, _end = period_bounds("daily", env.clock_now)
    assert env.key_store.get_workspace_budget_spend(ws, "daily", start) == 0
    # No workspace budget configured -> the request is admitted as before.
    env2, ws2, _k2, secret2, _o2 = _consolidated_env()
    ok = _v1(env2, secret2)
    assert ok.status_code == 200, ok.text
    assert ws2


def test_activity_route_content_and_scope() -> None:
    env, ws, key_id, secret, org_id = _consolidated_env()
    other_ws = env.tenancy.create_workspace(org_id, "Other", "other", now=env.clock_now)
    rec_other, _secret_other = issue_api_key(
        env.key_store,
        project_id=other_ws.id,
        name="other-key",
        organisation_id=org_id,
        workspace_id=other_ws.id,
    )
    now = env.clock_now
    base = {
        "project_id": "proj",
        "routing_decisions": [],
        "pre_routing_features": [],
        "cost_source": "unknown",
    }
    rows = [
        dict(base, request_id="req-current", key_id=key_id, created_at=now, failure_category="budget_exceeded"),  # noqa: E501
        dict(base, request_id="req-old", key_id=key_id, created_at=now - timedelta(days=45), failure_category="budget_exceeded"),  # noqa: E501
        dict(base, request_id="req-other-ws", key_id=rec_other.key_id, created_at=now, failure_category="budget_exceeded"),  # noqa: E501
        dict(base, request_id="req-other-cat", key_id=key_id, created_at=now, failure_category="rate_limited"),  # noqa: E501
    ]
    with env.engine.begin() as conn:
        for row in rows:
            conn.execute(_REQUEST_USAGE.insert().values(**row))
    owner = env.login("owner@acme.example")
    r = owner.get(f"/admin/workspaces/{ws}/budgets/activity")
    assert r.status_code == 200, r.text
    ids = [item["request_id"] for item in r.json()["items"]]
    assert ids == ["req-current"]
    assert secret
    for role, allowed in (("workspace_admin", True), ("workspace_member", False), ("workspace_viewer", False), ("org_viewer", False)):  # noqa: E501
        email = f"{role}@acme.example"
        env.member(org_id, email, role, ws if role.startswith("workspace_") else None)
        r2 = env.login(email).get(f"/admin/workspaces/{ws}/budgets/activity")
        assert (r2.status_code == 200) == allowed, (role, r2.status_code, r2.text)
