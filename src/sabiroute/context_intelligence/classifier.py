"""Content classification for observation (spec §3.1 inspector role).

Pure and deterministic: same input, same classification. It reads the request
shape only — never content semantics — and never mutates anything.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

#: The content types the phase-64 contracts recognise. Anything else is
#: ``unknown`` and lossy transforms must refuse it (§4.2 safety default).
CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "natural_language",
        "code",
        "json",
        "logs",
        "terminal",
        "diff",
        "tool_schema",
        "system_instructions",
        "multimodal",
        "unknown",
    }
)


@dataclass(frozen=True)
class Classification:
    content_type: str
    cache_sensitive: bool
    #: True when any non-text part (image, file) forces pass-through.
    multimodal: bool
    #: True when the scan stopped at the inspection budget mid-content;
    #: the reported type then covers only the parts that were read.
    truncated: bool = False


def _looks_like_json(text: str) -> bool:
    stripped = text.lstrip()
    return stripped[:1] in {"{", "["}


def _classify_text(text: str) -> str:
    if _looks_like_json(text):
        return "json"
    lines = text.splitlines()
    if len(lines) >= 5:
        stamped = sum(
            1 for line in lines if len(line) > 20 and line[:2].isdigit()
        )
        if stamped >= len(lines) // 2:
            return "logs"
    return "natural_language"


def classify_content(
    content: Any, *, over_budget: Callable[[], bool] | None = None
) -> Classification:
    """Classify one message ``content`` value. Never mutates its input.

    ``over_budget`` is checked inside the per-part loop (review-r1 MED on
    re-review): one huge message must not run past the inspection budget.
    """

    if isinstance(content, str):
        if over_budget is not None and over_budget():
            return Classification("unknown", True, False, truncated=True)
        return Classification(
            content_type=_classify_text(content), cache_sensitive=False, multimodal=False
        )
    if isinstance(content, list):
        # A chat-message content array: text parts plus typed parts. Tool
        # results and images make the request cache-sensitive.
        multimodal = False
        kinds: set[str] = set()
        for part in content:
            if over_budget is not None and over_budget():
                return Classification("unknown", True, multimodal, truncated=True)
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            if ptype in {"image", "image_url", "input_audio", "file"}:
                multimodal = True
            elif ptype in {"tool", "tool_schema", "function"}:
                # Tool *definitions* are schemas; tool *results* are payload
                # (review-r1 MED 6 on PR #284) and classify like their text.
                kinds.add("tool_schema")
            elif ptype == "tool_result":
                # Review-r1 LOW on re-review: nested blocks classify by
                # their text; unreadable shapes stay unknown, not logs.
                body = part.get("content")
                if isinstance(body, str):
                    kinds.add(_classify_text(body))
                elif isinstance(body, list):
                    for block in body:
                        # Review-r1 MED on re-review 2: the nested loop is
                        # checked against the budget too.
                        if over_budget is not None and over_budget():
                            return Classification(
                                "unknown", True, multimodal, truncated=True
                            )
                        if isinstance(block, dict) and isinstance(block.get("text"), str):
                            kinds.add(_classify_text(block["text"]))
                        else:
                            kinds.add("unknown")
                else:
                    kinds.add("unknown")
            elif isinstance(part.get("text"), str):
                kinds.add(_classify_text(part["text"]))
        if multimodal:
            return Classification("multimodal", cache_sensitive=True, multimodal=True)
        if "tool_schema" in kinds:
            return Classification("tool_schema", cache_sensitive=True, multimodal=False)
        merged = sorted(kinds - {"unknown"})
        if merged and len(merged) == 1:
            return Classification(merged[0], cache_sensitive=True, multimodal=False)
        return Classification("unknown", cache_sensitive=True, multimodal=False)
    if content is None:
        return Classification("unknown", cache_sensitive=False, multimodal=False)
    return Classification("unknown", cache_sensitive=True, multimodal=False)
