"""Optional embedding / reranking adapters (spec §6.7, initial approach 3-4).

Interface only: default off (``embedding_adapter="none"``, ``reranker="none"``).
An adapter named in config is refused unless the owner also set
``allow_provider_calls=True``; this build ships no provider adapter and makes
no provider call from retrieval.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable

from .spans import Span


class AdapterNotApproved(RuntimeError):
    """Raised when a configured adapter is not approved by the owner."""


@runtime_checkable
class EmbeddingAdapter(Protocol):
    name: str

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


@runtime_checkable
class RerankerAdapter(Protocol):
    name: str

    def rerank(self, query: str, spans: Sequence[Span]) -> list[Span]: ...


def resolve_adapters(settings: Any) -> tuple[EmbeddingAdapter | None, RerankerAdapter | None]:
    """Return ``(None, None)`` unless the owner explicitly approved adapters."""

    embedding = str(getattr(settings, "embedding_adapter", "none") or "none")
    reranker = str(getattr(settings, "reranker", "none") or "none")
    if embedding == "none" and reranker == "none":
        return None, None
    if not bool(getattr(settings, "allow_provider_calls", False)):
        raise AdapterNotApproved(
            "embedding/reranking adapters require allow_provider_calls=True (owner approval)"
        )
    raise AdapterNotApproved(
        "no provider adapter is implemented in this build; only the interfaces are available"
    )
