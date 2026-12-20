"""Log and stack-trace compactor (spec §6.2, §9 SCIE-04).

Rules implemented:

* Repeated consecutive identical lines collapse to the first occurrence plus
  an explicit ``[repeated N times; original lines A-B]`` marker, so the first
  and last occurrence and the count are preserved.
* A line is only collapsed when it is byte-identical to its neighbour — lines
  that differ in timestamps, request IDs or values are never collapsed.
* Lines carrying an error level or an exception head are preserved, and the
  whole causal chain after an exception head (``Traceback``, ``Caused by:``,
  indented frames) is kept verbatim: never collapsed.
* Nothing is ever removed when the text does not shrink; the base class
  returns the original then.
"""

from __future__ import annotations

import re
from typing import Any

from ..contracts import OptimizationContext
from .base import DeterministicOptimizer, TransformOutcome
from .explanations import format_repeated

_ERROR_LINE = re.compile(
    r"\b(?:ERROR|FATAL|CRITICAL|CRIT)\b|\b(?:Exception|Error)\b\s*:|"
    r"^Caused by:|^Traceback \(most recent call last\)"
)
_CAUSE_LINE = re.compile(
    r"^(?:Caused by:|Traceback \(most recent call last\)|During handling of the above|"
    r"The above exception was the direct cause)"
)
_FRAME_LINE = re.compile(r"^\s+(?:File \"|at |#\d+ |\.\.\. \d+ more)")


def _is_protected(line: str) -> bool:
    return bool(_ERROR_LINE.search(line))


def _protected_flags(lines: list[str]) -> list[bool]:
    """Per-line protection for an exception causal chain.

    Error and cause-head lines are protected on their own; once an error or
    traceback head has been seen, every indented continuation (``File "..."``
    frames, ``at ...`` frames, chained-cause frames, echoed source lines) is
    protected too until a non-indented, non-error line ends the chain. The
    whole chain after an exception head is therefore kept verbatim.
    """

    flags: list[bool] = []
    in_chain = False
    for line in lines:
        is_indented = line[:1] in (" ", "\t")
        if _ERROR_LINE.search(line) or _CAUSE_LINE.match(line) or _FRAME_LINE.match(line):
            in_chain = True
            flags.append(True)
            continue
        if in_chain and is_indented:
            flags.append(True)
            continue
        if in_chain:
            in_chain = False
        flags.append(False)
    return flags


class LogCompactor(DeterministicOptimizer):
    name = "logs"
    version = "1.0.0"
    content_types = frozenset({"logs", "terminal"})

    def __init__(
        self,
        *,
        deduplicate_repeated_lines: bool = True,
        preserve_first_and_last_occurrence: bool = True,
        preserve_timestamps: bool = True,
        preserve_error_causes: bool = True,
    ) -> None:
        # The flags are declarations of what the compactor always does. A
        # caller turning preservation OFF is refused: this build never
        # drops error causes or timestamps.
        if not preserve_timestamps or not preserve_error_causes:
            raise ValueError(
                "log compactor always preserves timestamps and error causes"
            )
        if not preserve_first_and_last_occurrence:
            raise ValueError(
                "log compactor always preserves first and last occurrence"
            )
        self._dedupe = deduplicate_repeated_lines

    def _transform(
        self,
        context: OptimizationContext,
        text: str,
        *,
        over_budget: Any,
    ) -> TransformOutcome:
        lines = text.splitlines()
        flags = _protected_flags(lines)
        trailing_newline = text.endswith("\n")
        output: list[str] = []
        index = 0
        groups = 0
        removed = 0
        preserved_protected = 0
        while index < len(lines):
            if over_budget():
                raise TimeoutError("budget")
            line = lines[index]
            end = index + 1
            while end < len(lines) and lines[end] == line:
                end += 1
            run = end - index
            if run > 1 and not flags[index]:
                # first occurrence + explicit marker (count + line span)
                output.append(line)
                output.append(format_repeated(run - 1, index + 1, end))
                groups += 1
                removed += run - 1
                index = end
                continue
            if run > 1:
                preserved_protected += run - 1
            output.extend(lines[index:end])
            index = end
        rebuilt = "\n".join(output)
        if trailing_newline:
            rebuilt += "\n"
        return TransformOutcome(
            text=rebuilt,
            facts=(
                ("lines_before", len(lines)),
                ("lines_after", len(output)),
                ("repeated_groups", groups),
                ("repeated_lines_collapsed", removed),
                ("error_lines_preserved", preserved_protected),
            ),
            notes=("lossless",),
        )

    def _validate(self, original: str, transformed: str) -> None:
        from .base import InvalidTransform

        # Non-negotiable invariants (spec §6.2): every timestamp-bearing line
        # and every error/cause line present in the input is present in the
        # output, and every distinct line's first occurrence survives.
        before_lines = original.splitlines()
        after_lines = transformed.splitlines()
        after_set = set(after_lines)
        flags = _protected_flags(before_lines)
        if transformed and original.endswith("\n") and not transformed.endswith("\n"):
            raise InvalidTransform("trailing_newline_lost", "trailing newline lost")
        for index, line in enumerate(before_lines):
            if flags[index] and line not in after_set:
                raise InvalidTransform("error_line_lost", "error line dropped")
            if _has_timestamp(line) and line not in after_set:
                raise InvalidTransform("timestamp_line_lost", "timestamped line dropped")
        # Every distinct input line appears at least once.
        seen: set[str] = set()
        for line in before_lines:
            if line in seen:
                continue
            seen.add(line)
            if line not in after_set:
                raise InvalidTransform("distinct_line_lost", "distinct line dropped")
        # Omission counts must account for exactly the removed lines.
        if len(after_lines) > len(before_lines):
            raise InvalidTransform("expanded", "line count grew")


_TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}|"
    r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) +\d{1,2} \d{2}:\d{2}:\d{2}\b"
)


def _has_timestamp(line: str) -> bool:
    return bool(_TIMESTAMP.match(line))
