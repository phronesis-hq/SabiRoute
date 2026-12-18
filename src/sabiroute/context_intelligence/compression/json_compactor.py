"""Lossless JSON compactor (spec §6.1, §9 SCIE-04).

Semantics are preserved exactly: ``json.loads(before) == json.loads(after)``
is asserted for every applied transform. The only thing that changes is the
*representation*: insignificant whitespace is removed and separators become
the compact ``(",", ":")``. Key order is preserved (``sort_keys`` is never
used); ``null`` and empty fields are never removed (``remove_null_fields``
and ``remove_empty_fields`` default to ``False`` and the only supported
value is ``False`` in this build).
"""

from __future__ import annotations

import json
from typing import Any

from ..contracts import OptimizationContext
from .base import (
    DeterministicOptimizer,
    InvalidTransform,
    TransformOutcome,
)

#: Keys the compactor ignores when compressing a JSON object of settings.
_SEPARATORS = (",", ":")


class JsonCompactor(DeterministicOptimizer):
    name = "json"
    version = "1.0.0"
    content_types = frozenset({"json"})

    def __init__(
        self,
        *,
        remove_null_fields: bool = False,
        remove_empty_fields: bool = False,
        preserve_key_order: bool = True,
    ) -> None:
        # §6.1 initial parameters: all defaults off / preserved. The two
        # removal switches are rejected when set: this build is lossless.
        if remove_null_fields or remove_empty_fields:
            raise ValueError(
                "json compactor is lossless: remove_null_fields and "
                "remove_empty_fields must be False"
            )
        if not preserve_key_order:
            raise ValueError("json compactor preserves key order")
        self._preserve_key_order = preserve_key_order

    def _transform(
        self,
        context: OptimizationContext,
        text: str,
        *,
        over_budget: Any,
    ) -> TransformOutcome:
        if over_budget():
            raise TimeoutError("budget")
        try:
            parsed = json.loads(text)
        except (ValueError, RecursionError) as exc:
            raise InvalidTransform("json_parse_error", "input is not JSON") from exc
        compact = json.dumps(
            parsed,
            ensure_ascii=False,
            separators=_SEPARATORS,
            sort_keys=False,
        )
        return TransformOutcome(
            text=compact,
            facts=(("chars_before", len(text)), ("chars_after", len(compact))),
            notes=("lossless",),
        )

    def _validate(self, original: str, transformed: str) -> None:
        # §6.1: validate the transformed payload by parsing it again, and
        # assert exact structural equivalence — both order and value.
        try:
            before = json.loads(original)
        except (ValueError, RecursionError) as exc:
            raise InvalidTransform("json_parse_error", "original is not JSON") from exc
        try:
            after = json.loads(transformed)
        except (ValueError, RecursionError) as exc:
            raise InvalidTransform("json_reparse_error", "output is not JSON") from exc
        if before != after:
            raise InvalidTransform("json_semantic_mismatch", "JSON semantics changed")
        if _key_order(before) != _key_order(after):
            raise InvalidTransform("json_key_order_changed", "key order changed")
        if json.dumps(before, sort_keys=False) != json.dumps(after, sort_keys=False):
            raise InvalidTransform("json_roundtrip_mismatch", "round-trip differs")


def _key_order(value: Any) -> Any:
    """A structure of ordered key lists mirroring JSON container nesting."""

    if isinstance(value, dict):
        return [(key, _key_order(item)) for key, item in value.items()]
    if isinstance(value, list):
        return [_key_order(item) for item in value]
    # Types compare by exact type so 1 vs 1.0 vs True are not collapsed.
    return (type(value).__name__, value)
