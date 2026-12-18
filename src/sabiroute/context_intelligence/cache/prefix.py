"""Stable prefix representation for prompt-cache alignment (TE-2).

Pure helpers over chat ``messages`` lists. Nothing here edits message
content: ordering only moves whole system messages that provably follow a
non-system message, breakpoints are metadata copies, and the protected
prefix end is the single authority shared with R6.4 compression.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

#: Canonical prompt-cache order (spec TE-2 sample config).
CANONICAL_ORDER: tuple[str, ...] = ("system", "tools", "context", "conversation")

#: Roles that form the stable blocks: system prompt, then developer context.
STABLE_ROLES: tuple[str, ...] = ("system", "developer")
_CONTEXT_ROLES = frozenset({"developer"})

_EPHEMERAL = {"type": "ephemeral"}


def has_cache_control(message: Any) -> bool:
    """True when a message carries a provider ``cache_control`` marker."""
    if not isinstance(message, dict):
        return False
    if "cache_control" in message:
        return True
    content = message.get("content")
    if isinstance(content, list):
        return any(
            isinstance(block, dict) and "cache_control" in block for block in content
        )
    return False


def protected_prefix_end(messages: list[dict[str, Any]]) -> int:
    """Index of the last message carrying ``cache_control``; -1 when none.

    Every message at or before this index is part of the cached prefix and
    must reach the provider unchanged (R6.4 protected set, TE-2 guard).
    """
    end = -1
    for index, message in enumerate(messages):
        if has_cache_control(message):
            end = index
    return end


def content_is_multimodal(message: dict[str, Any]) -> bool:
    """True when a content array holds any non-text block."""
    content = message.get("content")
    if isinstance(content, list):
        return any(
            isinstance(block, dict) and block.get("type") != "text"
            for block in content
        )
    return False


def canonicalize_order(
    messages: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool]:
    """Move system messages to the front when they provably trail a turn.

    Returns ``(messages, reordered)``. A list that is already in canonical
    order is returned as a fresh list with ``reordered=False``; any other
    arrangement is left exactly as supplied.
    """
    first_non_system = next(
        (i for i, m in enumerate(messages) if m.get("role") != "system"), None
    )
    if first_non_system is None:
        return list(messages), False
    if not any(m.get("role") == "system" for m in messages[first_non_system:]):
        return list(messages), False
    systems = [m for m in messages if m.get("role") == "system"]
    rest = [m for m in messages if m.get("role") != "system"]
    return systems + rest, True


def stable_block_ends(
    messages: list[dict[str, Any]],
    volatile_indices: frozenset[int] = frozenset(),
) -> list[int]:
    """End indices of the leading stable blocks (system run, then context run).

    A breakpoint sits on the last message of each block, backing off any
    volatile index (e.g. a system message whose content is about to receive
    injected memory) so a breakpoint never covers volatile content.
    """
    ends: list[int] = []
    cursor = 0
    for role in STABLE_ROLES:
        start = cursor
        while cursor < len(messages) and messages[cursor].get("role") == role:
            cursor += 1
        end = cursor - 1
        while end >= start and end in volatile_indices:
            end -= 1
        if end >= start and not any(
            content_is_multimodal(messages[i]) for i in range(start, cursor)
        ):
            ends.append(end)
    return ends


def attach_breakpoint(message: dict[str, Any]) -> dict[str, Any]:
    """A copy with ``cache_control`` on the last text block (or the message)."""
    copied = dict(message)
    content = copied.get("content")
    if isinstance(content, list):
        blocks = [dict(b) if isinstance(b, dict) else b for b in content]
        attached = False
        for block in reversed(blocks):
            if isinstance(block, dict) and block.get("type") == "text":
                block["cache_control"] = dict(_EPHEMERAL)
                attached = True
                break
        if not attached:
            copied["cache_control"] = dict(_EPHEMERAL)
        copied["content"] = blocks
        return copied
    copied["cache_control"] = dict(_EPHEMERAL)
    return copied


def strip_breakpoints(message: dict[str, Any]) -> dict[str, Any]:
    """Digest content, never our own breakpoint metadata."""
    if not has_cache_control(message):
        return message
    copied = dict(message)
    copied.pop("cache_control", None)
    content = copied.get("content")
    if isinstance(content, list):
        copied["content"] = [
            {k: v for k, v in b.items() if k != "cache_control"}
            if isinstance(b, dict)
            else b
            for b in content
        ]
    return copied


def _sha(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class PrefixSnapshot:
    digest: str
    system_sha: str
    tools_sha: str
    context_sha: str
    order_signature: tuple[str, ...]


def prefix_snapshot(
    messages: list[dict[str, Any]], *, tools: Any = None
) -> PrefixSnapshot:
    """Digest of the stable prefix: system, tools, static context, role order.

    The conversation itself is excluded by construction — a new user turn is
    not prefix drift. Breakpoint metadata is stripped before hashing so the
    digest is idempotent across alignment passes.
    """
    end = protected_prefix_end(messages)
    if end < 0:
        ends = stable_block_ends(messages)
        end = ends[-1] if ends else -1
    prefix = [strip_breakpoints(m) for m in messages[: end + 1]]
    system = [m for m in prefix if m.get("role") == "system"]
    context = [m for m in prefix if m.get("role") in _CONTEXT_ROLES]
    signature = tuple(str(m.get("role")) for m in prefix)
    system_sha = _sha(system)
    tools_sha = _sha(tools if tools is not None else [])
    context_sha = _sha(context)
    digest = _sha(
        {
            "system": system_sha,
            "tools": tools_sha,
            "context": context_sha,
            "order": list(signature),
        }
    )
    return PrefixSnapshot(
        digest=digest,
        system_sha=system_sha,
        tools_sha=tools_sha,
        context_sha=context_sha,
        order_signature=signature,
    )
