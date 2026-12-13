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


__all__ = ["EngineClient"]
