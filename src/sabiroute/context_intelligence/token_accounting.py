"""SCIE-02 token accounting: estimators and the provider-usage parser.

Rules (spec §9 SCIE-02, TE-1):

- Zero new dependencies. The conservative estimator wraps the existing
  ``security.budgets.estimate_input_tokens``; its fail-closed behaviour for
  unsupported (multimodal) requests is preserved, not relaxed.
- Provider-reported cache numbers are read from the provider's own usage
  object only. A missing field is ``None`` — never ``0``. A cache hit is
  never inferred from a hash, latency or prompt equality.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

from ..security.budgets import estimate_input_tokens

#: Provider names TE-1 recognises in a usage object.
CACHE_SOURCES: frozenset[str] = frozenset(
    {"anthropic", "openai", "google", "none", "unknown"}
)

_PROVIDERS: frozenset[str] = frozenset({"anthropic", "openai", "google"})


def _count(value: Any) -> int | None:
    """A non-negative int, or None. Anything else is unknown, never zero."""

    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


@dataclass(frozen=True)
class CacheUsage:
    """What one provider usage object says about cache, nothing more.

    ``cache_source`` names the provider whose fields were present
    (``anthropic``/``openai``/``google``), ``"none"`` when the provider
    reported usage without any cache fields, or ``"unknown"`` when nothing
    recognizable was present. Counts stay ``None`` when the provider did not
    report them.
    """

    cached_tokens: int | None
    cache_write_tokens: int | None
    cache_source: str


def parse_provider_cache_usage(usage: dict[str, Any] | None) -> CacheUsage | None:
    """Parse one provider ``usage`` object. ``None`` when there is no usage."""

    if not isinstance(usage, dict):
        return None
    anthropic_read = _count(usage.get("cache_read_input_tokens"))
    anthropic_write = _count(usage.get("cache_creation_input_tokens"))
    if anthropic_read is not None or anthropic_write is not None:
        return CacheUsage(anthropic_read, anthropic_write, "anthropic")
    details = usage.get("prompt_tokens_details")
    if isinstance(details, dict) and "cached_tokens" in details:
        return CacheUsage(_count(details.get("cached_tokens")), None, "openai")
    if "cachedContentTokenCount" in usage:
        return CacheUsage(_count(usage.get("cachedContentTokenCount")), None, "google")
    return CacheUsage(None, None, "none")


def summarize_cache_usage(
    parts: list[CacheUsage], *, allowed_sources: frozenset[str] | None = None
) -> CacheUsage:
    """Aggregate per-attempt cache usage into one record.

    Sums only known counts (at least one non-null); a segment with no known
    count stays ``None`` — never zero. The source is the recognized provider
    among parts that reported counts; all-``none`` stays ``none``; nothing
    recognizable is ``unknown``. Providers outside ``allowed_sources`` (the
    TE-1 config block) count as not reported.
    """

    if not parts:
        return CacheUsage(None, None, "unknown")
    usable = [
        p
        for p in parts
        if p.cache_source in _PROVIDERS
        and (allowed_sources is None or p.cache_source in allowed_sources)
    ]
    if not usable:
        # A recognized provider whose numbers were filtered by policy counts
        # as not reported ⇒ "none"; nothing recognizable at all ⇒ "unknown".
        saw_reporting = any(
            p.cache_source in _PROVIDERS or p.cache_source == "none" for p in parts
        )
        return CacheUsage(None, None, "none" if saw_reporting else "unknown")
    with_counts = [
        p
        for p in usable
        if p.cached_tokens is not None or p.cache_write_tokens is not None
    ]
    cached_values = [p.cached_tokens for p in with_counts if p.cached_tokens is not None]
    write_values = [
        p.cache_write_tokens for p in with_counts if p.cache_write_tokens is not None
    ]
    source = sorted(p.cache_source for p in with_counts)
    return CacheUsage(
        cached_tokens=sum(cached_values) if cached_values else None,
        cache_write_tokens=sum(write_values) if write_values else None,
        cache_source=source[0] if source else "none",
    )


class TokenEstimator(Protocol):
    """Estimate the input token count of a message list (SCIE-02)."""

    @property
    def name(self) -> str: ...
    def estimate(self, messages: list[dict[str, Any]]) -> int: ...


def _message_text(messages: list[dict[str, Any]]) -> str | None:
    """Flatten a message list to text, or None when the shape is unsupported.

    Mirrors the supported shape of ``security.budgets.estimate_input_tokens``
    (plain text content only) so the tokenizer never counts something the
    budget layer would refuse.
    """

    chunks: list[str] = []
    for message in messages:
        if not isinstance(message, dict):
            return None
        content = message.get("content")
        if isinstance(content, str):
            chunks.append(content)
        elif isinstance(content, list):
            for part in content:
                if not (isinstance(part, dict) and isinstance(part.get("text"), str)):
                    return None
                chunks.append(part["text"])
        elif content is not None:
            return None
        role = message.get("role")
        if isinstance(role, str):
            chunks.append(role)
    return "\n".join(chunks)


@lru_cache(maxsize=256)
def _resolve_encoding(model_id: str) -> Any | None:
    """The tiktoken encoding mapped to ``model_id``, or None — never a guess."""
    try:
        import importlib

        tiktoken = importlib.import_module("tiktoken")
        return tiktoken.encoding_for_model(model_id)
    except Exception:
        return None


def _tokenizer_model_id(model: str) -> str:
    """``provider/model`` (the litellm form) -> the model id a tokenizer maps."""
    candidate = model.strip()
    if "/" in candidate:
        candidate = candidate.rsplit("/", 1)[-1]
    return candidate


class TokenizerTokenEstimator:
    """Provider tokenizer when the model declares one (SCIE-02 deliverable).

    ``tiktoken`` ships with the existing litellm install (already in the
    tree's uv.lock) so this adds no new runtime dependency. The litellm
    ``provider/model`` form is reduced to the model id before lookup. A
    model with no tokenizer mapping (or a missing library, or an
    unsupported shape) returns ``None`` so the caller falls back to the
    conservative estimator — never a guessed encoding (review-r1 MEDIUM
    on PR #285 re-review).
    """

    def __init__(self, model: str) -> None:
        self.model = model
        self._model_id = _tokenizer_model_id(model)

    @property
    def name(self) -> str:
        return "provider_tokenizer"

    @property
    def available(self) -> bool:
        return _resolve_encoding(self._model_id) is not None

    def estimate(self, messages: list[dict[str, Any]]) -> int | None:
        text = _message_text(messages)
        if text is None:
            return None
        encoding = _resolve_encoding(self._model_id)
        if encoding is None:
            return None
        try:
            return len(encoding.encode(text))
        except Exception:
            return None


class ConservativeTokenEstimator:
    """Fallback estimator wrapping the existing budget estimator.

    Fail-closed is preserved: ``UnsupportedBudgetRequest`` (multimodal and
    other unsupported shapes) propagates unchanged — an estimate that cannot
    be made is an error, never a number.
    """

    @property
    def name(self) -> str:
        return "conservative"

    def estimate(self, messages: list[dict[str, Any]]) -> int:
        return estimate_input_tokens(messages)


class CascadingTokenEstimator:
    """The config's selection order: provider tokenizer, then fallback.

    ``provider_tokenizer_when_available`` + ``conservative`` are the §4.2
    defaults. Any gap (no model id, missing library, unsupported shape)
    falls through to the conservative estimator, which raises on
    unsupported shapes (fail-closed preserved).
    """

    def __init__(
        self,
        provider: TokenizerTokenEstimator | None = None,
        fallback: ConservativeTokenEstimator | None = None,
    ) -> None:
        self._provider = provider
        self._fallback = fallback or ConservativeTokenEstimator()

    @classmethod
    def from_config(cls, config: Any, model: str | None) -> CascadingTokenEstimator:
        estimator = getattr(config, "estimator", "provider_tokenizer_when_available")
        if estimator == "conservative" or model is None:
            return cls(None)
        provider = TokenizerTokenEstimator(model)
        if not provider.available:
            # No tokenizer mapping for this model: report conservative so
            # ``name`` never claims a tokenizer counted a fallback number.
            return cls(None)
        return cls(provider)

    @property
    def name(self) -> str:
        return "provider_tokenizer" if self._provider is not None else "conservative"

    def estimate(self, messages: list[dict[str, Any]]) -> int:
        if self._provider is not None:
            counted = self._provider.estimate(messages)
            if counted is not None:
                return counted
        return self._fallback.estimate(messages)

