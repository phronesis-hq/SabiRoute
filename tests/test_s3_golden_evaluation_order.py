"""Golden evaluation-order characterization test (S3/WP-04).

Behavioral only: drives /v1/chat/completions through the real app against the
unmodified request path at commit 69ddbe5 (S3 code absent). No S3 helper is
imported. Pins the legacy order: rate limit -> routing -> key budget.
"""

from __future__ import annotations

from typing import Any

from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, provision_test_key
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.keys import ApiKeyBudget, ApiKeyRateLimit

MESSAGES = [{"role": "user", "content": "hi"}]


class _Denied:
    admitted = False
    retry_after_seconds = 5


class _DenyAllLimiter:
    async def admit(self, key: str, limit: Any) -> Any:
        del key, limit
        return _Denied()


def _client(stub: StubLiteLLMClient, *, limiter: Any = None) -> tuple[TestClient, Any, str]:
    store = InMemoryApiKeyStore()
    state = build_gateway_state(
        config=make_config(), client=stub, key_store=store, rate_limiter=limiter
    )
    key = provision_test_key(state)
    record = next(iter(store.records.values()))
    app = create_app(state=state)
    return TestClient(app, headers={"Authorization": f"Bearer {key}"}), state, record.key_id


def _post(client: TestClient, model: str = "primary") -> Any:
    return client.post(
        "/v1/chat/completions",
        json={"model": model, "messages": MESSAGES, "max_tokens": 5},
    )


def test_golden_key_budget_exceeded_with_healthy_deployment_is_429() -> None:
    stub = StubLiteLLMClient()
    client, state, key_id = _client(stub)
    assert state.key_store.set_budget(key_id, ApiKeyBudget(daily_tokens=1))
    r = _post(client)
    assert r.status_code == 429, r.text
    assert r.json()["error"]["type"] == "budget_exceeded"
    assert r.json()["error"]["window"] == "daily"
    assert stub.calls == []


def test_golden_budget_exceeded_and_no_healthy_deployment_is_routing_503() -> None:
    stub = StubLiteLLMClient()
    client, state, key_id = _client(stub)
    assert state.key_store.set_budget(key_id, ApiKeyBudget(daily_tokens=1))
    for _ in range(3):
        for name in ("primary", "secondary", "cloudy", "literal-key"):
            state.health.mark_failure(name)
    r = _post(client, "fast")
    assert r.status_code == 503, r.text
    assert r.json()["error"]["type"] == "no_healthy_deployment"
    assert stub.calls == []


def test_golden_budget_exceeded_and_rate_limited_is_rate_limit_429() -> None:
    stub = StubLiteLLMClient()
    client, state, key_id = _client(stub, limiter=_DenyAllLimiter())
    assert state.key_store.set_rate_limit(key_id, ApiKeyRateLimit(requests_per_minute=1, burst_capacity=1))  # noqa: E501
    assert state.key_store.set_budget(key_id, ApiKeyBudget(daily_tokens=1))
    r = _post(client)
    assert r.status_code == 429, r.text
    assert r.json()["error"]["type"] == "rate_limit_exceeded"
    assert "Retry-After" in r.headers
    assert stub.calls == []


def test_golden_within_budget_and_not_rate_limited_is_200() -> None:
    stub = StubLiteLLMClient()
    client, state, key_id = _client(stub)
    assert state.key_store.set_budget(key_id, ApiKeyBudget(daily_tokens=1_000_000))
    r = _post(client)
    assert r.status_code == 200, r.text
    assert len(stub.calls) == 1


# ---------------------------------------------------------------------------
# S4a (WP-05, P-S4A-17): wallet rows added to the golden order.
# Flag-off (default) behaviour above is unchanged; below, billing.enabled is
# on and the wallet gate sits after key budget, before rate limit and routing.
# ---------------------------------------------------------------------------


def _billing_golden_env(limiter: Any = None) -> tuple[TestClient, Any, str, str, str]:
    from test_s4a_entitlement_wiring import _DeniedDecision

    del _DeniedDecision
    from test_s3_workspace_budgets import Env

    from sabiroute.billing.ledger_store import WalletLedgerStore
    from sabiroute.config.models import BillingSettings, CloudAccountSettings

    env = Env(enabled=True)
    env.wallet_store = WalletLedgerStore(
        "sqlite://", engine=env.engine, clock=lambda: env.clock_now
    )
    from test_s3_workspace_budgets import _priced_config

    cfg = _priced_config().model_copy(
        update={
            "cloud_account": CloudAccountSettings(enabled=True),
            "billing": BillingSettings(enabled=True),
        }
    )
    env.state = build_gateway_state(
        config=cfg,
        client=StubLiteLLMClient(),
        key_store=env.key_store,
        rate_limiter=limiter,
        wallet_store=env.wallet_store,
    )
    env.state.tenancy_store = env.tenancy  # type: ignore[attr-defined]
    env.app = create_app(state=env.state)
    env.app.state.tenant_clock = lambda: env.clock_now
    env.client = TestClient(env.app, base_url="https://testserver")
    o = env.owner()
    org_id, ws = o["org"].id, o["ws"].id
    from sabiroute.security.keys import issue_api_key

    rec, secret = issue_api_key(
        env.key_store, project_id="p", name="k", organisation_id=org_id, workspace_id=ws
    )
    return env.client, env, org_id, ws, secret, rec.key_id


def test_golden_wallet_refused_before_rate_limit_and_routing() -> None:
    class _Deny:
        admitted = False
        retry_after_seconds = 5

    class _Limiter:
        async def admit(self, key: str, limit: Any) -> Any:
            return _Deny()

    client, env, org_id, ws, secret, key_id = _billing_golden_env(_Limiter())
    env.key_store.set_rate_limit(key_id, ApiKeyRateLimit(requests_per_minute=1, burst_capacity=1))
    for _ in range(3):
        env.state.health.mark_failure("primary")
    r = client.post(
        "/v1/chat/completions",
        json={"model": "primary", "messages": MESSAGES, "max_tokens": 5},
        headers={"Authorization": f"Bearer {secret}"},
    )
    # Wallet (0 balance) beats routing (unhealthy) and rate limit.
    assert r.status_code == 402, r.text
    assert r.json()["detail"]["type"] == "wallet_insufficient_funds"


def test_golden_wallet_after_key_budget_and_before_routing() -> None:
    client, env, org_id, ws, secret, key_id = _billing_golden_env()
    from decimal import Decimal

    env.key_store.set_budget(key_id, ApiKeyBudget(daily_tokens=1, daily_cost_usd=Decimal("0.000001")))  # noqa: E501
    # Fund the wallet so the wallet gate would admit; key budget must still refuse first.
    env.wallet_store.append_entry(org_id, kind="grant", amount_micro_usd=10**12, idempotency_key="g", now=env.clock_now)  # noqa: E501
    r = client.post(
        "/v1/chat/completions",
        json={"model": "primary", "messages": MESSAGES, "max_tokens": 5},
        headers={"Authorization": f"Bearer {secret}"},
    )
    # Key budget beats wallet (429, not 402).
    assert r.status_code == 429 and r.json()["error"]["type"] == "budget_exceeded"
