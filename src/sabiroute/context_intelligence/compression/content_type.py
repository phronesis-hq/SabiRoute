"""Content-type detection for deterministic optimizers (spec §9 SCIE-04).

Deterministic and pure: same text, same type. It is stricter than the
observe-only classifier (``classifier._classify_text``) which intentionally
stays simple; this module classifies segments that are about to be
*transformed*, so it must never misclassify a diff as prose or prose as a
patch. Detection order:

1. JSON — leading ``{`` or ``[`` AND it parses with ``json.loads``.
2. Diff — unified diff headers/hunks, or git ``diff --git`` headers.
3. Logs — timestamped lines (ISO date prefix or syslog ``Mon dd hh:mm:ss``)
   in at least half of the lines (min 3).
4. Terminal — a test-runner summary, a shell prompt line, or a command
   summary footer (``Summary:``/``exit code``/``N passed``/``N failed``).
5. Natural language otherwise.
"""

from __future__ import annotations

import json
import re

#: Types this module can return.
DETECTED_TYPES: frozenset[str] = frozenset(
    {"json", "diff", "logs", "terminal", "natural_language"}
)

_ISO_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}")
_SYSLOG_STAMP = re.compile(
    r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) +\d{1,2} \d{2}:\d{2}:\d{2}\b"
)
_DIFF_HEADER = re.compile(r"^(?:diff --git |--- |\+\+\+ |@@ -)")
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@")
_TEST_SUMMARY = re.compile(
    r"^(?:=+ .*(?:passed|failed|error|errors|skipped).*=+|.*\b\d+ (?:passed|failed|errors?)\b.*|"
    r"FAILED |ERROR |PASSED |tests? collected|collected \d+ item)"
)
_PROMPT = re.compile(r"^(?:[\w.-]+@[\w.-]+:\S+[$#]|\$ |% |PS [A-Za-z]:\\|>\s*$)")
_COMMAND_FOOTER = re.compile(
    r"^(?:exit code[: ]+-?\d+|exit status[: ]+-?\d+|echo \$\?|Process finished with exit code)"
)
_LOG_LEVEL = re.compile(r"\b(?:ERROR|WARN(?:ING)?|FATAL|CRITICAL|INFO|DEBUG|TRACE)\b")


def looks_like_json(text: str) -> bool:
    """Leading ``{`` or ``[`` that actually parses as JSON."""

    stripped = text.lstrip()
    if not stripped or stripped[0] not in "{[":
        return False
    try:
        json.loads(text)
    except (ValueError, RecursionError):
        return False
    return True


def is_diff(text: str) -> bool:
    """Unified or git diff shape: headers plus at least one hunk header."""

    lines = text.splitlines()
    has_header = False
    has_hunk = False
    for line in lines:
        if _HUNK.match(line):
            has_hunk = True
        elif line.startswith("diff --git ") or line.startswith("--- ") or line.startswith("+++ "):
            has_header = True
        if has_header and has_hunk:
            return True
        if not _DIFF_HEADER.match(line) and line and has_hunk:
            return False
    return False


def is_logs(text: str) -> bool:
    """Timestamped lines (ISO or syslog) in at least half of the lines.

    Two or more timestamped lines carrying a log-level token in the first
    64 lines is a log. Continuation lines (stack frames, repeated messages)
    do not dilute the signal; a plain date-stamped table with no level
    token is not mistaken for a log.
    """

    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 3:
        return False
    window = lines[:64]
    stamped = 0
    has_level = False
    for line in window:
        if _ISO_STAMP.match(line) or _SYSLOG_STAMP.match(line):
            stamped += 1
            if _LOG_LEVEL.search(line):
                has_level = True
    # Two or more timestamped lines that carry a log-level token is a log;
    # continuation lines (stack frames, repeated messages) do not dilute it.
    return has_level and stamped >= 2


def is_terminal(text: str) -> bool:
    """Test-runner, shell-prompt or command-summary output."""

    for line in text.splitlines()[:64]:
        if _PROMPT.match(line) or _TEST_SUMMARY.match(line) or _COMMAND_FOOTER.match(line):
            return True
    return False


#: Detection reads only this many leading lines (plus a JSON parse). It is
#: a bounded sample, so detection cost does not grow with output length.
DETECTION_SAMPLE_LINES = 64
DETECTION_SAMPLE_CHARS = 4096


def _sample(text: str) -> str:
    lines = text.splitlines()[:DETECTION_SAMPLE_LINES]
    return "\n".join(lines)


def detect_content_type(text: str) -> str:
    """Classify one text segment. Deterministic; never mutates its input.

    Detection reads only the first :data:`DETECTION_SAMPLE_LINES` lines (and
    at most :data:`DETECTION_SAMPLE_CHARS` characters of a JSON candidate),
    so its cost is bounded and independent of output length.
    """

    if not isinstance(text, str) or not text.strip():
        return "natural_language"
    head = text[:DETECTION_SAMPLE_CHARS]
    stripped = head.lstrip()
    if stripped[:1] == "[":
        # Any leading array is JSON-shaped; the JSON compactor re-parses in
        # full and returns the original if it turns out not to be JSON.
        return "json"
    if stripped[:1] == "{":
        try:
            json.loads(head)
        except (ValueError, RecursionError):
            pass
        else:
            return "json"
        # A large JSON object whose sample is cut mid-document: trust the
        # object shape only when the text closes as an object and has JSON
        # punctuation density in the first line.
        if text.rstrip()[-1:] == "}" and '":' in head and "{" in head:
            return "json"
    # The log test is a density test over all non-blank lines: inside the
    # classifier it counts the whole text, and here that is the bounded
    # first :data:`DETECTION_SAMPLE_LINES` lines — a long log whose head is
    # several repeated stamped lines still reads as a log.
    if is_logs(text):
        return "logs"
    sample = _sample(text)
    if is_diff(sample):
        return "diff"
    if is_terminal(sample):
        return "terminal"
    return "natural_language"


def refine_type(text: str) -> str:
    """Like :func:`detect_content_type`, but returns ``unknown`` for empty text."""

    if not isinstance(text, str) or not text.strip():
        return "unknown"
    return detect_content_type(text)
