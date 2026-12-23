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
    assert state.key_store.set_rate_limit(key_id, ApiKeyRateLimit(requests_per_minute=1, burst_capacity=1))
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
