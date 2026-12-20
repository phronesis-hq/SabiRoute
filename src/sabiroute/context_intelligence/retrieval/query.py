"""Query extraction (spec §6.7): a pure function from request context to a
query string, its terms/phrases and a token budget. No provider calls, no
reads of retrieved evidence — the query comes only from the request."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_STOPWORDS = frozenset(
    "a an and are as at be but by for from has have how i if in into is it its "
    "me my no not of on or our so that the their them then there these this to "
    "too was we were what when where which who why will with you your".split()
)
_TERM = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-]*")
_QUOTED = re.compile(r'"([^"]+)"|\'([^\']+)\'')

DEFAULT_BUDGET_TOKENS = 1500


@dataclass(frozen=True)
class QueryPlan:
    query_text: str
    terms: tuple[str, ...]
    phrases: tuple[str, ...]
    budget_tokens: int
    source: str = "request_context"


def _request_text(request_context: Any) -> str:
    if isinstance(request_context, str):
        return request_context
    if not isinstance(request_context, dict):
        return ""
    for key in ("query", "prompt", "text", "input"):
        value = request_context.get(key)
        if isinstance(value, str) and value.strip():
            return value
    messages = request_context.get("messages")
    if isinstance(messages, list):
        # The latest user message is the query; system/developer text is policy,
        # never query terms.
        for message in reversed(messages):
            if isinstance(message, dict) and message.get("role") == "user":
                content = message.get("content")
                if isinstance(content, str) and content.strip():
                    return content
                if isinstance(content, list):
                    parts = [
                        str(part.get("text") or "")
                        for part in content
                        if isinstance(part, dict) and part.get("type") == "text"
                    ]
                    joined = " ".join(p for p in parts if p).strip()
                    if joined:
                        return joined
    return ""


def extract_query(
    request_context: Any,
    *,
    budget_tokens: int | None = None,
    default_budget: int = DEFAULT_BUDGET_TOKENS,
) -> QueryPlan:
    """Build a deterministic :class:`QueryPlan` from the request context."""

    text = " ".join(_request_text(request_context).split())
    phrases: list[str] = []
    for match in _QUOTED.finditer(text):
        phrase = " ".join((match.group(1) or match.group(2) or "").split())
        if phrase:
            phrases.append(phrase)
    terms: list[str] = []
    seen: set[str] = set()
    for token in _TERM.findall(text.lower()):
        token = token.strip(".-")
        if not token or token in _STOPWORDS or token in seen:
            continue
        seen.add(token)
        terms.append(token)
    budget = budget_tokens
    if budget is None and isinstance(request_context, dict):
        raw = request_context.get("budget_tokens")
        if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
            budget = raw
    if budget is None or budget <= 0:
        budget = default_budget
    return QueryPlan(
        query_text=text, terms=tuple(terms), phrases=tuple(phrases), budget_tokens=budget
    )
