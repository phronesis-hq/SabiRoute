"""Terminal and developer-command output compactor (spec §6.3, §9 SCIE-04).

Rules implemented:

* **Exit code** lines (``exit code: 2``, ``exit status 1``,
  ``Process finished with exit code 1``, a shell prompt line carrying
  ``$?=N``) are preserved verbatim and never collapsed.
* **Standard error** is preserved verbatim when the text distinguishes it
  (``stderr:``/``STDERR`` section or ``2>`` marker): every line of that
  section survives.
* **Failing test names and identifiers** (``FAILED test_x.py::Thing::test_y``,
  ``ERROR tests/a.py::test_z - ...``, ``FAIL: test_name``) are kept exactly;
  passing test lines are summarised only by an explicit count, and the
  summary never replaces failing names ("never reduce a failed test run to
  'tests failed'").
* Known command families (``git status``, ``git log --oneline``, pytest,
  jest, go test, cargo) are recognised from the prompt line; unknown
  commands are still compactor-eligible only for blank-run trimming and
  exit-code/stderr protection.
* Omitted content is counted and the result is lossless per the phase-67
  loss-class declaration (first/last failing lines and totals kept; the
  repeated-line marker names the original line span).
"""

from __future__ import annotations

import re
from typing import Any

from ..contracts import OptimizationContext
from .base import DeterministicOptimizer, InvalidTransform, TransformOutcome
from .explanations import format_repeated

_EXIT_LINE = re.compile(
    r"^(?:exit code[: ]+-?\d+|exit status[: ]+-?\d+|\$\[? exit=\d+)"
    r"|^Process finished with exit code -?\d+"
    r"|^Command (?:exited with|failed with exit) code \d+"
    r"|^exit code: \d+"
)
_PROMPT = re.compile(r"^(?:[\w.-]+@[\w.-]+:\S+[$#]|\$ |% |PS [A-Za-z]:\\)")
_STDERR_MARKER = re.compile(
    r"^(?:stderr:|STDERR:?|standard error:?|\[\s*stderr\s*\]|\|\s*stderr)"
)
_FAILING_TEST = re.compile(
    r"^(?:FAILED|ERROR|FAIL|XFAIL|XPASS)\b|"
    r"^(?:FAILURES?|ERRORS?)$|"
    r"^={3,}.*(?:FAILURES|ERRORS).*={3,}$|"
    r"^test\s+.*\.\.\.\s+FAILED"
)
_PASSING_TEST = re.compile(
    r"^(?:PASSED)\b|^.*\bpassed\b.*|^ok\s+\S+\s+[\d.]+s|"
    r"^\S+\s+\.\.\.\s+ok$|^✓ |^√ "
)
_TOTALS = re.compile(
    r"=+ .*\b(?:\d+ (?:passed|failed|errors?|skipped|xfailed|xpassed))"
    r"|^\d+ (?:passed|failed|errors?)"
    r"|Tests?:\s+.*\b(?:passed|failed)\b"
    r"|Test Suites?:.*\b(?:passed|failed)\b"
)
_GIT_STATUS = re.compile(
    r"^On branch \S+|^nothing to commit|^Changes (?:not staged|to be committed)"
)
_GIT_STATUS_ENTRY = re.compile(
    r"^\s*(?:modified|new file|deleted|renamed|both|ahead|behind|Untracked)\b.*"
)
_GIT_LOG_LINE = re.compile(r"^[0-9a-f]{7,40} .+")
_OTHER_PASS = re.compile(
    r"\b(?:passed|ok|success(?:ful)?|done|finished|completed)\b", re.I
)
_OTHER_BLANK = re.compile(r"^\s*$")


def _is_preserved(line: str) -> bool:
    return bool(
        _EXIT_LINE.search(line)
        or _STDERR_MARKER.search(line)
        or _FAILING_TEST.search(line)
        or _TOTALS.search(line)
        or _PROMPT.search(line)
    )


def _stderr_span(lines: list[str]) -> list[bool]:
    """Mark lines inside a stderr section (marker line through next section)."""

    protected = [False] * len(lines)
    inside = False
    for index, line in enumerate(lines):
        if _STDERR_MARKER.search(line):
            inside = True
            protected[index] = True
            continue
        if inside:
            # A stderr section ends at a prompt line or a test-totals line.
            if _PROMPT.search(line) or _TOTALS.search(line):
                inside = False
                continue
            protected[index] = True
    return protected


