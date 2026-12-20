"""Deterministic lexical retrieval baseline: Okapi BM25 over spans, with an
exact-phrase bonus for quoted phrases from the query (spec §6.7)."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence

_TOKEN = re.compile(r"[a-z0-9][a-z0-9_.\-]*")
_STOPWORDS = frozenset(
    "a an and are as at be but by for from has have how i if in into is it its "
    "me my no not of on or our so that the their them then there these this to "
    "too was we were what when where which who why will with you your".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOPWORDS]


class BM25Index:
    """BM25 (k1=1.5, b=0.75) over a fixed list of span texts."""

    def __init__(self, documents: Sequence[str], *, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._tokens = [tokenize(doc) for doc in documents]
        self._counts = [Counter(tokens) for tokens in self._tokens]
        self._lengths = [len(tokens) for tokens in self._tokens]
        self._avgdl = (sum(self._lengths) / len(self._lengths)) if self._lengths else 0.0
        df: Counter[str] = Counter()
        for counts in self._counts:
            df.update(counts.keys())
        n = len(documents)
        self._idf = {
            term: math.log(1.0 + (n - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()
        }
        self._docs = list(documents)

    def scores(self, terms: Sequence[str], phrases: Sequence[str] = ()) -> list[float]:
        """Score every document; exact phrase matches add a fixed bonus."""

        out: list[float] = []
        avgdl = self._avgdl or 1.0
        for i, counts in enumerate(self._counts):
            score = 0.0
            dl = self._lengths[i] or 1
            for term in terms:
                tf = counts.get(term, 0)
                if not tf:
                    continue
                idf = self._idf.get(term, 0.0)
                score += (
                    idf * (tf * (self.k1 + 1)) / (tf + self.k1 * (1 - self.b + self.b * dl / avgdl))
                )
            if score > 0.0 and phrases:
                haystack = " ".join(self._docs[i].lower().split())
                for phrase in phrases:
                    needle = " ".join(phrase.lower().split())
                    if needle and needle in haystack:
                        score += 1.0 + len(tokenize(needle)) * 0.1
            out.append(score)
        return out
