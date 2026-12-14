"""PL3-T2-01: the export fixture scan passes and planted secrets are caught."""

from __future__ import annotations

from sabiroute.monitoring.decision_replay import replay_decision
from sabiroute.monitoring.export_guard import is_clean, violations
from sabiroute.monitoring.otel import _attributes

SECRET = "sk-live-abcdefghijklmnop"


def _fixture_payloads() -> list[dict[str, object]]:
    """Every shape the exporter can emit, built from one synthetic request."""
    span = _attributes(
        {
            "request_id": "req-1",
            "protocol": "chat_completions",
            "requested_model": "primary",
            "deployment": "openai/gpt-4o-mini",
            "routing_policy": "balanced",
            "attempts": 1,
            "status": 200,
            "failure_category": None,
            "latency_ms": 12.5,
            "prompt_tokens": 7,
            "completion_tokens": 3,
            "total_tokens": 10,
            "actual_cost_usd": 0.0042,
        }
    )
    decision = replay_decision(
        {
            "request_id": "req-1",
            "protocol": "chat_completions",
            "requested_model": "primary",
            "deployment": "openai/gpt-4o-mini",
            "status": 200,
            "latency_ms": 12.5,
            "tokens": (7, 3, 10),
            "actual_cost_usd": 0.0042,
            "attempts": 1,
            "surface": "chat",
        }
    )
    return [span, decision]


def test_export_fixture_scan_passes() -> None:
    for payload in _fixture_payloads():
        assert violations(payload) == ()
        assert is_clean(payload)


def test_forbidden_field_name_is_a_violation() -> None:
    assert violations({"api_key": "x"}) == ("forbidden field: api_key",)
    assert violations({"sabiroute.prompt_text": "hello"}) == (
        "forbidden field: prompt_text",
    )


def test_credential_shaped_value_is_a_violation() -> None:
    found = violations({"sabiroute.deployment": SECRET})
    assert found == ("credential-shaped value in: deployment",)
    assert SECRET not in "".join(found)


def test_attributes_drop_a_credential_shaped_value() -> None:
    attrs = _attributes({"request_id": SECRET, "status": 200})
    assert "sabiroute.request_id" not in attrs
    assert attrs["sabiroute.status"] == 200
    assert SECRET not in repr(attrs)


def test_attributes_keep_ordinary_values() -> None:
    attrs = _attributes({"request_id": "req-1", "deployment": "openai/gpt-4o-mini"})
    assert attrs["sabiroute.request_id"] == "req-1"
    assert attrs["sabiroute.deployment"] == "openai/gpt-4o-mini"
