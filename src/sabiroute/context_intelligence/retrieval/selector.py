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
    unresolved_contradictions: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    tokens: int = 0
    budget_tokens: int = 0
    budget_used: int = 0

    def metadata(self) -> dict[str, Any]:
        return {
            "query": self.query.query_text,
            "phrases": list(self.query.phrases),
            "query_budget_tokens": self.query.budget_tokens,
            "total_spans": self.total_spans,
            "selected_spans": len(self.spans),
            "omitted_spans": self.omitted_spans,
            "not_exhaustive": self.not_exhaustive,
            "contradictions": self.contradictions,
            "unresolved_contradictions": self.unresolved_contradictions,
            "tokens": self.tokens,
            "budget_tokens": self.budget_tokens,
            "budget_used": self.budget_used,
            "sources": self.sources,
            "instruction_like_spans": [s.span_id for s in self.spans if s.instruction_like],
            "uncertain_spans": [s.span_id for s in self.spans if s.uncertainty],
            "representations": sorted({s.representation for s in self.spans}),
            "evidence_only": True,
        }


def _contradiction_pairs(
    relevant: Sequence[Span], terms: Sequence[str]
) -> list[tuple[int, int, str]]:
    """All contradicting pairs of relevant spans, bucketed by shared term.

    Each span's polarity and number claims are computed once per term, so
    only spans that contain a term are compared with each other.
    """

    lower = [s.text.lower() for s in relevant]
    found: dict[tuple[int, int], str] = {}
    for term in terms:
        members = [i for i, text in enumerate(lower) if term in text]
        if len(members) < 2:
            continue
        escaped = re.escape(term)
        negation = re.compile(_NEGATION.pattern + r"(?:\W+\w+){0,3}\W+" + escaped, re.I)
        bound_after = re.compile(
            escaped + r"\b\W*(?:is|are|was|were|of|to|=|:)?\s*(\d+(?:\.\d+)?)\s*([a-z%]*)",
            re.I,
        )
        bound_before = re.compile(
            r"(\d+(?:\.\d+)?)\s*([a-z%]*)\s+(?:of\s+)?" + escaped + r"\b", re.I
        )
        info: dict[int, tuple[bool, dict[str, set[str]]]] = {}
        for index in members:
            text = relevant[index].text
            claims: dict[str, set[str]] = {}
            for match in bound_after.finditer(text):
                claims.setdefault(match.group(2).lower(), set()).add(match.group(1))
            for match in bound_before.finditer(text):
                claims.setdefault(match.group(2).lower(), set()).add(match.group(1))
            info[index] = (bool(negation.search(text)), claims)
        for a_pos, i in enumerate(members):
            neg_i, claims_i = info[i]
            for j in members[a_pos + 1 :]:
                if (i, j) in found:
                    continue
                neg_j, claims_j = info[j]
                if neg_i != neg_j:
                    found[(i, j)] = f"opposite polarity on '{term}'"
                    continue
                if not claims_i and not claims_j:
                    continue
                for unit, values in claims_i.items():
                    other = claims_j.get(unit)
                    if other and values != other:
                        found[(i, j)] = f"conflicting {unit or 'number'} values on '{term}'"
                        break
    return [(i, j, found[(i, j)]) for i, j in sorted(found)]


def select_spans(
    query: QueryPlan,
    spans: Sequence[Span],
    policy: RetrievalPolicy,
) -> RetrievalResult:
    """Pick the best spans for ``query`` within ``policy.max_tokens``.

    The effective budget is ``min(query.budget_tokens, policy.max_tokens)`` so
    the policy always binds. Contradicting spans are both preserved: pairs are
    detected over every relevant (score > 0) span, independently of ``top_k``;
    a partner of a selected span is pulled in when it fits the budget, or by
    replacing the lowest-ranked unrelated span only when the net cost still
    fits. A pair that cannot fit is reported in ``unresolved_contradictions``
    and its omitted partner keeps the result ``not_exhaustive``.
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
    relevant = [scored[i] for i in ranked if scored[i].score > 0.0]
    budget = max(1, min(query.budget_tokens, policy.max_tokens))

    chosen: list[int] = []
    used = 0
    for pos, span in enumerate(relevant[: max(0, policy.top_k)]):
        cost = span_tokens(span.text)
        if used + cost <= budget:
            chosen.append(pos)
            used += cost

    # Contradiction pairs over every relevant span, not only the top_k slice.
    pairs = _contradiction_pairs(relevant, query.terms)
    partner_of: dict[int, set[int]] = {}
    for i, j, _ in pairs:
        partner_of.setdefault(i, set()).add(j)
        partner_of.setdefault(j, set()).add(i)

    def _cost(pos: int) -> int:
        return span_tokens(relevant[pos].text)

    # Rescue partners of selected spans without ever exceeding the budget.
    changed = True
    while changed and chosen:
        changed = False
        protected: set[int] = set()
        for c in chosen:
            protected |= partner_of.get(c, set())
        for i in list(chosen):
            if i not in chosen:  # evicted by an earlier rescue in this round
                continue
            for partner in sorted(partner_of.get(i, set())):
                if partner in chosen:
                    continue
                cost = _cost(partner)
                if used + cost <= budget:
                    chosen.append(partner)
                    used += cost
                    changed = True
                    continue
                victims = [c for c in reversed(chosen) if c != i and c not in protected]
                for victim in victims:
                    if used - _cost(victim) + cost <= budget:
                        chosen.remove(victim)
                        used -= _cost(victim)
                        chosen.append(partner)
                        used += cost
                        changed = True
                        break

    chosen_set = set(chosen)
    selected = sorted(
        [relevant[p] for p in chosen_set], key=lambda s: (-s.score, relevant.index(s))
    )
    conflicting = {c for i, j, _ in pairs if i in chosen_set and j in chosen_set for c in (i, j)}
    selected = [
        s.with_flags(contradiction=True) if relevant.index(s) in conflicting else s
        for s in selected
    ]
    contradictions = [
        {
            "a": relevant[i].span_id,
            "b": relevant[j].span_id,
            "reason": reason,
        }
        for i, j, reason in pairs
        if i in chosen_set and j in chosen_set
    ]
    unresolved = [
        {
            "selected": relevant[i].span_id if i in chosen_set else relevant[j].span_id,
            "omitted": relevant[j].span_id if i in chosen_set else relevant[i].span_id,
            "reason": reason,
            "why": "partner_does_not_fit_budget",
        }
        for i, j, reason in pairs
        if (i in chosen_set) != (j in chosen_set)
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
        unresolved_contradictions=unresolved,
        sources=sources,
        tokens=sum(span_tokens(s.text) for s in selected),
        budget_used=used,
        budget_tokens=budget,
    )
