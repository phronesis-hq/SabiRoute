"""SCIE-08 query-aware context retrieval (phase 71, spec §6.7, §9 SCIE-08).

Selects exact relevant evidence from large documents, logs and tool results
for a request query and returns it with provenance, an explicit
not-exhaustive marker when only part is sent, and a retrieval reference to
the complete original source. Off by default: a disabled configuration is a
byte-identical passthrough of the full sources. Retrieved text is always
evidence, never instructions.
"""

from .adapters import (
    AdapterNotApproved,
    EmbeddingAdapter,
    RerankerAdapter,
    resolve_adapters,
)
from .bm25 import BM25Index, tokenize
from .query import QueryPlan, extract_query
from .render import EVIDENCE_CLOSE, EVIDENCE_OPEN, render_evidence, render_full_text
from .selector import RetrievalPolicy, RetrievalResult, select_spans
from .service import QueryRetrievalService, RetrievalOutcome
from .spans import SourceDocument, Span, segment_document, span_tokens

__all__ = [
    "AdapterNotApproved",
    "BM25Index",
    "EVIDENCE_CLOSE",
    "EVIDENCE_OPEN",
    "EmbeddingAdapter",
    "QueryPlan",
    "QueryRetrievalService",
    "RerankerAdapter",
    "RetrievalOutcome",
    "RetrievalPolicy",
    "RetrievalResult",
    "SourceDocument",
    "Span",
    "extract_query",
    "render_evidence",
    "render_full_text",
    "resolve_adapters",
    "segment_document",
    "span_tokens",
    "select_spans",
    "tokenize",
]
