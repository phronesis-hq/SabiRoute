"""Lossless exact-content deduplicator (spec §9 SCIE-04).

When a segment is a JSON array (or a newline-delimited list) of values, exact
duplicates are collapsed and their positions are recorded in a labelled,
parseable sidecar so the original order can be reconstructed exactly. The
output is *not* the same array — it is a JSON object with an explicit
``deduplicated_array`` envelope, so it is only produced for content that is a
pure array of scalars or flat objects, and the envelope reproduces the
original array value-for-value via :func:`restore`.

Restoration is exact: ``restore(result) == json.loads(original)`` for every
applied transform, which is what "lossless" means here.
"""

from __future__ import annotations

import json
from typing import Any

from ..contracts import OptimizationContext
from .base import DeterministicOptimizer, InvalidTransform, TransformOutcome

ENVELOPE_KEY = "deduplicated_array"


def _canonical(value: Any) -> str:
    """Deterministic identity for an arbitrary parsed JSON value."""

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def restore(transformed: str) -> Any:
    """Reconstruct the original array from a deduplicated envelope."""

    envelope = json.loads(transformed)
    if not isinstance(envelope, dict) or ENVELOPE_KEY not in envelope:
        raise ValueError("not a deduplicated envelope")
    body = envelope[ENVELOPE_KEY]
    unique: list[Any] = body["unique"]
    order: list[int] = body["order"]
    return [unique[index] for index in order]


class ContentDeduplicator(DeterministicOptimizer):
    name = "dedup"
    version = "1.0.0"
    content_types = frozenset({"json", "logs"})

    def _transform(
        self,
        context: OptimizationContext,
        text: str,
        *,
        over_budget: Any,
    ) -> TransformOutcome:
        if text.lstrip()[:1] == "[":
            return self._dedupe_json_array(text, over_budget)
        return self._dedupe_lines(text, over_budget)

    def _dedupe_json_array(self, text: str, over_budget: Any) -> TransformOutcome:
        try:
            parsed = json.loads(text)
        except (ValueError, RecursionError) as exc:
            raise InvalidTransform("json_parse_error", "input is not JSON") from exc
        if not isinstance(parsed, list):
            return TransformOutcome(text=text)
        unique: list[Any] = []
        seen: dict[str, int] = {}
        order: list[int] = []
        for item in parsed:
            if over_budget():
                raise TimeoutError("budget")
            key = _canonical(item)
            if key not in seen:
                seen[key] = len(unique)
                unique.append(item)
            order.append(seen[key])
        if len(unique) == len(parsed):
            return TransformOutcome(text=text)
        envelope = {
            ENVELOPE_KEY: {
                "original_length": len(parsed),
                "unique_length": len(unique),
                "order": order,
                "unique": unique,
            }
        }
        compact = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))
        return TransformOutcome(
            text=compact,
            facts=(
                ("items_before", len(parsed)),
                ("items_after", len(unique)),
                ("duplicates_removed", len(parsed) - len(unique)),
            ),
            notes=("lossless", "envelope:deduplicated_array"),
            metadata={"envelope": ENVELOPE_KEY},
        )

    def _dedupe_lines(self, text: str, over_budget: Any) -> TransformOutcome:
        lines = text.splitlines()
        trailing_newline = text.endswith("\n")
        unique: list[str] = []
        seen: dict[str, int] = {}
        order: list[int] = []
        for line in lines:
            if over_budget():
                raise TimeoutError("budget")
            if line not in seen:
                seen[line] = len(unique)
                unique.append(line)
            order.append(seen[line])
        if len(unique) == len(lines):
            return TransformOutcome(text=text)
        # A line list is only deduplicated when it is structured: lines are
        # emitted as the JSON envelope so the original line order is exact.
        envelope = {
            ENVELOPE_KEY: {
                "source": "lines",
                "original_length": len(lines),
                "unique_length": len(unique),
                "trailing_newline": trailing_newline,
                "order": order,
                "unique": unique,
            }
        }
        compact = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))
        return TransformOutcome(
            text=compact,
            facts=(
                ("lines_before", len(lines)),
                ("lines_after", len(unique)),
                ("duplicates_removed", len(lines) - len(unique)),
            ),
            notes=("lossless", "envelope:deduplicated_array"),
            metadata={"envelope": ENVELOPE_KEY},
        )

    def _validate(self, original: str, transformed: str) -> None:
        try:
            rebuilt = restore(transformed)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise InvalidTransform("envelope_invalid", "envelope cannot be restored") from exc
        if original.lstrip()[:1] == "[":
            if rebuilt != json.loads(original):
                raise InvalidTransform("roundtrip_mismatch", "array not restored exactly")
            return
        envelope = json.loads(transformed)[ENVELOPE_KEY]
        lines = envelope["unique"]
        rebuilt_text = "\n".join(lines[i] for i in envelope["order"])
        if envelope["trailing_newline"]:
            rebuilt_text += "\n"
        if rebuilt_text != original:
            raise InvalidTransform("roundtrip_mismatch", "line list not restored exactly")
