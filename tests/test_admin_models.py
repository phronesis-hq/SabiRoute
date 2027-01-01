"""TBR-19 WP-03 (D3): GET /admin/models — the read-only logical-model join.

One read over ``state.policies`` + ``state.combos`` joined to the radar rows:
routes first, combos after, each sorted; deployment order is policy order with
a 0-based ``order``; a route wins a name collision; an unknown price is null
with ``priced: false``; an undeclared capability is ``"unknown"``; no context
window field exists; no non-GET method is declared; the admin key is required.
"""

from __future__ import annotations

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, with_deferred_features
from fastapi.testclient import TestClient

from sabiroute.api.models_admin import router as models_router
from sabiroute.capabilities import Capability
from sabiroute.config.loader import DEFAULT_CONFIG_PATH, load_config
from sabiroute.gateway import DEFAULT_COMBOS_PATH, DEFAULT_ROUTES_PATH, build_gateway_state
from sabiroute.main import create_app
from sabiroute.routing.combos import Combo, ComboRegistry
from sabiroute.routing.policies import PolicyRegistry, RoutingPolicy

ADMIN_KEY = "tbr19-wave2-models-admin-secret-not-a-real-credential"
HEADERS = {"Authorization": f"Bearer {ADMIN_KEY}"}


def _client(monkeypatch: pytest.MonkeyPatch, state=None) -> TestClient:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    if state is None:
        state = build_gateway_state(
            config=with_deferred_features(make_config(), admin_extensions=True),
            client=StubLiteLLMClient(),
            key_store=InMemoryApiKeyStore(),
        )
    return TestClient(create_app(state=state))


@pytest.fixture
def seeded_state(monkeypatch: pytest.MonkeyPatch):
    """Real repo config/deployments with the shipped routes and combo loaded."""
    state = build_gateway_state(
        config=with_deferred_features(load_config(DEFAULT_CONFIG_PATH), admin_extensions=True),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    state.policies = PolicyRegistry.from_directory(DEFAULT_ROUTES_PATH, state.registry)
    state.combos = ComboRegistry.from_directory(DEFAULT_COMBOS_PATH, state.registry)
    return state


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, seeded_state) -> TestClient:
    return _client(monkeypatch, seeded_state)


def test_models_requires_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    with client:
        assert client.get("/admin/models").status_code == 401


def test_models_declares_only_get() -> None:
    methods = {
        method
        for route in models_router.routes
        for method in getattr(route, "methods", set())
    }
    assert methods == {"GET"}


def test_no_write_method_on_models_path(client: TestClient) -> None:
    with client:
        for method in ("post", "put", "patch", "delete"):
            res = getattr(client, method)("/admin/models", headers=HEADERS)
            assert res.status_code == 405, (
                f"{method.upper()} /admin/models answered {res.status_code}"
            )


def test_seeded_config_returns_seven_logical_models_in_order(client: TestClient) -> None:
    with client:
        payload = client.get("/admin/models", headers=HEADERS).json()
    assert payload["count"] == 7
    names = [item["logical_model"] for item in payload["items"]]
    assert names == ["cheap", "coding", "fast", "reasoning", "research", "ultimate", "reliable"]
    sources = [item["source"] for item in payload["items"]]
    assert sources == ["routes"] * 6 + ["combos"]
    by_name = {item["logical_model"]: item for item in payload["items"]}
    assert [d["deployment"] for d in by_name["cheap"]["deployments"]] == ["sabiroute-gemini"]
    assert [d["deployment"] for d in by_name["coding"]["deployments"]] == [
        "sabiroute-openai",
        "sabiroute-gemini",
    ]
    assert [d["deployment"] for d in by_name["reliable"]["deployments"]] == [
        "sabiroute-openai",
        "sabiroute-gemini",
        "sabiroute-groq",
    ]
    assert by_name["coding"]["required_capabilities"] == ["coding"]
    assert by_name["reliable"]["required_capabilities"] == []
    assert payload["definitions"] == {
        "ordered": "deployments are listed in policy order",
        "price": "unknown price is null, never 0",
        "capability_unknown": "not declared is not available",
    }


