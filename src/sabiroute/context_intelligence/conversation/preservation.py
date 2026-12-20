"""SCIE-10 important-fact preservation rules (spec §6.9, §9).

* system/developer instructions are protected and never summarised away;
* unresolved tasks, unresolved decisions and constraints are preserved;
* code identifiers, file paths and errors are preserved verbatim.
"""

from __future__ import annotations

import re
from typing import Any

from ..cache.prefix import has_cache_control

PROTECTED_ROLES = frozenset({"system", "developer"})
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "unresolved_task",
        re.compile(
            r"\b(TODO|FIXME|unresolved|open question|pending decision|not decided|"
            r"still to do|remaining task|follow[- ]up)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "decision",
        re.compile(r"\b(decided|decision|we will use|chosen|agreed to|approved)\b", re.I),
    ),
    (
        "constraint",
        re.compile(
            r"\b(must|never|must not|do not|don't|required|constraint|only use|"
            r"no new dependenc\w*|cannot|can't)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "error",
        re.compile(
            r"\b([A-Z][A-Za-z]*(Error|Exception)|Traceback \(most recent call last\)|"
            r"ERROR\b|FAILED\b|AssertionError)",
        ),
    ),
    (
        "path",
        re.compile(r"(?:[\w.\-]+/)+[\w.\-]+(?:\.[A-Za-z0-9]+)?"),
    ),
    (
        "identifier",
        re.compile(r"`[^`]+`|\b[a-z]+_[a-z0-9_]+\b|\b[a-z][a-zA-Z0-9]*[A-Z][a-zA-Z0-9]*\b"),
    ),
)


def message_text(message: Any) -> str:
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            str(block.get("text", ""))
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        ]
        return "\n".join(parts)
    return ""


def is_protected_message(message: dict[str, Any], index: int, last_breakpoint: int) -> bool:
    """True when this turn must reach the provider unchanged."""

    if message.get("role") in PROTECTED_ROLES:
        return True
    if has_cache_control(message):
        return True
    return index <= last_breakpoint


def extract_preserved_facts(message: dict[str, Any], *, index: int) -> list[dict[str, Any]]:
    """Facts that must survive compaction, quoted verbatim from the turn."""

    facts: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for line in message_text(message).splitlines():
        for sentence in _SENTENCE_BREAK.split(line.strip()):
            stripped = sentence.strip()
            if not stripped:
                continue
            for kind, pattern in _PATTERNS:
                if not pattern.search(stripped):
                    continue
                key = (kind, stripped)
                if key in seen:
                    continue
                seen.add(key)
                facts.append(
                    {
                        "kind": kind,
                        "turn_id": f"t{index}",
                        # The full matching sentence, verbatim and never
                        # truncated: a path, identifier or error is kept whole.
                        "text": stripped,
                    }
                )
    return facts
