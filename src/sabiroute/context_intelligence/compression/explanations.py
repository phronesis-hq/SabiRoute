"""Transformation explanations (spec §3.3, §9 SCIE-04).

An explanation says *what changed* in human-readable form. It is built from
counts and labels only — never from content — so it can travel with a
result, a record or an event without leaking the prompt.

No existing file serves this purpose: ``contracts.OptimizationResult`` has
a ``change_explanation`` field but nothing renders it. Callers:
``compression/base.py`` (``render_explanation``, ``unchanged_explanation``,
``facts_from_mapping``), the compactors (``format_repeated``) and
``compression/__init__.py`` (re-exports).

User's instruction (verbatim): "Own the full SCIE Wave B lane on dev-build
(phases 67, 68, 76, 77)."
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

#: One factual line: a label and an integer count. Kept as (label, value)
#: pairs in order so the rendering is deterministic.
Fact = tuple[str, int]


def render_explanation(
    optimizer: str,
    version: str,
    facts: Iterable[Fact],
    *,
    notes: Iterable[str] = (),
) -> str:
    """Render a deterministic one-line explanation.

    ``facts`` renders as ``label=value``; ``notes`` are free-text labels that
    must not carry content. Deterministic: same input, same text.
    """

    parts = [f"{optimizer}@{version}"]
    parts.extend(f"{label}={value}" for label, value in facts)
    parts.extend(notes)
    return "; ".join(parts)


def facts_from_mapping(mapping: Mapping[str, int]) -> tuple[Fact, ...]:
    """Ordered facts from a mapping (sorted keys: deterministic)."""

    return tuple((key, mapping[key]) for key in sorted(mapping))


def unchanged_explanation(
    optimizer: str, version: str, reason: str
) -> str:
    """The explanation for a run that returned the original input."""

    return render_explanation(optimizer, version, (), notes=("unchanged", reason))


def format_repeated(count: int, first_line: int, last_line: int) -> str:
    """The omission marker for a collapsed run: explicit counts, no content."""

    return f"[repeated {count} times; original lines {first_line}-{last_line}]"
