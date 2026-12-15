"""PL3-T3-02: an operator-visible drop counter for exporter failures."""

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
from sabiroute.monitoring.metrics import Metrics
from sabiroute.monitoring.otel import ENABLED_ENV


class _RaisingExporter:
    @property
    def enabled(self) -> bool:
        return True

    def export_request(self, fields: dict[str, Any]) -> None:
        raise RuntimeError("exporter exploded")

    def snapshot(self) -> list[dict[str, Any]]:
        return []


def test_metrics_snapshot_starts_at_zero_and_counts_drops() -> None:
    metrics = Metrics()
    assert metrics.snapshot()["exporter_dropped_total"] == 0
    metrics.record_exporter_drop()
    metrics.record_exporter_drop()
    assert metrics.snapshot()["exporter_dropped_total"] == 2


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


def test_raising_exporter_increments_the_visible_counter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENABLED_ENV, raising=False)
    state = build_gateway_state(
        config=make_config(), client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    state.otel = _RaisingExporter()
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code == 200
    assert state.metrics.snapshot()["exporter_dropped_total"] == 1


def test_healthy_exporter_leaves_the_counter_at_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENABLED_ENV, raising=False)
    state = build_gateway_state(
        config=make_config(), client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code == 200
    assert state.metrics.snapshot()["exporter_dropped_total"] == 0


class _SwallowingExporter:
    """Mimics OpenTelemetryExporter: catches its own failure internally."""

    dropped_total = 0

    @property
    def enabled(self) -> bool:
        return True

    def export_request(self, fields) -> None:
        self.dropped_total += 1  # swallowed failure, never raises

    def snapshot(self):
        return []


def test_swallowing_exporter_drop_is_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENABLED_ENV, raising=False)
    state = build_gateway_state(
        config=make_config(), client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    state.otel = _SwallowingExporter()
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code == 200
    assert state.metrics.snapshot()["exporter_dropped_total"] == 1


def test_builtin_exporter_internal_failure_counts_a_drop() -> None:
    from sabiroute.monitoring.otel import OpenTelemetryExporter

    exporter = OpenTelemetryExporter()

    def _boom(fields):
        raise RuntimeError("collector unreachable")

    exporter._emit = _boom  # type: ignore[method-assign]
    exporter.export_request({})
    assert exporter.failed is True
    assert exporter.dropped_total == 1
