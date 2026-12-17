"""QA-04 drill: a live provider failure is categorised and durably recorded.

The Phase 07 trackers (``UsageTracker``, ``ErrorTracker``) are process-local
by decision (``docs/phase07-tracker-persistence-decision.md``). The durable
record of the same facts is the request-usage ledger, so this drill drives a
real failure through the gateway and asserts the category reaches that
ledger rather than only the in-memory counter.
"""

from __future__ import annotations

from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

MESSAGES = [{"role": "user", "content": "hello"}]


def test_provider_failure_category_reaches_the_durable_ledger(monkeypatch):
    stub = StubLiteLLMClient(failures={"primary": 1}, failure_status=500)
    store = InMemoryApiKeyStore()
    state = build_gateway_state(config=make_config(), client=stub, key_store=store)
    client_key = provision_test_key(state)
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-secret-qa04-drill")

    with TestClient(create_app(state=state)) as client:
        response = client.post(
            "/v1/chat/completions",
            json={"model": "fast", "messages": MESSAGES},
            headers={"Authorization": f"Bearer {client_key}"},
        )

    assert response.status_code == 200
    # The in-memory counter saw the failure...
    assert state.errors.counts() == {"server": 1}
    # ...and so did the durable ledger, which survives a restart.
    events = list(store.usage_events.values())
    assert len(events) == 1
    assert events[0].final_status == 200
    attempts = events[0].routing_decisions
    assert [item["outcome"] for item in attempts] == ["failure", "success"]
    assert attempts[0]["failure_category"] == "server"
