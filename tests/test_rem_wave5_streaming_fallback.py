"""R-DB-03 / QA-05: a streaming request degrades to the local model.

Before this wave the streaming path refused to fall back: a client that sent
``stream: true`` got the original cloud error even when a healthy local model
was configured to serve it. The non-streaming path had always fallen back, so
the two paths disagreed about what "exhausted" means.

These tests drive the real request path through ``TestClient`` and assert the
three things the fix has to get right:

* the stream is served by the local deployment, not the cloud one;
* the fallback visibility surfaces (spec §4) ride on the streamed response;
* a local model that is itself down still yields the original cloud error
  (spec §6), never a half-streamed answer.
"""

from __future__ import annotations

from conftest import InMemoryApiKeyStore, StubLiteLLMClient, provision_test_key
from fastapi.testclient import TestClient

from sabiroute.config.models import SabiRouteConfig
from sabiroute.config.validation import validate_config
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

MESSAGES = [{"role": "user", "content": "hello"}]

#: The cloud deployments the stub is told to fail. The local one is not in
#: this map, so it succeeds -- which is the whole point of the test.
CLOUD_DEPLOYMENTS = ("primary", "secondary", "cloudy", "literal-key")


def _config(*, fallback_enabled: bool = True) -> SabiRouteConfig:
    """A config with one cloud deployment and one loopback local model."""

    return validate_config(
        SabiRouteConfig.from_mapping(
            {
                "model_list": [
                    {
                        "model_name": "primary",
                        "capabilities": {"chat": True, "streaming": True},
                        "litellm_params": {
                            "model": "openai/gpt-4o-mini",
                            "api_key": "os.environ/OPENAI_API_KEY",
                        },
                    },
                    {
                        "model_name": "ollama-local",
                        "kind": "local",
                        "cost_basis": "local",
                        "capabilities": {"chat": True, "streaming": True},
                        "litellm_params": {
                            "model": "ollama/qwen2.5-coder:7b",
                            "api_base": "http://127.0.0.1:11434/v1",
                        },
                    },
                ],
                "local_fallback": {
                    "enabled": fallback_enabled,
                    "providers": ["ollama-local"],
                },
            }
        ),
        allow_test_credentials=True,
    )


def _client(stub: StubLiteLLMClient, *, fallback_enabled: bool = True) -> TestClient:
    state = build_gateway_state(
        config=_config(fallback_enabled=fallback_enabled),
        client=stub,
        key_store=InMemoryApiKeyStore(),
    )
    key = provision_test_key(state)
    return TestClient(
        create_app(state=state),
        headers={"Authorization": f"Bearer {key}"},
    )


def _exhaust_cloud() -> StubLiteLLMClient:
    """A stub that fails every cloud deployment and serves the local one."""

    return StubLiteLLMClient(failures={name: 99 for name in CLOUD_DEPLOYMENTS})


def _stream(client: TestClient):
    return client.post(
        "/v1/chat/completions",
        json={"model": "primary", "messages": MESSAGES, "stream": True},
    )


def test_streaming_request_falls_back_to_the_local_model() -> None:
    """The regression: a stream used to surface the cloud error."""

    stub = _exhaust_cloud()
    response = _stream(_client(stub))

    assert response.status_code == 200
    assert "ollama-local" in stub.calls, "the local model was never called"
    body = response.text
    assert "hello" in body, f"the local stream was not relayed: {body!r}"
    assert "[DONE]" in body


def test_streaming_fallback_carries_the_visibility_surfaces() -> None:
    """Spec §4: header and provider must name the fallback on a stream too."""

    response = _stream(_client(_exhaust_cloud()))

    assert response.headers["x-sabiroute-fallback"] == "local"
    assert response.headers["x-sabiroute-fallback-provider"] == "ollama-local"


def test_streaming_fallback_is_not_attempted_when_disabled() -> None:
    """Spec §8: flag off is byte-identical to pre-feature behaviour."""

    stub = _exhaust_cloud()
    response = _stream(_client(stub, fallback_enabled=False))

    assert response.status_code != 200
    assert "ollama-local" not in stub.calls
    assert "x-sabiroute-fallback" not in response.headers


def test_local_stream_failure_keeps_the_original_cloud_error() -> None:
    """Spec §6: the cloud error wins; a local failure is diagnostic only."""

    stub = StubLiteLLMClient(
        failures={**{name: 99 for name in CLOUD_DEPLOYMENTS}, "ollama-local": 99}
    )
    response = _stream(_client(stub))

    assert response.status_code != 200
    assert "ollama-local" in stub.calls, "the local model was never tried"
    assert "x-sabiroute-fallback" not in response.headers


def test_the_cloud_deployment_is_tried_before_the_local_one() -> None:
    """Spec §1: fallback is consulted only on total exhaustion."""

    stub = _exhaust_cloud()
    _stream(_client(stub))

    assert stub.calls == ["primary", "ollama-local"]
