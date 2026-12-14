"""FS-001 M5b: optional OpenTelemetry export.

Two halves, each pinned independently:

* **Off by default.** With neither config nor environment enabling export, the
  gateway builds ``DisabledExporter``, emits nothing, and a finished request
  succeeds exactly as before.
* **No content in a span.** With export on, the finished request produces
  exactly one span carrying only names, numbers and the outcome's own status
  word. The attribute set is checked against every string that came from the
  request body, so a future attribute that smuggled a prompt in fails here.
"""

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

from sabiroute.config.models import SabiRouteConfig
from sabiroute.config.validation import validate_config
from sabiroute.gateway import build_gateway_state, empty_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.otel import (
    ATTRIBUTE_NAMES,
    ENABLED_ENV,
    DisabledExporter,
    OpenTelemetryExporter,
    exporter_from_env,
)

PROMPT = "the-secret-prompt-text-7f3a"
COMPLETION = "the-secret-completion-text-9b1c"


class EchoStub(StubLiteLLMClient):
    """Returns a completion whose text is a unique marker, so a leak is visible."""

    async def chat_completion(
        self, decision: Any, messages: Any, **extra: Any
    ) -> dict[str, Any]:
        return {
            "id": "chatcmpl-stub",
            "model": decision.deployment,
            "choices": [
                {
                    "message": {"role": "assistant", "content": COMPLETION},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3},
        }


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


def _state(monkeypatch: pytest.MonkeyPatch, otel: Any) -> Any:
    monkeypatch.delenv(ENABLED_ENV, raising=False)
    state = build_gateway_state(
        config=make_config(), client=EchoStub(), key_store=InMemoryApiKeyStore()
    )
    state.otel = otel
    return state


def _post(client: TestClient, key: str) -> Any:
    return client.post(
        "/v1/chat/completions",
        json={
            # The deployment alias: with one deployment configured it serves,
            # and the body's ``model`` is the field the route records.
            "model": "primary",
            "messages": [{"role": "user", "content": PROMPT}],
            "max_tokens": 16,
        },
        headers={"Authorization": f"Bearer {key}"},
    )


# --- off by default ---------------------------------------------------------


def test_export_is_off_with_neither_config_nor_environment() -> None:
    assert isinstance(exporter_from_env({}), DisabledExporter)


@pytest.mark.parametrize("value", ["0", "false", "no", "off", "FALSE"])
def test_a_falsy_environment_variable_is_a_kill_switch(value: str) -> None:
    """``SABIROUTE_OTEL_ENABLED=0`` must override ``otel.enabled: true``."""
    assert isinstance(
        exporter_from_env({ENABLED_ENV: value}, config_enabled=True),
        DisabledExporter,
    )


def test_config_alone_enables_export_without_an_environment_variable() -> None:
    assert not isinstance(exporter_from_env({}, config_enabled=True), DisabledExporter)


def test_environment_alone_enables_export_without_config() -> None:
    assert not isinstance(exporter_from_env({ENABLED_ENV: "1"}), DisabledExporter)


def test_a_default_config_and_empty_environment_build_a_disabled_exporter() -> None:
    assert isinstance(empty_gateway_state().otel, DisabledExporter)


def test_config_otel_enabled_turns_the_gateway_state_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENABLED_ENV, raising=False)
    raw = make_config().model_dump()
    raw["otel"] = {"enabled": True}
    state = build_gateway_state(
        config=validate_config(
            SabiRouteConfig.from_mapping(raw), allow_test_credentials=True
        ),
        client=EchoStub(),
        key_store=InMemoryApiKeyStore(),
    )
    assert isinstance(state.otel, OpenTelemetryExporter)


def test_the_environment_variable_turns_the_gateway_state_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENABLED_ENV, "1")
    state = build_gateway_state(
        config=make_config(), client=EchoStub(), key_store=InMemoryApiKeyStore()
    )
    assert isinstance(state.otel, OpenTelemetryExporter)


def test_a_finished_request_succeeds_with_export_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The default path is unchanged: same 200, no exporter work."""
    state = _state(monkeypatch, DisabledExporter())
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == COMPLETION


# --- the span ---------------------------------------------------------------


def test_one_span_carries_ids_and_counts_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exporter = _CapturingExporter()
    state = _state(monkeypatch, exporter)
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code == 200
    spans = exporter.memory.get_finished_spans()
    assert len(spans) == 1
    span = spans[0]
    attrs = dict(span.attributes or {})

    assert span.name == "sabiroute.request"
    assert attrs["sabiroute.request_id"] == response.headers["X-SabiRoute-Request-ID"]
    assert attrs["sabiroute.protocol"] == "chat_completions"
    # The span names the deployment that served, and the requested model only
    # when the request recorded one; this body names its model explicitly.
    assert attrs["sabiroute.deployment"] == "primary"
    assert attrs["sabiroute.status"] == 200
    assert attrs["sabiroute.prompt_tokens"] == 7
    assert attrs["sabiroute.completion_tokens"] == 3
    assert attrs["sabiroute.total_tokens"] == 10
    assert isinstance(attrs["sabiroute.latency_ms"], float)
    assert "sabiroute.failure_category" not in attrs


def test_no_span_carries_request_or_response_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The leak test: every request string must be absent from the span."""
    exporter = _CapturingExporter()
    state = _state(monkeypatch, exporter)
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    _post(client, key)

    spans = exporter.memory.get_finished_spans()
    assert len(spans) == 1
    dumped = repr(spans[0].attributes) + repr(spans[0].events) + repr(spans[0].status)
    for secret in (PROMPT, COMPLETION, key):
        assert secret not in dumped


def test_the_exporter_records_only_known_attribute_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exporter = _CapturingExporter()
    state = _state(monkeypatch, exporter)
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    _post(client, key)

    attrs = set(exporter.memory.get_finished_spans()[0].attributes or {})
    # ``sabiroute.failed`` is set only on 5xx, so it is not a blanket name.
    assert attrs <= ATTRIBUTE_NAMES


def test_an_export_failure_never_fails_the_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exporter = _CapturingExporter()
    exporter._tracer = None  # every emit raises AttributeError
    state = _state(monkeypatch, exporter)
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = _post(client, key)

    assert response.status_code == 200
    assert exporter.enabled is False
    # And it stays off: the next request pays nothing.
    assert _post(client, key).status_code == 200
