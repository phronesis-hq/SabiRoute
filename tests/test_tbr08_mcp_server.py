"""TBR-08 — one authenticated Streamable HTTP MCP surface, fixed registry."""

from __future__ import annotations

import json
from typing import Any

from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, provision_test_key
from fastapi.testclient import TestClient

from sabiroute.config.models import DeferredFeaturesSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.mcp.server import CAPABILITY_NAME, MODELS_CAPABILITY_NAME
from sabiroute.security.keys import ApiKeyBudget, issue_api_key

PATH = "/mcp"


def _client(stub: StubLiteLLMClient | None = None) -> tuple[TestClient, Any]:
    config = _mcp_config()
    state = build_gateway_state(
        config=config,
        client=stub or StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    key = provision_test_key(state)
    return (
        TestClient(create_app(state=state), headers={"Authorization": f"Bearer {key}"}),
        state,
    )


def _mcp_config() -> Any:
    return make_config().model_copy(
        update={"deferred_features": DeferredFeaturesSettings(mcp=True)}
    )


def _call(
    client: TestClient, method: str, params: dict[str, Any] | None = None
) -> Any:
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    return client.post(PATH, json=body)


def test_unauthenticated_calls_are_rejected() -> None:
    state = build_gateway_state(
        config=_mcp_config(),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    client = TestClient(create_app(state=state))
    response = client.post(
        PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert response.status_code == 401


def test_fixed_registry_rejects_client_supplied_tools() -> None:
    stub = StubLiteLLMClient()
    client, _ = _client(stub)
    listed = _call(client, "tools/list").json()["result"]["tools"]
    assert [tool["name"] for tool in listed] == [
        CAPABILITY_NAME,
        MODELS_CAPABILITY_NAME,
    ]
    assert listed[0]["inputSchema"]["additionalProperties"] is False
    assert listed[1]["inputSchema"] == {
        "type": "object",
        "additionalProperties": False,
        "properties": {},
    }

    unknown = _call(client, "tools/call", {"name": "client_tool", "arguments": {}})
    assert unknown.json()["error"]["code"] == -32602
    denied = _call(
        client,
        "tools/call",
        {
            "name": CAPABILITY_NAME,
            "arguments": {"prompt": "hi", "model": "primary", "tools": [{"name": "x"}]},
        },
    )
    assert denied.json()["error"]["code"] == -32602
    assert stub.calls == []


def test_capability_uses_the_ordinary_egress_path_once() -> None:
    stub = StubLiteLLMClient()
    client, state = _client(stub)
    response = _call(
        client,
        "tools/call",
        {"name": CAPABILITY_NAME, "arguments": {"prompt": "hi", "model": "primary"}},
    )
    assert response.status_code == 200
    assert response.json()["result"]["content"][0]["text"] == "ok"
    assert stub.calls == ["primary"]
    assert state.metrics.requests_total >= 1


def test_budget_is_shared_with_ordinary_api_keys() -> None:
    stub = StubLiteLLMClient()
    client, state = _client(stub)
    store = state.key_store
    assert isinstance(store, InMemoryApiKeyStore)
    record = next(iter(store.records.values()))
    store.set_budget(record.key_id, ApiKeyBudget(daily_tokens=1))
    response = _call(
        client,
        "tools/call",
        {"name": CAPABILITY_NAME, "arguments": {"prompt": "hi", "model": "primary"}},
    )
    assert response.status_code >= 400
    assert response.json()["error"]["code"] == -32000
    assert stub.calls == []


def _models_payload(client: TestClient) -> dict[str, Any]:
    response = _call(
        client, "tools/call", {"name": MODELS_CAPABILITY_NAME, "arguments": {}}
    )
    assert response.status_code == 200
    return json.loads(response.json()["result"]["content"][0]["text"])


def test_models_capability_matches_the_v1_models_payload() -> None:
    from sabiroute.api.model_discovery import models_payload

    client, state = _client()
    text_payload = _models_payload(client)
    assert text_payload == models_payload(state, None)
    assert text_payload["object"] == "list"
    assert text_payload["data"][0]["owned_by"] == "sabiroute"


def test_models_capability_respects_the_key_allowlist() -> None:
    state = build_gateway_state(
        config=_mcp_config(),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    assert isinstance(state.key_store, InMemoryApiKeyStore)
    _, restricted = issue_api_key(
        state.key_store,
        project_id="project-test",
        name="restricted",
        allowed_models=("primary",),
    )
    client = TestClient(
        create_app(state=state),
        headers={"Authorization": f"Bearer {restricted}"},
    )
    payload = _models_payload(client)
    assert [row["id"] for row in payload["data"]] == ["primary"]


def test_chat_capability_respects_the_key_model_allowlist() -> None:
    stub = StubLiteLLMClient()
    state = build_gateway_state(
        config=_mcp_config(),
        client=stub,
        key_store=InMemoryApiKeyStore(),
    )
    assert isinstance(state.key_store, InMemoryApiKeyStore)
    _, restricted = issue_api_key(
        state.key_store,
        project_id="project-test",
        name="restricted",
        allowed_models=("secondary",),
    )
    client = TestClient(
        create_app(state=state),
        headers={"Authorization": f"Bearer {restricted}"},
    )

    response = _call(
        client,
        "tools/call",
        {
            "name": CAPABILITY_NAME,
            "arguments": {"prompt": "hi", "model": "primary"},
        },
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == -32000
    assert stub.calls == []


def test_models_capability_takes_no_arguments() -> None:
    client, _ = _client()
    response = _call(
        client,
        "tools/call",
        {"name": MODELS_CAPABILITY_NAME, "arguments": {"tenant": "other"}},
    )
    assert response.json()["error"]["code"] == -32602


def test_models_capability_refuses_an_admin_credential(
    monkeypatch: Any,
) -> None:
    state = build_gateway_state(
        config=_mcp_config(),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    assert isinstance(state.key_store, InMemoryApiKeyStore)
    _, plaintext = issue_api_key(
        state.key_store, project_id="project-test", name="dual-role"
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", plaintext)
    client = TestClient(
        create_app(state=state),
        headers={"Authorization": f"Bearer {plaintext}"},
    )
    response = _call(
        client, "tools/call", {"name": MODELS_CAPABILITY_NAME, "arguments": {}}
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"]["type"] == "wrong_credential_type"
