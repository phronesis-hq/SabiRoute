"""Secret redaction for developer-command metadata (spec §6.3).

"Command and arguments, subject to secret redaction." Only the recorded
command line is redacted; output text is never scanned or rewritten here.

Redaction over-approximates: a flag whose name suggests a secret gets its
value replaced, an inline ``KEY=value`` assignment with a secret-looking key
is replaced, URL credentials are replaced, and well-known token shapes are
replaced wherever they appear in an argument.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

__all__ = [
    "REDACTED",
    "redact_argument",
    "redact_arguments",
    "redact_command",
    "redact_text",
]

REDACTED = "[REDACTED]"

_SECRET_NAME = (
    r"(?:[a-z0-9_-]*?(?:token|password|passwd|secret|api[-_]?key|auth|"
    r"credential|private[-_]?key|access[-_]?key))"
)
#: ``--api-key=value`` / ``--password=value`` — the value is inline.
_SECRET_FLAG_INLINE = re.compile(rf"(?i)^(--?{_SECRET_NAME})=(.*)$")
#: ``--api-key value`` / ``--password value`` — the value is the next item.
_SECRET_FLAG_BARE = re.compile(rf"(?i)^--?{_SECRET_NAME}$")
#: ``API_KEY=value`` style argument.
_SECRET_ASSIGN = re.compile(rf"(?i)^({_SECRET_NAME})=(.*)$")
#: ``scheme://user:password@host`` embedded in a URL argument.
_URL_CREDENTIALS = re.compile(r"([a-z][a-z0-9+.-]*://)([^/\s:@]+):([^/\s@]+)@", re.I)
#: Inline ``--flag=value`` and ``KEY=value`` anywhere in a text line.
_INLINE_FLAG_VALUE = re.compile(rf"(?i)(--?{_SECRET_NAME})=(?!\[REDACTED\])([^\s\"']+)")
_INLINE_ASSIGN_VALUE = re.compile(
    rf"(?i)(?<![\w-])({_SECRET_NAME})=(?!\[REDACTED\])([^\s\"']+)"
)
#: Well-known provider token shapes.
_TOKEN_SHAPE = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|sk-[A-Za-z0-9_-]{16,}|xox[abprs]-[A-Za-z0-9-]{10,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})\b"
)

def redact_argument(argument: str) -> str:
    """Redact one argument; returns a new string."""

    text = _URL_CREDENTIALS.sub(lambda m: f"{m.group(1)}{m.group(2)}:{REDACTED}@", argument)
    match = _SECRET_ASSIGN.match(text)
    if match is not None and match.group(2):
        text = f"{match.group(1)}={REDACTED}"
    else:
        inline = _SECRET_FLAG_INLINE.match(text)
        if inline is not None and inline.group(2):
            text = f"{inline.group(1)}={REDACTED}"
    return _TOKEN_SHAPE.sub(REDACTED, text)

def redact_arguments(args: Iterable[str]) -> tuple[str, ...]:
    """Redact an argument vector; a bare secret flag consumes the next item."""

    out: list[str] = []
    redact_next = False
    for argument in args:
        if redact_next:
            out.append(REDACTED)
            redact_next = False
            continue
        if _SECRET_FLAG_BARE.match(argument):
            out.append(argument)
            redact_next = True
            continue
        out.append(redact_argument(argument))
    return tuple(out)

def redact_command(command: str, args: Iterable[str] = ()) -> str:
    """The redacted command line recorded in the transform record."""

    return " ".join([redact_argument(command), *redact_arguments(args)])

def redact_text(text: str) -> str:
    """Redact secrets inside a free-form text line (error/warning details)."""

    text = _URL_CREDENTIALS.sub(lambda m: f"{m.group(1)}{m.group(2)}:{REDACTED}@", text)
    text = _TOKEN_SHAPE.sub(REDACTED, text)
    text = _INLINE_FLAG_VALUE.sub(lambda m: f"{m.group(1)}={REDACTED}", text)
    text = _INLINE_ASSIGN_VALUE.sub(lambda m: f"{m.group(1)}={REDACTED}", text)
    return text
