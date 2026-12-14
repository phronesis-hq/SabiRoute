"""PL3-T1-01: a synthetic request exports correct latency, success and tokens."""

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
from sabiroute.monitoring.export_schema import SPAN_ATTRIBUTE_NAMES
from sabiroute.monitoring.otel import ENABLED_ENV, OpenTelemetryExporter


class _CapturingExporter(OpenTelemetryExporter):
    """A real exporter with the network replaced by an in-memory processor."""

    def __post_init__(self) -> None:
        super().__post_init__()
        from opentelemetry.sdk.trace.export import (  # noqa: PLC0415
            SimpleSpanProcessor,
        )
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import (  # noqa: PLC0415
            InMemorySpanExporter,
        )

        self.memory = InMemorySpanExporter()
        self.attach_processor(SimpleSpanProcessor(self.memory))


def _state(monkeypatch: pytest.MonkeyPatch, client: Any) -> Any:
    monkeypatch.delenv(ENABLED_ENV, raising=False)
    state = build_gateway_state(
        config=make_config(), client=client, key_store=InMemoryApiKeyStore()
    )
    state.otel = _CapturingExporter()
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


def test_successful_request_exports_latency_success_and_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _state(monkeypatch, StubLiteLLMClient())
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code == 200
    spans = state.otel.memory.get_finished_spans()
    assert len(spans) == 1
    attrs = dict(spans[0].attributes or {})
    assert attrs["sabiroute.success"] is True
    assert attrs["sabiroute.status"] == 200
    assert attrs["sabiroute.prompt_tokens"] == 3
    assert attrs["sabiroute.completion_tokens"] == 2
    assert attrs["sabiroute.total_tokens"] == 5
    assert isinstance(attrs["sabiroute.latency_ms"], float)
    assert attrs["sabiroute.latency_ms"] >= 0.0
    assert "sabiroute.failed" not in attrs


def test_failed_request_exports_success_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _state(
        monkeypatch,
        StubLiteLLMClient(failures={"primary": 1}, failure_status=503),
    )
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code >= 500
    spans = state.otel.memory.get_finished_spans()
    assert len(spans) == 1
    attrs = dict(spans[0].attributes or {})
    assert attrs["sabiroute.success"] is False
    assert attrs["sabiroute.failed"] is True
    assert attrs["sabiroute.status"] >= 500
    assert attrs["sabiroute.failure_category"]
    assert set(attrs) <= SPAN_ATTRIBUTE_NAMES, "a 5xx span stays inside the frozen set"
    assert isinstance(attrs["sabiroute.latency_ms"], float)
