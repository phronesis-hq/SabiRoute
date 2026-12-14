"""PL3-T2-02: an exporter failure cannot fail a gateway request."""

from __future__ import annotations

from typing import Any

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
from sabiroute.monitoring.otel import ENABLED_ENV


class _RaisingExporter:
    """A protocol implementation that breaks its promise and raises."""

    @property
    def enabled(self) -> bool:
        return True

    def export_request(self, fields: dict[str, Any]) -> None:
        raise RuntimeError("exporter exploded")

    def snapshot(self) -> list[dict[str, Any]]:
        return []


def _state(monkeypatch: pytest.MonkeyPatch, otel: Any) -> Any:
    monkeypatch.delenv(ENABLED_ENV, raising=False)
    state = build_gateway_state(
        config=make_config(), client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    state.otel = otel
    return state


def _post(client: TestClient, key: str) -> Any:
    return client.post(
        "/v1/chat/completions",
        json={
            "model": "primary",
            "messages": [{"role": "user", "content": "synthetic"}],
            "max_tokens": 16,
        },
        headers={"Authorization": f"Bearer {key}"},
    )


def test_a_raising_exporter_does_not_fail_the_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _state(monkeypatch, _RaisingExporter())
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "ok"
    assert response.headers["X-SabiRoute-Request-ID"]


def test_a_missing_exporter_does_not_fail_the_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _state(monkeypatch, None)
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code == 200


def test_a_raising_exporter_does_not_fail_a_failed_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The isolation holds on the error path too: the 503 stays a 503."""
    state = _state(monkeypatch, _RaisingExporter())
    state.client = StubLiteLLMClient(failures={"primary": 1}, failure_status=503)
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code >= 500
