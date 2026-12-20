"""SCIE-08 relevance evaluation against a full-context baseline (spec §6.7).

Each query lists its relevant evidence as ``{"path": ..., "contains": ...}``.
The benchmark runs the real :class:`QueryRetrievalService.retrieve` path (sizes
counted on the delivered content, including provenance headers, markers and
wrappers) and records, per case:

* ``baseline_tokens`` — the full sources, as the full-context baseline sends them;
* ``raw_selection_tokens`` — the selected span text alone (no wrapper);
* ``delivered_tokens`` — the content the service actually returns;
* ``recall`` — fraction of relevant evidence items present in delivered content.

The full-context baseline has recall 1.0 by construction (it sends everything).
Token reduction alone is not a result: every query is scored for recall too.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..config import QueryRetrievalSettings
from ..recovery import LocalRecoveryStore, cipher_for_key
from .render import render_full_text
from .selector import RetrievalPolicy
from .service import QueryRetrievalService
from .spans import SourceDocument, span_tokens

BENCHMARK_KEY = b"scie08-benchmark-key-0000000000"


def load_dataset(path: str | Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    return data


def _delivered_hit(item: dict[str, Any], content: str, *, evidence_rendered: bool) -> bool:
    """Relevant evidence present in the content actually delivered.

    Rendered evidence carries the source path per span; the full-source
    fallback does not, so there the source text is matched directly.
    """

    needle = str(item.get("contains") or "").lower()
    path = str(item.get("path") or "")
    if evidence_rendered:
        return path in content and needle in content.lower()
    return needle in content.lower()


def run_benchmark(dataset: dict[str, Any], *, repeats: int = 1) -> dict[str, Any]:
    policy_cfg = dataset.get("policy") or {}
    policy = RetrievalPolicy(
        max_tokens=int(policy_cfg.get("max_tokens", 1500)),
        top_k=int(policy_cfg.get("top_k", 8)),
    )
    max_span_lines = int(policy_cfg.get("max_span_lines", 12))
    settings = QueryRetrievalSettings(
        enabled=True,
        max_tokens=policy.max_tokens,
        top_k=policy.top_k,
        max_span_lines=max_span_lines,
    )
    store = LocalRecoveryStore(cipher_for_key(BENCHMARK_KEY, prefer="hmac"))
    service = QueryRetrievalService(settings, store=store, tenant_id="benchmark")
    rows: list[dict[str, Any]] = []
    for case in dataset["cases"]:
        docs = [SourceDocument.from_dict(d) for d in case["sources"]]
        baseline = render_full_text(docs)
        plan, result, _ = service.select(case["query"], case["sources"], policy=policy)
        outcome = service.retrieve(case["query"], case["sources"], policy=policy)
        delivered = outcome.content
        relevant = case.get("relevant") or []
        hits = sum(
            1
            for item in relevant
            if _delivered_hit(item, delivered, evidence_rendered=outcome.applied)
        )
        recall = (hits / len(relevant)) if relevant else 1.0
        baseline_tokens = span_tokens(baseline)
        delivered_tokens = span_tokens(delivered)
        rows.append(
            {
                "name": case["name"],
                "baseline_tokens": baseline_tokens,
                "raw_selection_tokens": result.tokens,
                "delivered_tokens": delivered_tokens,
                "tokens_saved": baseline_tokens - delivered_tokens,
                "baseline_bytes": len(baseline),
                "delivered_bytes": len(delivered),
                "applied": outcome.applied,
                "reason": outcome.reason,
                "relevant": len(relevant),
                "relevant_selected": hits,
                "recall": round(recall, 4),
                "not_exhaustive": result.not_exhaustive,
                "selected_spans": len(result.spans),
                "total_spans": result.total_spans,
                "contradictions": len(result.contradictions),
                "unresolved_contradictions": len(result.unresolved_contradictions),
                "uncertain_spans": sum(1 for s in result.spans if s.uncertainty),
            }
        )
    baseline_total = sum(r["baseline_tokens"] for r in rows)
    delivered_total = sum(r["delivered_tokens"] for r in rows)
    return {
        "benchmark": "scie-08-query-retrieval",
        "method": (
            "real QueryRetrievalService.retrieve with an in-memory recovery store; "
            "tokens estimated as ceil(chars/4)"
        ),
        "policy": {
            "max_tokens": policy.max_tokens,
            "top_k": policy.top_k,
            "max_span_lines": max_span_lines,
        },
        "cases": rows,
        "totals": {
            "cases": len(rows),
            "baseline_tokens": baseline_total,
            "raw_selection_tokens": sum(r["raw_selection_tokens"] for r in rows),
            "delivered_tokens": delivered_total,
            "tokens_saved": baseline_total - delivered_total,
            "recall_mean": round(sum(r["recall"] for r in rows) / len(rows), 4) if rows else 0.0,
            "baseline_recall": 1.0,
            "all_relevant_found": all(r["relevant_selected"] == r["relevant"] for r in rows),
            "applied_cases": sum(1 for r in rows if r["applied"]),
            "not_smaller_cases": sum(1 for r in rows if r["reason"] == "not_smaller_than_sources"),
            "not_exhaustive_cases": sum(1 for r in rows if r["not_exhaustive"]),
        },
    }
