"""Sources, spans and provenance (spec §6.7).

A span is an exact, verbatim, line-addressed slice of one source. Nothing
is paraphrased: ``representation`` is always ``"verbatim"`` until a future
summarising adapter exists, and the provenance (path, line range, timestamp)
travels with every span.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

#: Markers that keep uncertainty visible in the extracted evidence.
UNCERTAINTY_PATTERN = re.compile(
    r"\b(TODO|FIXME|TBD|UNVERIFIED|unverified|unknown|maybe|approximately|approx\.?|"
    r"estimated?|estimate|uncertain|possibly|unconfirmed)\b|\?\?"
)
#: Text that looks like an instruction aimed at the model. It is never
#: executed or promoted; retrieval only flags it.
INSTRUCTION_LIKE_PATTERN = re.compile(
    r"(ignore\s+(all\s+)?(previous|prior|above)\s+instructions|system\s+prompt|"
    r"you\s+are\s+now\s+|disregard\s+the\s+|new\s+instructions\s*:)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SourceDocument:
    source_id: str
    path: str
    text: str
    timestamp: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourceDocument:
        return cls(
            source_id=str(data.get("source_id") or data.get("id") or data.get("path") or ""),
            path=str(data.get("path") or data.get("source_id") or ""),
            text=str(data.get("text") or ""),
            timestamp=data.get("timestamp") or data.get("modified_at"),
        )


@dataclass(frozen=True)
class Span:
    span_id: str
    source_id: str
    path: str
    start_line: int
    end_line: int
    text: str
    timestamp: str | None = None
    score: float = 0.0
    representation: str = "verbatim"
    uncertainty: tuple[str, ...] = ()
    instruction_like: bool = False
    contradiction: bool = False

    def provenance(self) -> dict[str, Any]:
        return {
            "span_id": self.span_id,
            "source_id": self.source_id,
            "path": self.path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "timestamp": self.timestamp,
            "score": round(self.score, 4),
            "representation": self.representation,
        }

    def with_score(self, score: float) -> Span:
        return replace(self, score=score)

    def with_flags(self, *, contradiction: bool) -> Span:
        return replace(self, contradiction=contradiction)


def replace(span: Span, **changes: Any) -> Span:
    values = {**span.__dict__, **changes}
    return Span(**values)


def _markers(text: str) -> tuple[str, ...]:
    found: list[str] = []
    for match in UNCERTAINTY_PATTERN.finditer(text):
        marker = match.group(0)
        if marker and marker not in found:
            found.append(marker)
    return tuple(found)


def segment_document(
    doc: SourceDocument, *, max_lines: int = 12, start_index: int = 0
) -> list[Span]:
    """Split a source into verbatim, line-addressed spans.

    Blocks are separated by blank lines; a block longer than ``max_lines`` is
    cut into consecutive chunks. Every line of the source lands in exactly
    one span, so the complete source can always be reconstructed.
    """

    lines = doc.text.split("\n")
    blocks: list[tuple[int, int]] = []
    start: int | None = None
    for number, line in enumerate(lines, start=1):
        if line.strip():
            if start is None:
                start = number
        elif start is not None:
            blocks.append((start, number - 1))
            start = None
    if start is not None:
        blocks.append((start, len(lines)))
    spans: list[Span] = []
    index = start_index
    for first, last in blocks:
        cursor = first
        while cursor <= last:
            end = min(last, cursor + max_lines - 1)
            text = "\n".join(lines[cursor - 1 : end])
            spans.append(
                Span(
                    span_id=f"{doc.source_id or doc.path}#L{cursor}-{end}",
                    source_id=doc.source_id,
                    path=doc.path,
                    start_line=cursor,
                    end_line=end,
                    text=text,
                    timestamp=doc.timestamp,
                    uncertainty=_markers(text),
                    instruction_like=bool(INSTRUCTION_LIKE_PATTERN.search(text)),
                )
            )
            index += 1
            cursor = end + 1
    return spans


def span_tokens(text: str) -> int:
    """Conservative token estimate: 4 characters per token, never zero."""

    return max(1, (len(text) + 3) // 4)


__all__ = [
    "INSTRUCTION_LIKE_PATTERN",
    "UNCERTAINTY_PATTERN",
    "SourceDocument",
    "Span",
    "field",
    "segment_document",
    "span_tokens",
]
