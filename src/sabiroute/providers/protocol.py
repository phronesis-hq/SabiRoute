"""Phase 57 (D13 engine contract) — the swappable-engine protocol.

``GatewayState.client`` used to be typed as the concrete ``LiteLLMClient``.
Phase 57 introduces ``EngineClient``, a structural protocol with exactly
the surface the gateway calls today (non-streaming + streaming chat
completion). ``LiteLLMClient`` satisfies it; tests/embeds may inject any
conforming object without subclassing. Behaviour is unchanged: the
default engine remains LiteLLM, selected in ``build_gateway_state``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from ..routing.router import RouteDecision

if TYPE_CHECKING:
    from .litellm_client import LiteLLMStream


class EngineError(RuntimeError):
    """Normalized engine failure: the plane's view of any engine error.

    Concrete engines raise their own subclass (``LiteLLMClientError`` today);
    plane code catches only this type, so swapping the engine never requires
    touching the plane. Carries the classification fields the gateway's
    error categorization reads.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        response_body: Any = None,
        timed_out: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body
        self.timed_out = timed_out


class ProviderOutcomeUnknown(EngineError):
    """Provider outcome is ambiguous and must never be retried automatically."""


def build_default_engine(
    *,
    base_url: str = "http://127.0.0.1:4000",
    api_key: str | None = None,
    timeout_seconds: float = 120.0,
) -> EngineClient:
    """Construct the default engine (LiteLLM today).

    The single sanctioned construction point for the concrete client
    outside ``gateway.py``'s composition root. Plane modules call this
    instead of importing the engine implementation (ADR-002.3).
    """
    from .litellm_client import LiteLLMClient

    return LiteLLMClient(
        base_url=base_url, api_key=api_key, timeout_seconds=timeout_seconds
    )


@runtime_checkable
class EngineClient(Protocol):
    """Structural contract every provider engine must satisfy."""

    async def chat_completion(
        self,
        decision: RouteDecision,
        messages: Sequence[Mapping[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        extra_headers: Mapping[str, str] | None = None,
        **extra: Any,
    ) -> dict[str, Any]:
        """Execute one non-streaming chat completion."""
        ...

    async def start_chat_completion_stream(
        self,
        decision: RouteDecision,
        messages: Sequence[Mapping[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        **extra: Any,
    ) -> LiteLLMStream:
        """Open an SSE completion, raising before returning on HTTP errors."""
        ...


__all__ = ["EngineClient", "EngineError", "build_default_engine"]
