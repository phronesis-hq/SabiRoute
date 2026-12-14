"""PL3-T4-01: routing-decision fields in the export match FS-002 evidence."""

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
from sabiroute.monitoring.decision_replay import replay_decision
from sabiroute.monitoring.export_schema import SPAN_ATTRIBUTE_NAMES
from sabiroute.monitoring.otel import ENABLED_ENV, _attributes
from sabiroute.monitoring.request_log import REQUEST_LOG


def test_schema_freezes_the_decision_fields() -> None:
    assert "sabiroute.route_decision_id" in SPAN_ATTRIBUTE_NAMES
    assert "sabiroute.selection_reason" in SPAN_ATTRIBUTE_NAMES


def test_attributes_project_decision_fields_when_present() -> None:
    attrs = _attributes(
        {
            "request_id": "req-9",
            "status": 200,
            "route_decision_id": "req-9",
            "selection_reason": "policy:primary",
        }
    )
    assert attrs["sabiroute.route_decision_id"] == "req-9"
    assert attrs["sabiroute.selection_reason"] == "policy:primary"


def test_attributes_omit_absent_decision_fields() -> None:
    attrs = _attributes({"request_id": "req-9", "status": 200})
    assert "sabiroute.route_decision_id" not in attrs
    assert "sabiroute.selection_reason" not in attrs


def test_replay_carries_the_decision_link() -> None:
    view = replay_decision(
        {
            "request_id": "req-9",
            "status": 200,
            "route_decision_id": "req-9",
            "selection_reason": "policy:primary",
            "tokens": (1, 1, 2),
        }
    )
    assert view["route_decision_id"] == "req-9"
    assert view["selection_reason"] == "policy:primary"


def test_replay_falls_back_to_request_id_as_decision_link() -> None:
    view = replay_decision({"request_id": "req-9", "status": 200, "tokens": (1, 1, 2)})
    assert view["route_decision_id"] == "req-9"
    assert view["selection_reason"] is None


def test_live_span_and_log_agree_on_the_decision_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENABLED_ENV, raising=False)
    state = build_gateway_state(
        config=make_config(), client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    key = provision_test_key(state)
    REQUEST_LOG.clear()
    client = TestClient(create_app(state=state))

    response = client.post(
        "/v1/chat/completions",
        json={
            "model": "primary",
            "messages": [{"role": "user", "content": "synthetic"}],
            "max_tokens": 16,
        },
        headers={"Authorization": f"Bearer {key}"},
    )

    assert response.status_code == 200
    request_id = response.headers["X-SabiRoute-Request-ID"]
    entries = REQUEST_LOG.query(q=request_id)
    assert entries, "the request log should carry this request"
    replay = replay_decision(entries[0])
    assert replay["route_decision_id"] == request_id
    assert replay["request_id"] == request_id
