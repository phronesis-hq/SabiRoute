"""PL3-T0-02: the exported metric/trace schema is frozen and content-free."""

from __future__ import annotations

from sabiroute.monitoring.export_schema import (
    EXPORT_SCHEMA_VERSION,
    FORBIDDEN_FIELD_NAMES,
    METRIC_EVENT_FIELDS,
    SPAN_ATTRIBUTE_NAMES,
)
from sabiroute.monitoring.otel import ATTRIBUTE_NAMES, _attributes


def test_schema_version_is_pinned() -> None:
    assert EXPORT_SCHEMA_VERSION == 1


def test_metric_event_fields_match_spec_section_14() -> None:
    assert METRIC_EVENT_FIELDS == (
        "correlation_id",
        "latency_ms",
        "success",
        "prompt_tokens",
        "completion_tokens",
        "cost_usd",
        "cost_status",
        "route_decision_id",
    )


def test_span_attributes_match_fs001_contract() -> None:
    assert SPAN_ATTRIBUTE_NAMES == frozenset(
        {
            "sabiroute.request_id",
            "sabiroute.protocol",
            "sabiroute.requested_model",
            "sabiroute.deployment",
            "sabiroute.routing_policy",
            "sabiroute.attempts",
            "sabiroute.status",
            "sabiroute.success",
            "sabiroute.failed",
            "sabiroute.failure_category",
            "sabiroute.latency_ms",
            "sabiroute.prompt_tokens",
            "sabiroute.completion_tokens",
            "sabiroute.total_tokens",
            "sabiroute.actual_cost_usd",
            "sabiroute.cost_status",
            "sabiroute.route_decision_id",
            "sabiroute.selection_reason",
        }
    )
    assert ATTRIBUTE_NAMES is SPAN_ATTRIBUTE_NAMES


def test_no_forbidden_field_is_exported() -> None:
    bare_span_names = {name.removeprefix("sabiroute.") for name in SPAN_ATTRIBUTE_NAMES}
    exported = bare_span_names | set(METRIC_EVENT_FIELDS)
    assert exported.isdisjoint(FORBIDDEN_FIELD_NAMES)


def test_attributes_drops_content_and_secret_fields() -> None:
    projected = _attributes(
        {
            "request_id": "req-1",
            "latency_ms": 12,
            "prompt_tokens": 3,
            "prompt_text": "hello",
            "completion_text": "world",
            "messages": [{"role": "user", "content": "hi"}],
            "api_key": "sk-live-should-not-export",
            "client_ip": "203.0.113.9",
        }
    )
    assert projected == {
        "sabiroute.request_id": "req-1",
        "sabiroute.latency_ms": 12,
        "sabiroute.prompt_tokens": 3,
        "sabiroute.cost_status": "not_calculable",
    }


def test_success_is_derived_from_status() -> None:
    assert _attributes({"status": 200})["sabiroute.success"] is True
    assert _attributes({"status": 400})["sabiroute.success"] is False
    assert _attributes({"status": 503})["sabiroute.success"] is False
    assert "sabiroute.success" not in _attributes({"request_id": "req-1"})
