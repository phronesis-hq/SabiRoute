"""SCIE-11 protected content classes (spec §6.10), fail-closed.

Protected content is never sent to a semantic backend, even when the workload
and content type are allowlisted. The classifier is fail-closed: text that
carries any protected signal is protected, and text that is not positively
plain prose is protected as ``unevaluated_content_type`` too.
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

_CODE = re.compile(
    r"```|^\s*(def |class |import |from \S+ import |function |fn |pub fn |#include |"
    r"const |let |var |return |async |await |public |private |SELECT |INSERT |UPDATE |"
    r"DELETE |CREATE TABLE |ALTER TABLE|-- |//|/\*)|=>|;\s*$|\b[a-zA-Z_]\w*\s*\([^)]*\)\s*\{",
    re.M,
)
_PATCH = re.compile(r"^(diff --git |@@ -\d+|\+\+\+ |--- )", re.M)
_CODE_CHARS = frozenset("{}[]<>|=;`\\/*")
_JSON_EMBED = re.compile(r'\{[^{}]*"[^"{}\n]+"\s*:\s*[^{}\n]+\}')
_TOOL_KEYS = ('"parameters"', '"input_schema"', '"tool_calls"', '"tools"', '"function_call"')
_SECRETS = re.compile(
    r"(?i)(api[_-]?key|secret|password|passwd|x-api-key|authorization\s*:|"
    r"bearer\s+[A-Za-z0-9._-]+|private key|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"token\s*[=:]\s*\S+|aws_secret|AKIA[0-9A-Z]{12,}|\bsk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]+)"
)
_INSTRUCTIONS = re.compile(
    r"^[ \t]*(system|developer)[ \t]*:|"
    r"ignore\s+(all\s+)?(the\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?)|"
    r"disregard\s+(all\s+)?(previous|prior|the)\s+(instructions?|prompts?|rules?)|"
    r"you\s+(must|must not|should never|never|are\b|will\b)|"
    r"act\s+as\s+|output\s+only\b|respond\s+only\b|do\s+not\s+reveal|"
    r"^[ \t]*(instructions|system prompt|developer message)[ \t]*:|"
    r"follow\s+these\s+(instructions|rules)|new\s+instructions|"
    r"\b(do not|don't|never)\s+"
    r"(mention|tell|reveal|disclose|show|repeat|share|acknowledge|refer to)\b|"
    r"\bwithout\s+(mentioning|revealing|telling|disclosing|showing|noting|saying)\b|"
    r"\b(hidden|secret|internal|system)\s+(rules|prompt|instructions|message)s?\b|"
    r"\bto the user\b",
    re.I | re.M,
)
_LEGAL = re.compile(
    r"(?i)\b(license|licence|terms of service|terms and conditions|privacy policy|"
    r"gdpr|governing law|indemnif\w*|liability|shall|hereby|warranty|copyright|"
    r"confidential\w*|non-disclosure|intellectual property)\b"
)
_SAFETY = re.compile(
    r"(?i)\b(warning|caution|safety|hazard|lockout|lock-out|tag-out|emergency|evacuat\w*|"
    r"dosage|dose|medication|voltage|amperage|pressure|temperature limit|protocol step|"
    r"ppe|gloves|goggles|fall protection|disconnect|unplug|mains|shut (off|down)|"
    r"isolate|breaker|circuit|valve|fuse|ventilat\w*|first aid|before (servicing|operating|"
    r"maintenance|opening|cleaning|working)|wait \w+ minutes)\b"
)


def _looks_like_plain_prose(text: str) -> bool:
    stripped = text.strip()
    words = stripped.split()
    if len(words) < 4:
        return False
    if any(ch in _CODE_CHARS for ch in stripped):
        return False
    if any(
        line[:1] in "#-*+0123456789." and len(line.split()) < 6 for line in stripped.splitlines()
    ):
        return False
    return True


def detect_protected_classes(
    text: str, content_type: str | None, *, strict_prose: bool = True
) -> list[str]:
    """Protected classes present in ``text``; empty means eligible.

    ``unevaluated_content_type`` is added by the service when the content
    type is not on ``evaluated_content_types``; this function also adds it
    (fail-closed) when the text is not positively plain prose.
    """

    found: list[str] = []
    stripped = text.strip()
    if _CODE.search(text) or _PATCH.search(text):
        found.append("source_code_or_patch")
    is_json = False
    if stripped[:1] in "[{":
        try:
            json.loads(stripped)
        except ValueError:
            is_json = False
        else:
            is_json = True
    if is_json or _JSON_EMBED.search(stripped):
        found.append("machine_contract")
        if any(key in stripped for key in _TOOL_KEYS):
            found.append("tool_schema")
    elif any(key in stripped for key in _TOOL_KEYS):
        found.append("tool_schema")
    if _SECRETS.search(text):
        found.append("secrets_credentials")
    if _INSTRUCTIONS.search(text):
        found.append("instructions")
    if _LEGAL.search(text):
        found.append("legal_policy_text")
    if _SAFETY.search(text):
        found.append("safety_critical_instructions")
    if not found and strict_prose and not _looks_like_plain_prose(text):
        found.append("unevaluated_content_type")
    return list(dict.fromkeys(found))
