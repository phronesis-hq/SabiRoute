"""TBR-18 slice 2: the Provider view's backend half.

The view itself is console code composed from the radar payload, so what the
backend owes it is the payload: one row per deployment with an honest price
and health, plus one row per bounded executor. The rule the deep pass found on
OmniRoute's health page -- *"Counts overlap across gates; do not add them"* --
is pinned here: the gates are separate rows and the payload carries no total.
"""

from __future__ import annotations

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, with_deferred_features
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "tbr18-provider-admin-secret-not-a-real-credential"
HEADERS = {"Authorization": f"Bearer {ADMIN_KEY}"}

@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state = build_gateway_state(
        config=with_deferred_features(make_config(), admin_extensions=True),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    return TestClient(create_app(state=state))

def test_radar_requires_admin_key(client: TestClient) -> None:
    with client:
        assert client.get("/admin/radar").status_code == 401

def test_radar_reports_one_row_per_gate(client: TestClient) -> None:
    with client:
        payload = client.get("/admin/radar", headers=HEADERS).json()
    gates = payload["concurrency"]
    assert [g["gate"] for g in gates] == ["store", "password hashing"]
    for gate in gates:
        assert isinstance(gate["limit"], int) and gate["limit"] >= 1
        assert isinstance(gate["in_use"], int) and gate["in_use"] >= 0

def test_gates_are_never_summed_into_a_total(client: TestClient) -> None:
    with client:
        payload = client.get("/admin/radar", headers=HEADERS).json()
    # No aggregate key exists to be mistaken for one.
    assert "concurrency_total" not in payload
    assert "in_flight" not in payload
    assert "total_in_use" not in payload
    # And the definition says so, so a reader cannot infer one.
    assert "never be added" in payload["definitions"]["concurrency"]

def test_each_gate_keeps_its_own_limit(client: TestClient) -> None:
    with client:
        payload = client.get("/admin/radar", headers=HEADERS).json()
    limits = {g["gate"]: g["limit"] for g in payload["concurrency"]}
    # Each gate reports the limit its own executor was built with, not a
    # shared or derived number.
    assert limits["store"] == client.app.state.gateway.store_executor.max_concurrency
    assert (
        limits["password hashing"]
        == client.app.state.gateway.password_executor.max_concurrency
    )
    # Two gates, two rows: the count of rows is the count of gates, not one.
    assert len(payload["concurrency"]) == 2

def test_unpriced_deployment_is_null_not_zero(client: TestClient) -> None:
    with client:
        payload = client.get("/admin/radar", headers=HEADERS).json()
    for row in payload["items"]:
        if not row["priced"]:
            assert row["input_per_million_tokens"] is None
            assert row["output_per_million_tokens"] is None

def test_unobserved_deployment_is_not_healthy(client: TestClient) -> None:
    with client:
        payload = client.get("/admin/radar", headers=HEADERS).json()
    for row in payload["items"]:
        if not row["observed"]:
            assert row["healthy"] is None
            assert row["status"] != "healthy"

def test_provider_view_reads_nothing_but_radar(client: TestClient) -> None:
    """The view is composed; the backend adds no second endpoint for it."""
    with client:
        assert client.get("/admin/radar", headers=HEADERS).status_code == 200
        assert client.get("/admin/providers", headers=HEADERS).status_code == 404
