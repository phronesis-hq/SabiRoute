"""SCIE-11 protected content classes (spec §6.10).

Protected content is never sent to a semantic backend, even when the workload
is allowlisted. Anything ambiguous or of an unevaluated content type is
protected too (fail-closed).
"""

from __future__ import annotations

import json
import re

PROTECTED_CLASSES: tuple[str, ...] = (
    "source_code_or_patch",
    "machine_contract",
    "tool_schema",
    "secrets_credentials",
    "instructions",
    "legal_policy_text",
    "safety_critical_instructions",
    "unevaluated_content_type",
)

_CODE_FENCE = re.compile(
    r"```|^\s*(def |class |import |from \S+ import |function |fn |pub fn |#include )", re.M
)
_PATCH = re.compile(r"^(diff --git |@@ -\d+|\+\+\+ |--- )", re.M)
_JSON = re.compile(r"^\s*[\[{].*[\]}]\s*$", re.S)
_CONTRACT_KEYS = ('"$schema"', '"openapi"', '"swagger"', '"definitions"', '"properties"')
_TOOL_KEYS = ('"parameters"', '"input_schema"', '"tool_calls"', '"tools"', '"function_call"')
_SECRETS = re.compile(
    r"(?i)(api[_-]?key|secret|password|passwd|bearer\s+[A-Za-z0-9._-]+|private key|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|token\s*[=:]\s*\S+|aws_secret|ghp_[A-Za-z0-9]+)"
)
_INSTRUCTIONS = re.compile(
    r"^\s*(system|developer)\s*:|you (must|must not|should never|never)|"
    r"^\s*(instructions|system prompt|developer message)\s*:",
    re.I | re.M,
)
_LEGAL = re.compile(
    r"(?i)\b(license|licence|terms of service|privacy policy|gdpr|governing law|"
    r"indemnif\w*|liability|shall|hereby|warranty)\b"
)
_SAFETY = re.compile(
    r"(?i)\b(warning|caution|safety|hazard|lockout|lock-out|emergency|evacuat\w*|"
    r"dosage|voltage|pressure|temperature limit|protocol step|ppe|fall protection)\b"
)


def detect_protected_classes(text: str, content_type: str | None) -> list[str]:
    """Protected classes present in ``text``; empty means eligible.

    ``unevaluated_content_type`` is decided by the caller's allowlist; this
    function only looks at the text itself (the caller adds unevaluated when
    ``content_type`` is not in ``evaluated_content_types``).
    """

    found: list[str] = []
    stripped = text.strip()
    if _CODE_FENCE.search(text) or _PATCH.search(text):
        found.append("source_code_or_patch")
    if _JSON.match(stripped):
        try:
            json.loads(stripped)
        except ValueError:
            pass
        else:
            found.append("machine_contract")
            if any(key in stripped for key in _CONTRACT_KEYS):
                found.append("machine_contract")
    if any(key in stripped for key in _TOOL_KEYS):
        found.append("tool_schema")
    if _SECRETS.search(text):
        found.append("secrets_credentials")
    if _INSTRUCTIONS.search(text):
        found.append("instructions")
    if _LEGAL.search(text):
        found.append("legal_policy_text")
    if _SAFETY.search(text):
        found.append("safety_critical_instructions")
    # De-duplicate preserving order.
    return list(dict.fromkeys(found))