def _custom_state(monkeypatch: pytest.MonkeyPatch, policies, combos):
    state = build_gateway_state(
        config=with_deferred_features(make_config(), admin_extensions=True),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    state.policies = PolicyRegistry(policies)
    state.combos = ComboRegistry(combos)
    return _client(monkeypatch, state)


def test_routes_before_combos_each_sorted_and_order_is_zero_based(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # make_config deployments: primary, secondary, cloudy.
    policies = {
        "zeta": RoutingPolicy(name="zeta", deployments=["cloudy", "primary"], max_attempts=2),
        "alpha": RoutingPolicy(name="alpha", deployments=["secondary"], max_attempts=1),
    }
    combos = {
        "zcombo": Combo(name="zcombo", deployments=["primary", "secondary"], max_attempts=2),
        "acombo": Combo(name="acombo", deployments=["cloudy"]),
    }
    client = _custom_state(monkeypatch, policies, combos)
    with client:
        payload = client.get("/admin/models", headers=HEADERS).json()
    assert [i["logical_model"] for i in payload["items"]] == ["alpha", "zeta", "acombo", "zcombo"]
    zeta = payload["items"][1]
    # Policy order preserved: cloudy first, not the registry's alphabetical order.
    assert [(d["order"], d["deployment"]) for d in zeta["deployments"]] == [
        (0, "cloudy"),
        (1, "primary"),
    ]
    assert payload["count"] == 4


def test_route_wins_a_name_collision(monkeypatch: pytest.MonkeyPatch) -> None:
    policies = {
        "reliable": RoutingPolicy(name="reliable", deployments=["primary"], max_attempts=1),
    }
    combos = {
        "reliable": Combo(name="reliable", deployments=["secondary", "cloudy"], max_attempts=2),
    }
    client = _custom_state(monkeypatch, policies, combos)
    with client:
        payload = client.get("/admin/models", headers=HEADERS).json()
    assert payload["count"] == 1
    item = payload["items"][0]
    assert item["source"] == "routes"
    assert [d["deployment"] for d in item["deployments"]] == ["primary"]


def test_unknown_price_is_null_and_priced_false_never_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = build_gateway_state(
        config=with_deferred_features(make_config(), admin_extensions=True),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    # Drop the configured price from one deployment: the read must say unknown.
    from dataclasses import replace

    from sabiroute.providers.registry import ProviderRegistry

    unpriced = replace(state.registry.get("primary"), input_cost_per_million_tokens=None)
    state.registry = ProviderRegistry(
        deployments=[
            unpriced,
            *(d for d in state.registry.list_deployments() if d.name != "primary"),
        ],
        providers=state.registry.list_providers(),
    )
    state.policies = PolicyRegistry(
        {"only": RoutingPolicy(name="only", deployments=["primary"], max_attempts=1)}
    )
    state.combos = ComboRegistry()
    client = _client(monkeypatch, state)
    with client:
        payload = client.get("/admin/models", headers=HEADERS).json()
    row = payload["items"][0]["deployments"][0]
    assert row["priced"] is False
    assert row["input_per_million_tokens"] is None
    assert row["output_per_million_tokens"] is None


def test_capability_unknown_is_preserved(client: TestClient) -> None:
    with client:
        payload = client.get("/admin/models", headers=HEADERS).json()
    row = payload["items"][0]["deployments"][0]
    # The seeded config declares a subset of Capability; the rest are unknown,
    # never available.
    assert set(row["capabilities"]) == {c.value for c in Capability}
    assert "vision" in row["unknown_capabilities"]
    assert row["capabilities"]["vision"] == "unknown"
    assert row["unknown_capabilities"] == sorted(row["unknown_capabilities"])


def test_required_capabilities_carried_for_routes_not_combos(client: TestClient) -> None:
    with client:
        payload = client.get("/admin/models", headers=HEADERS).json()
    by_name = {item["logical_model"]: item for item in payload["items"]}
    assert by_name["coding"]["required_capabilities"] == ["coding"]
    assert by_name["reliable"]["required_capabilities"] == []


def test_no_context_window_field_anywhere(client: TestClient) -> None:
    with client:
        payload = client.get("/admin/models", headers=HEADERS).json()
    text = str(payload).lower()
    assert "context_window" not in text
    assert "context_length" not in text
    for item in payload["items"]:
        assert "unknown_price" not in item
        for row in item["deployments"]:
            assert "unknown_price" not in row
            assert "available" not in row
            assert "consecutive_failures" not in row


def test_missing_registry_row_is_listed_not_dropped() -> None:
    from types import SimpleNamespace

    from sabiroute.api.models_admin import _logical_models

    state = SimpleNamespace(
        policies=PolicyRegistry(
            {"ghost": RoutingPolicy(name="ghost", deployments=["nope"], max_attempts=1)}
        ),
        combos=ComboRegistry(),
        registry=SimpleNamespace(list_deployments=lambda: []),
        health=SimpleNamespace(snapshot=lambda: {}),
    )
    item = _logical_models(state)[0]
    row = item["deployments"][0]
    assert row == {
        "order": 0,
        "deployment": "nope",
        "upstream_model": None,
        "provider": None,
        "priced": False,
        "input_per_million_tokens": None,
        "output_per_million_tokens": None,
        "status": "unknown",
        "observed": False,
        "healthy": None,
        "capabilities": {},
        "unknown_capabilities": [],
    }
