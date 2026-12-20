"""SCIE-10 context budget policy (spec §6.9, BudgetsConfig).

Model- and provider-specific context windows cap the conversation budget, and
compaction only ever selects turns after the last ``cache_control``
breakpoint (never system/developer turns, never the recent tail).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from ..retrieval.spans import span_tokens

DEFAULT_CONTEXT_WINDOW = 128_000
PROVIDER_CONTEXT_WINDOWS: dict[str, int] = {
    "anthropic": 200_000,
    "openai": 128_000,
    "google": 1_000_000,
    "bedrock": 200_000,
    "vertex": 200_000,
}


def model_context_window(
    provider: str | None,
    model: str | None,
    overrides: Mapping[str, int] | None = None,
) -> int:
    """Context window for ``provider``/``model``; explicit overrides win."""

    overrides = overrides or {}
    if provider and model:
        key = f"{provider}/{model}"
        if overrides.get(key):
            return int(overrides[key])
    if model and overrides.get(model):
        return int(overrides[model])
    if provider and overrides.get(provider):
        return int(overrides[provider])
    if provider:
        return PROVIDER_CONTEXT_WINDOWS.get(provider.lower(), DEFAULT_CONTEXT_WINDOW)
    return DEFAULT_CONTEXT_WINDOW


def effective_budget(
    provider: str | None,
    model: str | None,
    *,
    budget_tokens: int | None = None,
    reserve_tokens: int = 0,
    overrides: Mapping[str, int] | None = None,
) -> int:
    """The smaller of the requested budget and the model window minus reserve."""

    window = model_context_window(provider, model, overrides)
    usable = max(1, window - max(0, reserve_tokens))
    requested = budget_tokens if budget_tokens is not None else usable
    return max(1, min(int(requested), usable))


def message_tokens(message: Any) -> int:
    """Deterministic conservative token estimate for one message."""

    encoded = json.dumps(message, ensure_ascii=False, sort_keys=True, default=str)
    return span_tokens(encoded)


def conversation_tokens(messages: list[dict[str, Any]]) -> int:
    return sum(message_tokens(m) for m in messages)


def eligible_indices(
    messages: list[dict[str, Any]],
    *,
    protected: frozenset[int],
    keep_recent_turns: int,
) -> list[int]:
    """Compactable indices, oldest first (prefix/role-protected and recent tail excluded)."""

    tail_start = len(messages) - max(0, keep_recent_turns)
    return [
        index for index in range(len(messages)) if index < tail_start and index not in protected
    ]


def plan_compaction(
    messages: list[dict[str, Any]],
    *,
    budget_tokens: int,
    protected: frozenset[int],
    keep_recent_turns: int,
) -> list[int]:
    """Initial source-turn plan, oldest first.

    This is only the starting estimate: the service re-measures the candidate
    output including summary overhead and extends the plan until the delivered
    conversation fits or no eligible turn remains.
    """

    total = conversation_tokens(messages)
    if total <= budget_tokens:
        return []
    planned: list[int] = []
    for index in eligible_indices(
        messages, protected=protected, keep_recent_turns=keep_recent_turns
    ):
        if total <= budget_tokens:
            break
        total -= message_tokens(messages[index])
        planned.append(index)
    return planned