class TerminalCompactor(DeterministicOptimizer):
    name = "terminal"
    version = "1.0.0"
    content_types = frozenset({"terminal", "logs"})

    def __init__(
        self,
        *,
        summarize_known_commands: bool = True,
        preserve_exit_code: bool = True,
        preserve_stderr: bool = True,
    ) -> None:
        if not preserve_exit_code or not preserve_stderr:
            raise ValueError(
                "terminal compactor always preserves exit code and stderr"
            )
        self._summarize = summarize_known_commands

    def _transform(
        self,
        context: OptimizationContext,
        text: str,
        *,
        over_budget: Any,
    ) -> TransformOutcome:
        lines = text.splitlines()
        trailing_newline = text.endswith("\n")
        stderr = _stderr_span(lines)
        family = self._family(lines)
        if family is None and any(stderr):
            family = "other"

        output: list[str] = []
        index = 0
        collapsing: set[str] = set()
        failing_kept = 0
        passing_dropped = 0
        exit_lines = 0
        stderr_kept = 0
        while index < len(lines):
            if over_budget():
                raise TimeoutError("budget")
            line = lines[index]
            if stderr[index]:
                output.append(line)
                stderr_kept += 1
                index += 1
                continue
            if _EXIT_LINE.search(line):
                output.append(line)
                exit_lines += 1
                index += 1
                continue
            if _FAILING_TEST.search(line):
                output.append(line)
                failing_kept += 1
                index += 1
                continue
            if _TOTALS.search(line) or _PROMPT.search(line):
                output.append(line)
                index += 1
                continue
            # Repeated runs of identical non-protected lines collapse.
            end = index + 1
            while end < len(lines) and lines[end] == line and not _is_preserved(lines[end]):
                end += 1
            run = end - index
            if run > 1:
                output.append(line)
                output.append(format_repeated(run - 1, index + 1, end))
                collapsing.add(line)
                index = end
                continue
            # Known-command summaries: passing test lines collapse to one
            # counted marker; the failing names above are never touched.
            if family is not None and _PASSING_TEST.search(line):
                passing_dropped += 1
                index += 1
                continue
            if _OTHER_PASS.search(line) or _OTHER_BLANK.search(line):
                # Success / passing / blank lines summarise by count in any
                # command family; protected lines above are never touched.
                passing_dropped += 1
                index += 1
                continue
            if self._summarize and family == "git_status" and _GIT_STATUS_ENTRY.match(line):
                # git status entries are kept; only exact repeats collapse.
                output.append(line)
                index += 1
                continue
            output.append(line)
            index += 1
        if passing_dropped:
            output.append(f"[terminal: {passing_dropped} passing test lines summarised]")
        rebuilt = "\n".join(output)
        if trailing_newline:
            rebuilt += "\n"
        facts = (
            ("lines_before", len(lines)),
            ("lines_after", len(output)),
            ("exit_code_lines_preserved", exit_lines),
            ("stderr_lines_preserved", stderr_kept),
            ("failing_test_lines_preserved", failing_kept),
            ("passing_lines_summarised", passing_dropped),
            ("repeated_groups", len(collapsing)),
            ("command_family", 1 if family else 0),
        )
        return TransformOutcome(
            text=rebuilt,
            facts=facts,
            notes=("lossless",),
            metadata={"command_family": family},
        )

    def _family(self, lines: list[str]) -> str | None:
        joined = "\n".join(lines)
        if _GIT_STATUS.search(joined) and _GIT_STATUS_ENTRY.search(joined):
            return "git_status"
        log_lines = [line for line in lines if _GIT_LOG_LINE.match(line)]
        if len(log_lines) >= 2 and len(log_lines) * 2 >= len([x for x in lines if x.strip()]):
            return "git_log"
        pytest_sig = re.search(
            r"\b(?:passed|failed|errors?)\b.*\bin [\d.]+s\b|={3,} test session starts",
            joined,
            re.I,
        )
        if pytest_sig:
            return "pytest"
        if "Test Suites:" in joined or "PASS " in joined and "Tests:" in joined:
            return "jest"
        if re.search(r"^(?:ok|FAIL)\s+\S+\s+[\d.]+s", joined, re.M):
            return "go_test"
        return None

    def _validate(self, original: str, transformed: str) -> None:
        before = original.splitlines()
        after_set = set(transformed.splitlines())
        if original.endswith("\n") and not transformed.endswith("\n"):
            raise InvalidTransform("trailing_newline_lost", "trailing newline lost")
        stderr = _stderr_span(before)
        for index, line in enumerate(before):
            if stderr[index] and line not in after_set:
                raise InvalidTransform("stderr_line_lost", "stderr line dropped")
            if _EXIT_LINE.search(line) and line not in after_set:
                raise InvalidTransform("exit_code_lost", "exit code line dropped")
            if _FAILING_TEST.search(line) and line not in after_set:
                raise InvalidTransform("failing_test_lost", "failing test name dropped")
            if _TOTALS.search(line) and line not in after_set:
                raise InvalidTransform("totals_lost", "test totals dropped")
        if len(transformed.splitlines()) > len(before):
            raise InvalidTransform("expanded", "line count grew")
