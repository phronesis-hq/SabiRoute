"""SCIE-11 deterministic quality gate (spec §9 SCIE-11).

The gate runs before any semantic output is accepted. It never calls a model:
protected terms must survive verbatim (100% retention), the deterministic
quality score (share of source tokens kept) must reach ``min_quality_score``,
the token reduction must reach ``min_token_reduction``, and the output must
stay inside ``max_output_tokens``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..retrieval.spans import span_tokens

_PROTECTED_TERMS = re.compile(
    r"`[^`]+`|"  # quoted literals
    r"(?:[\w.\-]+/)+[\w.\-]+(?:\.[A-Za-z0-9]+)?|"  # paths
    r"\b[A-Za-z_][A-Za-z0-9_]*\b|"  # identifiers and words
    r"\b\d+(?:\.\d+)?\b|"  # numbers
    r"\b[A-Z][A-Za-z]*(?:Error|Exception)\b"  # error names
)
_NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")
_IDENTIFIER = re.compile(
    r"\b\d+(?:\.\d+)?\b|`[^`]+`|\b[a-z]+_[a-z0-9_]+\b|\b[a-z][a-zA-Z0-9]*[A-Z][a-zA-Z0-9]*\b|(?:[\w.\-]+/)+[\w.\-]+|\b[A-Z][A-Za-z]*(?:Error|Exception)\b"
)


def protected_terms(source: str) -> list[str]:
    """Identifiers, paths, quoted literals, numbers and error names in order."""

    return list(dict.fromkeys(m.group(0) for m in _IDENTIFIER.finditer(source)))


@dataclass(frozen=True)
class QualityReport:
    passed: bool
    reason: str
    quality_score: float
    token_reduction: float
    source_tokens: int
    output_tokens: int
    missing_terms: tuple[str, ...] = ()


def check_quality(
    source: str,
    output: str,
    *,
    min_quality_score: float,
    min_token_reduction: float,
    max_output_tokens: int,
) -> QualityReport:
    source_tokens = span_tokens(source)
    output_tokens = span_tokens(output)
    missing = tuple(t for t in protected_terms(source) if t not in output)
    score = min(1.0, output_tokens / source_tokens) if source_tokens else 0.0
    reduction = 1.0 - (output_tokens / source_tokens) if source_tokens else 0.0
    if not output.strip():
        return QualityReport(
            False, "empty_output", score, reduction, source_tokens, output_tokens, missing
        )
    if missing:
        return QualityReport(
            False, "protected_term_lost", score, reduction, source_tokens, output_tokens, missing
        )
    if output_tokens > max_output_tokens:
        return QualityReport(
            False,
            "max_output_tokens_exceeded",
            score,
            reduction,
            source_tokens,
            output_tokens,
            missing,
        )
    if score < min_quality_score:
        return QualityReport(
            False, "low_quality_score", score, reduction, source_tokens, output_tokens, missing
        )
    if reduction < min_token_reduction:
        return QualityReport(
            False, "low_token_reduction", score, reduction, source_tokens, output_tokens, missing
        )
    if reduction <= 0:
        return QualityReport(
            False, "no_reduction", score, reduction, source_tokens, output_tokens, missing
        )
    return QualityReport(True, "accepted", score, reduction, source_tokens, output_tokens, missing)
