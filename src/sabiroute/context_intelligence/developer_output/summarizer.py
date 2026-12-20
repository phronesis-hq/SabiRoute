"""Reversible-lossy test-output summariser for SCIE-06 (phase 69, spec §6.3).

This is the one lossy transform of the Developer Output Optimizer. It is
only ever invoked through :func:`sabiroute.context_intelligence.recovery.lossy.run_with_recovery`:
the original stdout is stored first (encrypted, tenant-scoped, TTL-bound)
and the summary carries the recovery reference; if the store is unavailable
the original is returned unchanged.

Rules implemented:

* exit-code lines, error lines, failing test names, tracebacks and test
  totals are preserved verbatim — "never reduce a failed test run to
  'tests failed'";
* every other line is omitted and counted in an explicit omission marker;
* the result may only shrink; the invariants are re-checked in ``_validate``.
"""

from __future__ import annotations

import re
from typing import Any

from ..compression.base import DeterministicOptimizer, InvalidTransform, TransformOutcome
from ..contracts import LossClass

__all__ = ["TestOutputSummarizer"]

_EXIT_LINE = re.compile(
    r"^(?:exit code[: ]+-?\d+|exit status[: ]+-?\d+|\$\[? exit=\d+)"
    r"|^Process finished with exit code -?\d+"
    r"|^Command (?:exited with|failed with exit) code \d+"
)
_FAILING_TEST = re.compile(
    r"^(?:FAILED|ERROR|FAIL|XFAIL|XPASS)\b"
    r"|^(?:FAILURES?|ERRORS?)$"
    r"|^={3,}.*(?:FAILURES|ERRORS).*={3,}$"
    r"|^test\s+.*\.\.\.\s+FAILED"
    r"|^\s*--- FAIL\b"
    r"|^\s+\S+\.go:\d+"
    r"|^FAIL\s+\S+\s+[\d.]+s\b"
    # pytest node line: ``path/to/test_x.py::test_name FAILED [ 80%]``
    r"|^\S+::\S+\s+FAILED\b"
    # jest / vitest failure bullets (``✕``, ``×``, ``●``) — never passing ``✓``
    r"|^\s*[✕×✗●]\s"
    # Go panic / goroutine dump
    r"|^panic:|^\s*goroutine \d+"
    # Rust panic / assertion diagnostics
    r"|^thread '.*' panicked at"
    r"|^assertion .* failed"
    r"|^left:|^right:"
    r"|^note: run with"
    r"|^stack backtrace"
    # GoogleTest failure blocks
    r"|^\[\s*(?:FAILED|RUN)\s*\]"
    r"|:\s*Failure$"
    r"|^Expected:|^Actual:|^Which is:|^Value of:"
)
_TOTALS = re.compile(
    r"=+ .*\b(?:\d+ (?:passed|failed|errors?|skipped|xfailed|xpassed))"
    r"|^\d+ (?:passed|failed|errors?)"
    r"|Tests?:\s+.*\b(?:passed|failed)\b"
    r"|Test Suites?:.*\b(?:passed|failed)\b"
    r"|^test result: "
)
_ERROR_LINE = re.compile(
    r"\b(?:ERROR|FATAL|CRITICAL)\b|\b\w*(?:Error|Exception)\b\s*:|^Traceback\b|^Caused by:"
    r"|^thread '.*' panicked"
)
_ASSERTION_DETAIL = re.compile(r"^(?:E\s+\S|>\s|^\s+assert\b)")
#: Traceback / stack frames: Python ``File "...", line N`` and the indented
#: source/caret lines under it, ``at ...`` stack lines, and Node ``at`` frames.
_TRACEBACK_LINE = re.compile(
    r'^\s*File ".*", line \d+'
    r"|^Traceback \(most recent call last\)"
    r"|^\s{4,}\S"
    r"|^\s+at\s+\S"
    # Go panic stack: column-zero function frames (``pkg/a.List(0xc000)``)
    r"|^[\w./*()\[\]{}-]+\([^)]*\)$"
    r"|^created by \S+"
)


def _preserved(line: str) -> bool:
    return bool(
        _EXIT_LINE.search(line)
        or _FAILING_TEST.search(line)
        or _TOTALS.search(line)
        or _ERROR_LINE.search(line)
        or _ASSERTION_DETAIL.search(line)
        or _TRACEBACK_LINE.search(line)
    )


def required_diagnostic_lines(text: str) -> list[str]:
    """Every line a lossy summary must keep verbatim.

    Shared with the benchmark's correctness check so the summary and the
    check can never disagree about what is a diagnostic.
    """

    return [line for line in text.splitlines() if _preserved(line)]


class TestOutputSummarizer(DeterministicOptimizer):
    name = "developer_output_summary"
    version = "1.0.0"
    loss_class = LossClass.REVERSIBLE_LOSSY
    content_types = frozenset({"terminal", "logs"})
    recovery_compatibility_version = "1.0.0"

    def _transform(
        self,
        context: Any,
        text: str,
        *,
        over_budget: Any,
    ) -> TransformOutcome:
        lines = text.splitlines()
        trailing_newline = text.endswith("\n")
        kept: list[str] = []
        omitted = 0
        preserved = 0
        for line in lines:
            if over_budget():
                raise TimeoutError("budget")
            if _preserved(line):
                kept.append(line)
                preserved += 1
            else:
                omitted += 1
        kept.append(
            f"[developer_output: {omitted} non-failing lines omitted; "
            "original recoverable through the recovery reference]"
        )
        rebuilt = "\n".join(kept)
        if trailing_newline:
            rebuilt += "\n"
        return TransformOutcome(
            text=rebuilt,
            facts=(
                ("lines_before", len(lines)),
                ("lines_after", len(kept)),
                ("lines_omitted", omitted),
                ("failure_lines_preserved", preserved),
            ),
            notes=("reversible_lossy", "original stored in recovery before summarising"),
        )

    def _validate(self, original: str, transformed: str) -> None:
        after = set(transformed.splitlines())
        if original.endswith("\n") and not transformed.endswith("\n"):
            raise InvalidTransform("trailing_newline_lost", "trailing newline lost")
        for line in original.splitlines():
            if _preserved(line) and line not in after:
                raise InvalidTransform(
                    "preserved_line_lost", "exit/error/failing/total line dropped"
                )
        if len(transformed) >= len(original):
            raise InvalidTransform("not_reduced", "summary did not reduce content")
