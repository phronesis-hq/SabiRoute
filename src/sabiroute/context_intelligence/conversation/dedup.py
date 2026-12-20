"""SCIE-10 duplicate-context detection across conversation turns.

Exact duplicates after the protected cache prefix are elided in place: the
later copy is replaced by a labelled reference to the retained turn. This is
lossless — the identical content is still present at the retained turn — and
reuses the canonical identity from ``compression.deduplicator``.
"""

from __future__ import annotations

import json
from typing import Any

from ..compression.deduplicator import _canonical
from ..retrieval.spans import span_tokens

STUB_LABEL = "[DUPLICATE of turn {turn_id} — identical content elided; lossless reference]"


def turn_id(index: int) -> str:
    return f"t{index}"


def content_key(message: dict[str, Any]) -> str:
    """Canonical identity of a message's role and content."""

    return _canonical({"role": message.get("role"), "content": message.get("content")})


def find_duplicate_turns(
    messages: list[dict[str, Any]],
    *,
    start_index: int = 0,
    immutable: frozenset[int] = frozenset(),
) -> list[dict[str, Any]]:
    """Return ``[{turn_id, duplicate_of}]`` for duplicates at index >= start_index.

    ``start_index`` is one past the last ``cache_control`` breakpoint, so the
    cached prefix is never rewritten; indices in ``immutable`` are skipped too.
    """

    seen: dict[str, str] = {}
    manifest: list[dict[str, Any]] = []
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            continue
        key = content_key(message)
        first = seen.get(key)
        if first is None:
            seen[key] = turn_id(index)
            continue
        if index >= start_index and index not in immutable:
            stub = dict(message)
            stub["content"] = STUB_LABEL.format(turn_id=first)
            original_cost = span_tokens(json.dumps(message, ensure_ascii=False, sort_keys=True))
            stub_cost = span_tokens(json.dumps(stub, ensure_ascii=False, sort_keys=True))
            if stub_cost < original_cost:
                manifest.append({"turn_id": turn_id(index), "duplicate_of": first})
    return manifest


def apply_dedup(
    messages: list[dict[str, Any]], manifest: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Return a new list where each duplicate turn is a labelled stub."""

    by_index = {int(m["turn_id"][1:]): m["duplicate_of"] for m in manifest}
    out: list[dict[str, Any]] = []
    for index, message in enumerate(messages):
        if index in by_index:
            stub = dict(message)
            stub["content"] = STUB_LABEL.format(turn_id=by_index[index])
            out.append(stub)
        else:
            out.append(dict(message))
    return out
