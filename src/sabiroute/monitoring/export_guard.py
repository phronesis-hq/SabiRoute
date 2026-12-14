"""PL3-T2-01: refuse secret- or content-shaped values at the export seam.

The schema pins which *names* may leave the process. This module guards the
*values*: a caller can put a credential into an allowed field (a deployment
name, a request id), and the exporter must not carry it out.

Two rules, both pinned by tests:

* A forbidden field name is a violation.
* A credential-shaped string value is a violation, whatever field it sits in.

Violation text names the field only. It never repeats the value, so a scan
report cannot become the leak it is meant to prevent.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Final

from .export_schema import FORBIDDEN_FIELD_NAMES

#: Credential shapes the repo already treats as secrets elsewhere.
SECRET_VALUE_PATTERNS: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{8,}"),
    re.compile(r"\bAKIA[0-9A-Z]{12,}"),
    re.compile(r"\bxox[baprs]-"),
    re.compile(r"(?i)\bbearer\s+\S+"),
)


def is_credential_shaped(value: Any) -> bool:
    """True when a string value looks like a credential."""
    if not isinstance(value, str):
        return False
    return any(pattern.search(value) for pattern in SECRET_VALUE_PATTERNS)


def violations(payload: Mapping[str, Any]) -> tuple[str, ...]:
    """Field names that break the export rules. Values are never echoed."""
    found: list[str] = []
    for key, value in payload.items():
        bare = key.removeprefix("sabiroute.")
        if bare in FORBIDDEN_FIELD_NAMES:
            found.append(f"forbidden field: {bare}")
        if is_credential_shaped(value):
            found.append(f"credential-shaped value in: {bare}")
    return tuple(found)


def is_clean(payload: Mapping[str, Any]) -> bool:
    return not violations(payload)
