"""Observe-only request inspector (spec §9 SCIE-01, §4.3 observe mode).

Side-effect-free: the inspector reads a payload and returns a report. It never
mutates the payload, never emits anything and never calls a provider. The
inspection time budget (``budgets.max_inspection_ms``) is enforced as a soft
bound: an over-budget inspection is reported, not raised into the request
path — observe must never change behaviour.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .classifier import Classification, classify_content
from .config import ContextIntelligenceSettings


@dataclass(frozen=True)
class SegmentInspection:
    index: int
    role: str | None
    classification: Classification
    size_bytes: int


@dataclass(frozen=True)
class InspectionReport:
    request_id: str | None
    segments: tuple[SegmentInspection, ...]
    total_bytes: int
    inspection_ms: float
    over_budget: bool
    #: True when the scan stopped early at ``max_inspection_ms`` (review-r1
    #: MED 7 on PR #284): coverage is partial and must be reported as such.
    truncated: bool = False
    #: The content types seen, sorted; empty when nothing was inspected.
    content_types: tuple[str, ...] = field(default_factory=tuple)


#: Fixed byte estimate for a non-text part (review-r1 MED7 on re-review 3:
#: the size pass must never repr arbitrary objects — that step was the
#: unbounded one). Upgrade only if reports need exact bytes.
NON_TEXT_PART_SIZE_BYTES = 64


def _part_size(part: Any) -> int:
    """Bounded per-part size: text measures real bytes; nested tool_result
    content is walked iteratively (review-r1 LOW on PR #285 re-review: no
    recursion, so any nesting depth is safe); everything else is the fixed
    estimate (never repr)."""

    total = 0
    stack: list[Any] = [part]
    while stack:
        current = stack.pop()
        if isinstance(current, str):
            total += len(current.encode("utf-8"))
        elif isinstance(current, dict):
            text = current.get("text")
            if isinstance(text, str):
                # Phase-64 carry-forward (review-r1 LOW on PR #284).
                total += len(text.encode("utf-8"))
            elif current.get("type") == "tool_result":
                body = current.get("content")
                if isinstance(body, str):
                    total += len(body.encode("utf-8"))
                elif isinstance(body, list):
                    stack.extend(body)
                else:
                    total += NON_TEXT_PART_SIZE_BYTES
            else:
                total += NON_TEXT_PART_SIZE_BYTES
        else:
            total += NON_TEXT_PART_SIZE_BYTES
    return total


def _content_size(content: Any) -> int:
    """Bounded size estimate: exact for text, fixed for non-text parts."""

    if content is None:
        return 0
    if isinstance(content, str):
        return len(content.encode("utf-8"))
    if isinstance(content, list):
        return sum(_part_size(part) for part in content)
    # shortcut: one fixed estimate per non-text value, exact bytes when
    # reported by the caller; upgrade if reports need exact bytes.
    return NON_TEXT_PART_SIZE_BYTES


def inspect_request(
    settings: ContextIntelligenceSettings,
    messages: list[dict[str, Any]],
    *,
    request_id: str | None = None,
    _clock: Callable[[], float] = time.perf_counter,
) -> InspectionReport:
    """Inspect message payloads. Pure: same input, same report, no mutation."""

    started = _clock()
    budget_seconds = settings.budgets.max_inspection_ms / 1000.0
    segments: list[SegmentInspection] = []
    total = 0
    truncated = False
    for index, message in enumerate(messages):
        # Early stop (review-r1 MED 7): the budget is checked during the
        # scan, not only after it. Partial coverage is reported, never
        # silently presented as full inspection.
        if segments and (_clock() - started) > budget_seconds:
            truncated = True
            break
        content = message.get("content") if isinstance(message, dict) else None
        role = message.get("role") if isinstance(message, dict) else None
        classification = classify_content(
            content,
            over_budget=lambda: (_clock() - started) > budget_seconds,
        )
        if classification.truncated:
            truncated = True
            break
        # Review-r1 MED on re-review 2: the deadline is also checked before
        # the (potentially expensive) size pass, so one huge message cannot
        # run the budget over in repr() alone.
        if (_clock() - started) > budget_seconds:
            truncated = True
            break
        size = _content_size(content)
        if (_clock() - started) > budget_seconds:
            # Review-r1 MED7 on re-review 3: even the bounded size step is
            # inside the deadline — an overrun breaks out, marked truncated,
            # without appending a half-measured segment.
            truncated = True
            break
        total += size
        segments.append(
            SegmentInspection(
                index=index,
                role=str(role) if role is not None else None,
                classification=classification,
                size_bytes=size,
            )
        )
    elapsed_ms = (_clock() - started) * 1000.0
    return InspectionReport(
        request_id=request_id,
        segments=tuple(segments),
        total_bytes=total,
        inspection_ms=elapsed_ms,
        over_budget=truncated or elapsed_ms > settings.budgets.max_inspection_ms,
        truncated=truncated,
        content_types=tuple(
            sorted({s.classification.content_type for s in segments})
        ),
    )
