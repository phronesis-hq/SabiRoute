"""FS-001 M5b — optional OpenTelemetry export of the request outcome.

One span per finished request, emitted from the same terminal point as
``RECENT_REQUESTS`` and ``REQUEST_LOG``. The span carries **ids and counts
only**: request id, route-decision info (deployment, policy, attempt count),
status, failure category, latency and token counts. No prompt text, no
completion text, no memory text, no caller address, no key — an attribute set
pinned by a test that greps the snapshot for request content.

Design rules:

* **Off by default.** ``SABIROUTE_OTEL_ENABLED`` unset or empty selects
  ``DisabledExporter``; an unconfigured gateway performs no OTel import and
  emits nothing.
* **Never raises into the request path.** A tracing bug, or an exporter that
  is not installed, must not fail a request that would otherwise succeed. A
  recording failure is logged once and the exporter stops trying.
* **The wrapper owns the SDK, not the gateway.** ``OpenTelemetryExporter``
  is the only module that imports ``opentelemetry``; the rest of the code
  sees the ``SpanExporter`` protocol, so the dependency is optional and the
  request path stays importable without it.
* **Provider-neutral attribute names.** The attribute names are SabiRoute's
  own, not a vendor's semantic conventions, so a future convention change
  cannot silently rename what operators query.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any, Final, Protocol

from .export_guard import violations
from .export_schema import (
    COST_STATUS_MEASURED,
    COST_STATUS_NOT_CALCULABLE,
    SPAN_ATTRIBUTE_NAMES,
)

logger = logging.getLogger(__name__)

ENABLED_ENV: Final = "SABIROUTE_OTEL_ENABLED"
#: Any non-empty value except these enables export; ``0``/``false``/``no``
#: keep it off so a shell that exports ``SABIROUTE_OTEL_ENABLED=0`` is honest.
_FALSY: Final = frozenset({"0", "false", "no", "off"})

INSTRUMENTATION_SCOPE: Final = "sabiroute.gateway"

#: Every attribute an exported span may carry. Pinned by a test; the set
#: itself lives in ``export_schema`` so the schema and exporter cannot drift.
ATTRIBUTE_NAMES: Final = SPAN_ATTRIBUTE_NAMES


class SpanExporter(Protocol):
    """The seam the request path uses. Implementations never raise."""

    @property
    def enabled(self) -> bool:
        """True when export is on and working."""
        ...

    def export_request(self, fields: dict[str, Any]) -> None:
        """Emit one finished request. Never raises into the request path."""
        ...

    def snapshot(self) -> list[dict[str, Any]]:
        """The spans emitted so far, newest first. For tests and admin reads."""
        ...


class DisabledExporter:
    """The default: accepts the call, emits nothing, records nothing.

    An unconfigured gateway pays one attribute lookup per request and nothing
    else — no import, no queue, no thread.
    """

    __slots__ = ()

    @property
    def enabled(self) -> bool:
        return False

    def export_request(self, fields: dict[str, Any]) -> None:  # noqa: ARG002
        return None

    def snapshot(self) -> list[dict[str, Any]]:
        return []


def _attributes(fields: dict[str, Any]) -> dict[str, Any]:
    """Project the caller's request facts onto the pinned attribute set.

    Anything not named in ``ATTRIBUTE_NAMES`` is dropped here as well as at the
    call site: the terminal point is the last place content exists, so this
    function is the second lock on the "ids and counts only" rule.

    ``sabiroute.success`` is derived from the status, not passed in: a request
    is successful when it finished below 400. A 4xx is the caller's error and
    a 5xx is a server failure, so both export ``success=False``.

    ``sabiroute.cost_status`` is derived from the cost: ``measured`` when the
    caller supplied a cost, ``not_calculable`` when it did not. An absent cost
    is omitted rather than exported as ``0``; a measured zero stays ``0.0``.
    """
    attributes = {
        name: fields[bare]
        for name, bare in (
            ("sabiroute.request_id", "request_id"),
            ("sabiroute.protocol", "protocol"),
            ("sabiroute.requested_model", "requested_model"),
            ("sabiroute.deployment", "deployment"),
            ("sabiroute.routing_policy", "routing_policy"),
            ("sabiroute.attempts", "attempts"),
            ("sabiroute.status", "status"),
            ("sabiroute.failure_category", "failure_category"),
            ("sabiroute.latency_ms", "latency_ms"),
            ("sabiroute.prompt_tokens", "prompt_tokens"),
            ("sabiroute.completion_tokens", "completion_tokens"),
            ("sabiroute.total_tokens", "total_tokens"),
            ("sabiroute.actual_cost_usd", "actual_cost_usd"),
            ("sabiroute.route_decision_id", "route_decision_id"),
            ("sabiroute.selection_reason", "selection_reason"),
        )
        if fields.get(bare) is not None
    }
    status = fields.get("status")
    if isinstance(status, int):
        attributes["sabiroute.success"] = status < 400
    cost = fields.get("actual_cost_usd")
    attributes["sabiroute.cost_status"] = (
        COST_STATUS_MEASURED if cost is not None else COST_STATUS_NOT_CALCULABLE
    )
    # PL3-T2-01 / SEC-03: the full export guard runs at the terminal point,
    # not just the credential-shape check. A field whose *name* is forbidden
    # (``sabiroute.content``, ``sabiroute.api_key``) or whose value is
    # credential-shaped is dropped here rather than exported; the request
    # path never raises. ``violations`` names the field only, never the value.
    return {
        name: value
        for name, value in attributes.items()
        if not violations({name: value})
    }


@dataclass
class OpenTelemetryExporter:
    """Export finished requests as OTel spans via an OTLP exporter.

    Construction builds the tracer provider. The OTel SDK is imported on
    first construction, not at module import: the request path must run
    without the optional dependency installed, and ``exporter_from_env``
    catches the ImportError and falls back to disabled.

    A failed export turns export off for the process: a broken collector
    must not be asked on every request, and per-request open-collector
    dialling would add latency to requests that otherwise succeed.
    """

    _provider: Any = None
    _tracer: Any = None
    failed: bool = False
    #: Spans swallowed instead of emitted (PL3-T2-02 internal-failure path);
    #: the request path syncs this delta into Metrics.exporter_dropped_total.
    dropped_total: int = 0
    emitted: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        from opentelemetry.sdk.trace import TracerProvider  # noqa: PLC0415

        self._provider = TracerProvider()
        self._tracer = self._provider.get_tracer(INSTRUMENTATION_SCOPE)

    @property
    def enabled(self) -> bool:
        return not self.failed

    def attach_processor(self, processor: Any) -> None:
        """Add a span processor. Tests attach an in-memory one here."""
        self._provider.add_span_processor(processor)

    def export_request(self, fields: dict[str, Any]) -> None:
        """Emit one span. A failure turns export off for this process."""
        if self.failed:
            return
        try:
            self._emit(fields)
        except Exception:  # noqa: BLE001 - telemetry must never break a request
            self.failed = True
            self.dropped_total += 1
            logger.warning(
                "OpenTelemetry export failed; export disabled for this process.",
                exc_info=True,
            )

    def _emit(self, fields: dict[str, Any]) -> None:
        attributes = _attributes(fields)
        with self._tracer.start_as_current_span("sabiroute.request") as span:
            for name, value in attributes.items():
                span.set_attribute(name, value)
            status = attributes.get("sabiroute.status")
            if isinstance(status, int) and status >= 500:
                span.set_attribute("sabiroute.failed", True)
        self.emitted.append(attributes)

    def snapshot(self) -> list[dict[str, Any]]:
        return list(reversed(self.emitted))


def _batch_processor() -> Any:
    """The OTLP/HTTP span exporter behind a batch processor.

    The endpoint comes from the standard ``OTEL_EXPORTER_OTLP_ENDPOINT`` /
    ``OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`` variables, which the exporter
    reads itself; SabiRoute adds no endpoint configuration of its own.
    """
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import (  # noqa: PLC0415
        OTLPSpanExporter,
    )
    from opentelemetry.sdk.trace.export import BatchSpanProcessor  # noqa: PLC0415

    return BatchSpanProcessor(OTLPSpanExporter())


def exporter_from_env(
    environ: dict[str, str] | None = None, *, config_enabled: bool = False
) -> SpanExporter:
    """Choose the exporter from config or ``SABIROUTE_OTEL_ENABLED``.

    Off by default. Either the config section or the environment variable
    turns it on — an operator who set ``otel.enabled: true`` in YAML should
    not also have to export a variable. The environment variable wins when it
    is explicitly falsy, so ``SABIROUTE_OTEL_ENABLED=0`` is a working kill
    switch and not merely the absence of an enable.

    On, but the OTel packages not installed, is a startup warning and a
    disabled exporter, never a boot failure: an operator who enabled export
    before installing the extra gets a gateway that still serves.
    """
    env = os.environ if environ is None else environ
    raw = (env.get(ENABLED_ENV) or "").strip().lower()
    if raw in _FALSY:
        return DisabledExporter()
    if not raw and not config_enabled:
        return DisabledExporter()
    try:
        exporter = OpenTelemetryExporter()
        exporter.attach_processor(_batch_processor())
        return exporter
    except Exception:  # noqa: BLE001 - import check cannot fail the gateway
        logger.warning(
            "OpenTelemetry export requested but the packages are not installed; "
            "export disabled. Install the otel extra.",
            exc_info=True,
        )
        return DisabledExporter()


__all__ = [
    "ATTRIBUTE_NAMES",
    "ENABLED_ENV",
    "DisabledExporter",
    "INSTRUMENTATION_SCOPE",
    "OpenTelemetryExporter",
    "SpanExporter",
    "exporter_from_env",
]
