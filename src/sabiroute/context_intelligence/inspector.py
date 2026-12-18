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
    #: The content types seen, sorted; empty when nothing was inspected.
    content_types: tuple[str, ...] = field(default_factory=tuple)


def _content_size(content: Any) -> int:
    if content is None:
        return 0
    if isinstance(content, str):
        return len(content.encode("utf-8"))
    return len(repr(content).encode("utf-8"))


def inspect_request(
    settings: ContextIntelligenceSettings,
    messages: list[dict[str, Any]],
    *,
    request_id: str | None = None,
    _clock: Callable[[], float] = time.perf_counter,
) -> InspectionReport:
    """Inspect message payloads. Pure: same input, same report, no mutation."""

    started = _clock()
    segments: list[SegmentInspection] = []
    total = 0
    for index, message in enumerate(messages):
        content = message.get("content") if isinstance(message, dict) else None
        role = message.get("role") if isinstance(message, dict) else None
        classification = classify_content(content)
        size = _content_size(content)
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
        over_budget=elapsed_ms > settings.budgets.max_inspection_ms,
        content_types=tuple(
            sorted({s.classification.content_type for s in segments})
        ),
    )
