"""PL3-T0-02: frozen export schema for observability plugins.

One source of truth for what leaves the process. The metric event follows
the PL-3 build spec section 14. The span attribute set is the FS-001 M5b
contract, re-exported here so the exporter and the schema cannot drift.

Ids and counts only. No prompt text, completion text, message bodies,
caller address, or credential ever appears in either set, and
``FORBIDDEN_FIELD_NAMES`` names the shapes that must stay out.
"""

from __future__ import annotations

from typing import Final

EXPORT_SCHEMA_VERSION: Final = 1

#: PL-3 spec section 14 ``metric_event`` fields, in contract order.
METRIC_EVENT_FIELDS: Final[tuple[str, ...]] = (
    "correlation_id",
    "latency_ms",
    "success",
    "prompt_tokens",
    "completion_tokens",
    "cost_usd",
    "cost_status",
    "route_decision_id",
)

#: Every attribute an exported span may carry (FS-001 M5b).
SPAN_ATTRIBUTE_NAMES: Final[frozenset[str]] = frozenset(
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

#: Cost is exported only when it is measured. ``not_calculable`` is the
#: honest value for an absent cost; it never becomes ``0``.
COST_STATUS_MEASURED: Final = "measured"
COST_STATUS_NOT_CALCULABLE: Final = "not_calculable"

#: Field names that must never be exported by default. Exact names, so the
#: allowed ``prompt_tokens`` count is not caught by a ``prompt`` prefix rule.
FORBIDDEN_FIELD_NAMES: Final[frozenset[str]] = frozenset(
    {
        "prompt_text",
        "completion_text",
        "messages",
        "content",
        "body",
        "api_key",
        "authorization",
        "credential",
        "secret",
        "caller_address",
        "client_ip",
    }
)
