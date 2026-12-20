"""Span selection: BM25 + exact phrases, budgeted, with contradictions kept."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from .bm25 import BM25Index
from .query import QueryPlan
from .spans import Span, span_tokens

_NEGATION = re.compile(
    r"\b(not|no|never|none|isn't|aren't|doesn't|don't|cannot|can't|won't|without)\b",
    re.I,
)
_NUMBER = re.compile(r"\b(\d+(?:\.\d+)?)\s*(ms|s|%|mb|kb|gb|rps|qps)?\b", re.I)


@dataclass(frozen=True)
class RetrievalPolicy:
    max_tokens: int = 1500
    top_k: int = 8


@dataclass
class RetrievalResult:
    query: QueryPlan
    spans: list[Span]
    total_spans: int
    omitted_spans: int
    not_exhaustive: bool
    contradictions: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    tokens: int = 0

    def metadata(self) -> dict[str, Any]:
        return {
            "query": self.query.query_text,
            "phrases": list(self.query.phrases),
            "budget_tokens": self.query.budget_tokens,
            "total_spans": self.total_spans,
            "selected_spans": len(self.spans),
            "omitted_spans": self.omitted_spans,
            "not_exhaustive": self.not_exhaustive,
            "contradictions": self.contradictions,
            "tokens": self.tokens,
            "sources": self.sources,
            "instruction_like_spans": [s.span_id for s in self.spans if s.instruction_like],
            "uncertain_spans": [s.span_id for s in self.spans if s.uncertainty],
            "representations": sorted({s.representation for s in self.spans}),
            "evidence_only": True,
        }


def _polarity(text: str) -> bool:
    return bool(_NEGATION.search(text))


def _numeric_claims(text: str) -> dict[str, set[str]]:
    claims: dict[str, set[str]] = {}
    for value, unit in _NUMBER.findall(text):
        key = (unit or "").lower()
        claims.setdefault(key, set()).add(value)
    return claims


def _contradiction_reason(a: Span, b: Span, terms: Sequence[str]) -> str | None:
    """Deterministic, conservative heuristic: same subject term, opposite
    polarity or conflicting numbers for the same unit."""

    ta, tb = a.text.lower(), b.text.lower()
    shared = [t for t in terms if t in ta and t in tb]
    if not shared:
        return None
    if _polarity(a.text) != _polarity(b.text):
        return f"opposite polarity on '{shared[0]}'"
    ca, cb = _numeric_claims(a.text), _numeric_claims(b.text)
    for unit, values in ca.items():
        other = cb.get(unit)
        if other and values != other:
            return f"conflicting {unit or 'number'} values on '{shared[0]}'"
    return None


def select_spans(
    query: QueryPlan,
    spans: Sequence[Span],
    policy: RetrievalPolicy,
) -> RetrievalResult:
    """Pick the best spans for ``query`` within ``policy.max_tokens``.

    Contradicting spans are both preserved: if one is kept, its partner is
    kept too (replacing the lowest-ranked unrelated span if the budget is
    tight). Anything not sent makes the result ``not_exhaustive``.
    """

    if not spans:
        return RetrievalResult(
            query=query,
            spans=[],
            total_spans=0,
            omitted_spans=0,
            not_exhaustive=False,
            sources=[],
            tokens=0,
        )
    index = BM25Index([s.text for s in spans])
    raw = index.scores(query.terms, query.phrases)
    scored = [s.with_score(score) for s, score in zip(spans, raw, strict=True)]
    ranked = sorted(range(len(scored)), key=lambda i: (-scored[i].score, i))
    candidates = [scored[i] for i in ranked if scored[i].score > 0.0][: max(0, policy.top_k)]
    budget = max(1, query.budget_tokens)

    chosen: list[int] = []
    used = 0
    for pos, span in enumerate(candidates):
        cost = span_tokens(span.text)
        if used + cost <= budget:
            chosen.append(pos)
            used += cost
    selected = [candidates[p] for p in chosen]

    # Preserve contradictions among the selected candidates, and pull in a
    # contradicting partner of any selected span even if it ranked lower.
    pairs: list[tuple[int, int, str]] = []
    candidate_ids = {s.span_id: i for i, s in enumerate(candidates)}
    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            reason = _contradiction_reason(candidates[i], candidates[j], query.terms)
            if reason:
                pairs.append((i, j, reason))
    partner_of: dict[int, set[int]] = {}
    for i, j, _ in pairs:
        partner_of.setdefault(i, set()).add(j)
        partner_of.setdefault(j, set()).add(i)
    for i in list(chosen):
        for partner in sorted(partner_of.get(i, set())):
            if partner in chosen:
                continue
            cost = span_tokens(candidates[partner].text)
            if used + cost <= budget:
                chosen.append(partner)
                used += cost
            elif chosen:
                # Replace the lowest-ranked non-partner span.
                victim = next((p for p in reversed(chosen) if p != i), None)
                if victim is not None and victim not in partner_of.get(i, set()):
                    chosen.remove(victim)
                    used -= span_tokens(candidates[victim].text)
                    chosen.append(partner)
                    used += cost
    chosen_set = set(chosen)
    selected = sorted(
        [candidates[p] for p in chosen_set], key=lambda s: (-s.score, candidates.index(s))
    )
    conflicting = {i for i, j, _ in pairs if i in chosen_set and j in chosen_set} | {
        j for i, j, _ in pairs if i in chosen_set and j in chosen_set
    }
    selected = [
        s.with_flags(contradiction=True) if candidate_ids[s.span_id] in conflicting else s
        for s in selected
    ]
    contradictions = [
        {
            "a": candidates[i].span_id,
            "b": candidates[j].span_id,
            "reason": reason,
        }
        for i, j, reason in pairs
        if i in chosen_set and j in chosen_set
    ]
    sources = [
        {
            "source_id": s.source_id,
            "path": s.path,
            "lines": [s.start_line, s.end_line],
            "timestamp": s.timestamp,
        }
        for s in selected
    ]
    total = len(spans)
    return RetrievalResult(
        query=query,
        spans=selected,
        total_spans=total,
        omitted_spans=total - len(selected),
        not_exhaustive=len(selected) < total,
        contradictions=contradictions,
        sources=sources,
        tokens=sum(span_tokens(s.text) for s in selected),
    )
