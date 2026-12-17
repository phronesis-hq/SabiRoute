"""SEC-02: an exception's text never reaches an admin client.

Each case forces the failure the endpoint guards against and asserts the
response carries a fixed message and a typed code. The exception text is
checked for absence, so a future edit that reintroduces ``str(exc)`` fails
here rather than in production.
"""

from __future__ import annotations

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "test-admin-secret-for-sec02"
LEAK = "internal-detail-must-not-escape"


def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    state = build_gateway_state(
        config=make_config(), client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    provision_test_key(state)
    with TestClient(create_app(state=state)) as test_client:
        yield test_client, state


def test_unknown_timezone_does_not_echo_the_exception(client) -> None:
    test_client, _ = client
    response = test_client.get(
        "/admin/usage/daily?from=2026-11-01&to=2026-12-01&tz=Not/AZone",
        headers=headers(),
    )
    assert response.status_code == 422
    body = response.json()["detail"]["error"]
    assert body["type"] == "unknown_timezone"
    assert body["message"] == "Unknown timezone."
    assert "Not/AZone" not in response.text


def test_unknown_protocol_does_not_echo_the_exception(client) -> None:
    test_client, _ = client
    response = test_client.post(
        "/admin/translate",
        json={"protocol": "not-a-protocol", "body": {}},
        headers=headers(),
    )
    assert response.status_code == 422
    body = response.json()["detail"]["error"]
    assert body["type"] == "unknown_protocol"
    assert body["message"] == "Unknown protocol."
    assert "not-a-protocol" not in response.text


def test_invalid_budget_does_not_echo_the_exception(client) -> None:
    test_client, state = client
    key_id = next(iter(state.key_store.records))
    response = test_client.put(
        f"/admin/api-keys/{key_id}/budget",
        json={},
        headers=headers(),
    )
    assert response.status_code == 422
    body = response.json()["detail"]["error"]
    assert body["type"] == "invalid_budget"
    assert body["message"] == "The budget is not valid."
    assert "At least one budget limit" not in response.text


def test_invalid_policy_override_does_not_echo_the_exception(client) -> None:
    test_client, _ = client
    response = test_client.post(
        "/admin/transform/preview",
        json={
            "messages": [{"role": "user", "content": "hi"}],
            "max_ratio": -5,
        },
        headers=headers(),
    )
    assert response.status_code == 422
    body = response.json()["detail"]["error"]
    assert body["type"] == "invalid_policy_override"
    assert body["message"] == "The policy override is not valid."
    assert "max_ratio" not in response.text
