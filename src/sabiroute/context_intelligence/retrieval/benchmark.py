"""SCIE-08 relevance evaluation against a full-context baseline (spec §6.7).

Each query lists its relevant evidence as ``{"path": ..., "contains": ...}``.
Recall@selected is the fraction of relevant evidence items present in the
selected spans. The baseline sends every source (recall 1.0 by construction);
its token count is the full-context cost. Token reduction alone is not a
result: every query is scored for recall too.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .query import extract_query
from .selector import RetrievalPolicy, select_spans
from .spans import SourceDocument, Span, segment_document, span_tokens


def load_dataset(path: str | Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    return data


def _relevant_hit(item: dict[str, Any], spans: list[Span]) -> bool:
    needle = str(item.get("contains") or "").lower()
    return any(s.path == item.get("path") and needle in s.text.lower() for s in spans)


def run_benchmark(dataset: dict[str, Any], *, repeats: int = 1) -> dict[str, Any]:
    policy_cfg = dataset.get("policy") or {}
    policy = RetrievalPolicy(
        max_tokens=int(policy_cfg.get("max_tokens", 1500)),
        top_k=int(policy_cfg.get("top_k", 8)),
    )
    max_span_lines = int(policy_cfg.get("max_span_lines", 12))
    rows: list[dict[str, Any]] = []
    for case in dataset["cases"]:
        docs = [SourceDocument.from_dict(d) for d in case["sources"]]
        spans: list[Span] = []
        for doc in docs:
            spans.extend(segment_document(doc, max_lines=max_span_lines))
        plan = extract_query(case["query"], budget_tokens=policy.max_tokens)
        result = select_spans(plan, spans, policy)
        relevant = case.get("relevant") or []
        hits = sum(1 for item in relevant if _relevant_hit(item, result.spans))
        recall = (hits / len(relevant)) if relevant else 1.0
        baseline_tokens = sum(span_tokens(d.text) for d in docs)
        rows.append(
            {
                "name": case["name"],
                "baseline_tokens": baseline_tokens,
                "selected_tokens": result.tokens,
                "relevant": len(relevant),
                "relevant_selected": hits,
                "recall": round(recall, 4),
                "not_exhaustive": result.not_exhaustive,
                "selected_spans": len(result.spans),
                "total_spans": result.total_spans,
                "contradictions": len(result.contradictions),
                "uncertain_spans": sum(1 for s in result.spans if s.uncertainty),
            }
        )
    baseline_total = sum(r["baseline_tokens"] for r in rows)
    selected_total = sum(r["selected_tokens"] for r in rows)
    all_found = all(r["relevant_selected"] == r["relevant"] for r in rows)
    return {
        "benchmark": "scie-08-query-retrieval",
        "policy": {
            "max_tokens": policy.max_tokens,
            "top_k": policy.top_k,
            "max_span_lines": max_span_lines,
        },
        "cases": rows,
        "totals": {
            "cases": len(rows),
            "baseline_tokens": baseline_total,
            "selected_tokens": selected_total,
            "tokens_saved": baseline_total - selected_total,
            "recall_mean": round(sum(r["recall"] for r in rows) / len(rows), 4) if rows else 0.0,
            "baseline_recall": 1.0,
            "all_relevant_found": all_found,
            "not_exhaustive_cases": sum(1 for r in rows if r["not_exhaustive"]),
        },
    }
