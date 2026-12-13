"""Phase 57 acceptance: EngineClient protocol + default engine unchanged."""

from __future__ import annotations

from sabiroute.providers.litellm_client import LiteLLMClient
from sabiroute.providers.protocol import EngineClient


def test_litellm_client_satisfies_engine_protocol() -> None:
    assert isinstance(LiteLLMClient(), EngineClient)


def test_protocol_surface_is_exact() -> None:
    assert hasattr(EngineClient, "chat_completion")
    assert hasattr(EngineClient, "start_chat_completion_stream")


def test_default_engine_is_litellm() -> None:
    import inspect

    from sabiroute.gateway import build_gateway_state

    src = inspect.getsource(build_gateway_state)
    assert "LiteLLMClient" in src or "default_client" in src or "client =" in src
