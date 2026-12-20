"""Spec §6.3 required output fields carried by the transform record.

The integration contract's ``transform_record`` carries, for every command:

* the secret-redacted command and arguments;
* the exit code;
* the stdout / stderr distinction (digests, byte counts, ``stderr_verbatim``);
* error and warning details (the matching lines, capped);
* file paths and line numbers (``path`` + optional ``line``, capped);
* test totals and failing test names;
* the recovery reference for omitted content (``None`` when nothing lossy was
  done).

Only these extracted details are carried — never the whole output text.
"""

from __future__ import annotations

import re
from typing import Any

from .redaction import redact_text

__all__ = ["MAX_ITEMS", "extract_fields"]

MAX_ITEMS = 40

_ERROR_LINE = re.compile(
    r"\b(?:ERROR|FATAL|CRITICAL)\b|\b\w*(?:Error|Exception)\b\s*:|\berror(?:\[[A-Z0-9]+\])?:"
    r"|\bError\b|^Traceback\b|^E\s+\S|^\s*FAILED\b|^\s*FAIL\b|^\s*--- FAIL\b|^\s*[✕×]\s"
    r"|\w+\.go:\d+|^test\s+.*\.\.\.\s+FAILED|^Caused by:|^FAILURES?$|\b\d+ errors?\b"
    r"|^panic:|^\s*goroutine \d+|panicked at|^\s*[✕×✗●]\s"
)
_WARNING_LINE = re.compile(r"\bWARN(?:ING)?\b|\bwarning:|\bWarning\b|^warn\(|^\[warn\]")
_FILE_REF = re.compile(
    r"(?P<path>(?:[A-Za-z]:)?[\w./\\-]+\.(?:py|pyi|js|mjs|cjs|ts|tsx|jsx|go|rs|java|kt"
    r"|c|cc|cpp|h|hpp|rb|php|cs|swift|md|json|ya?ml|toml|sh|sql|css|html|vue|svelte))"
    r"(?:[:\(](?P<line>\d+)(?::\d+|\):?)?)?"
)
_TOTALS_LINE = re.compile(
    r"\b\d+ (?:passed|failed|skipped|errors?|xfailed|xpassed)\b"
    r"|^Tests?:\s|^Test Suites:\s|^test result:\s|^(?:ok|FAIL)\s+\S+\s+[\d.]+s\b"
)
_TRACEBACK_REF = re.compile(r'File "(?P<path>[^"]+)", line (?P<line>\d+)')
_FAILED_NODE = re.compile(r"^(?:FAILED|ERROR)\s+(\S+)")
_PYTEST_FAILED_LINE = re.compile(r"^(\S+::\S+)\s+FAILED\b")
_FAIL_GO = re.compile(r"^--- FAIL:\s*(\S+)")
_FAIL_JEST = re.compile(r"^\s*FAIL\s+(\S+)")
#: Vitest node line: ``FAIL  test/foo.test.ts > suite > test name``.
_VITEST_FAIL = re.compile(r"^\s*FAIL\s+(\S+)\s+>\s+(.+?)\s*$")
#: Jest failure bullets: ``✕ name`` (verbose) and ``● suite › test`` (default).
_JEST_X = re.compile(r"^\s*[✕×✗●]\s+(.+?)(?:\s+\(\d+\s*m?s\))?$")
_CARGO_FAILED = re.compile(r"^test\s+(.+?)\s+\.\.\.\s+FAILED")


def _capped(items: list[str], limit: int = MAX_ITEMS) -> list[str]:
    out: list[str] = []
    for item in items:
        if item not in out:
            out.append(item)
        if len(out) >= limit:
            break
    return out


def _failing_test(line: str) -> str | None:
    vitest = _VITEST_FAIL.match(line)
    if vitest is not None:
        return f"{vitest.group(1)} > {vitest.group(2)}"
    for pattern in (
        _FAILED_NODE,
        _PYTEST_FAILED_LINE,
        _FAIL_GO,
        _FAIL_JEST,
        _CARGO_FAILED,
        _JEST_X,
    ):
        match = pattern.match(line)
        if match is not None:
            return match.group(1).strip()
    return None


def extract_fields(stdout: str, stderr: str) -> dict[str, Any]:
    """Extract the spec §6.3 required fields from the captured output."""

    errors: list[str] = []
    warnings: list[str] = []
    totals: list[str] = []
    failing: list[str] = []
    refs: list[dict[str, Any]] = []
    seen_refs: set[tuple[str, int | None]] = set()
    for text in (stdout, stderr):
        for line in text.splitlines():
            if _ERROR_LINE.search(line):
                errors.append(redact_text(line.strip()))
            if _WARNING_LINE.search(line):
                warnings.append(redact_text(line.strip()))
            if _TOTALS_LINE.search(line):
                totals.append(redact_text(line.strip()))
            name = _failing_test(line)
            if name is not None:
                failing.append(redact_text(name))
            # Python tracebacks: ``File "/path/mod.py", line 12, in f``.
            traceback_paths: set[str] = set()
            for match in _TRACEBACK_REF.finditer(line):
                path = match.group("path")
                traceback_paths.add(path)
                tb_key: tuple[str, int | None] = (path, int(match.group("line")))
                if tb_key not in seen_refs:
                    seen_refs.add(tb_key)
                    if len(refs) < MAX_ITEMS:
                        refs.append({"path": path, "line": tb_key[1]})
            for match in _FILE_REF.finditer(line):
                path = match.group("path")
                if path in traceback_paths:
                    continue
                line_no = int(match.group("line")) if match.group("line") else None
                ref_key: tuple[str, int | None] = (path, line_no)
                if ref_key in seen_refs:
                    continue
                seen_refs.add(ref_key)
                if len(refs) < MAX_ITEMS:
                    refs.append({"path": path, "line": line_no})
    return {
        "errors": _capped(errors),
        "warnings": _capped(warnings),
        "file_references": refs,
        "test_totals": _capped(totals),
        "failing_tests": _capped(failing),
    }
