"""PL3-T1-03: deterministic replay of a recorded routing decision.

The monitor shows live state. This module answers the other question: given a
recorded decision (the ``REQUEST_LOG`` entry shape), what does the monitor
show for it, and does that view reproduce byte for byte on every replay?

Determinism rules, each pinned by a test:

* No clock, no randomness, no process state. The record is the only input.
* Key order in the record cannot change the output: rendering sorts keys.
* An absent cost stays absent (``None`` + ``not_calculable``); it never
  becomes ``0``. A measured ``0.0`` stays ``0.0``.
* No content. The projection names only ids, counts, status and cost.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, Final

from .export_guard import violations
from .export_schema import COST_STATUS_MEASURED, COST_STATUS_NOT_CALCULABLE

DECISION_REPLAY_VERSION: Final = 1


def _tokens(record: Mapping[str, Any]) -> tuple[Any, Any, Any]:
    """Accept the ledger's ``tokens`` triple or the three explicit keys."""
    tokens = record.get("tokens")
    if isinstance(tokens, Sequence) and not isinstance(tokens, (str, bytes)) and len(tokens) == 3:
        return tokens[0], tokens[1], tokens[2]
    return (
        record.get("prompt_tokens"),
        record.get("completion_tokens"),
        record.get("total_tokens"),
    )


def _attempt_count(record: Mapping[str, Any]) -> int | None:
    """Attempt count only — never attempt bodies (PL3 no-content rule).

    The ledger stores an int count; error payloads carry a list of
    deployment names. Either form reduces to the count; anything else
    (a dict of attempt bodies, a stray object) drops to ``None`` so
    content cannot ride through the replay projection.
    """
    attempts = record.get("attempts")
    if isinstance(attempts, bool):
        return None
    if isinstance(attempts, int):
        return attempts
    if isinstance(attempts, Sequence) and not isinstance(attempts, (str, bytes)):
        return len(attempts)
    return None


def _safe_text(value: Any, field: str = "") -> Any:
    """Drop a value the export guard refuses at the replay seam (PL3-T2-01).

    SEC-03: the full guard runs, not only the credential-shape check, so a
    forbidden field name is refused as well as a credential-shaped value.
    """
    if violations({field or "value": value}):
        return None
    return value


def replay_decision(record: Mapping[str, Any]) -> dict[str, Any]:
    """Canonical view of one recorded decision. Pure and repeatable."""
    prompt, completion, total = _tokens(record)
    status = record.get("status")
    cost = record.get("actual_cost_usd")
    return {
        "replay_version": DECISION_REPLAY_VERSION,
        "request_id": _safe_text(record.get("request_id"), "request_id"),
        "protocol": _safe_text(record.get("protocol"), "protocol"),
        "requested_model": _safe_text(record.get("requested_model"), "requested_model"),
        "deployment": _safe_text(record.get("deployment"), "deployment"),
        "status": status,
        "success": status < 400 if isinstance(status, int) else None,
        "failure_category": _safe_text(record.get("failure_category"), "failure_category"),
        "latency_ms": record.get("latency_ms"),
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
        "actual_cost_usd": cost,
        "cost_status": COST_STATUS_MEASURED if cost is not None else COST_STATUS_NOT_CALCULABLE,
        "route_decision_id": _safe_text(
            record.get("route_decision_id") or record.get("request_id"),
            "route_decision_id",
        ),
        "selection_reason": _safe_text(record.get("selection_reason"), "selection_reason"),
        "attempts": _attempt_count(record),
        "surface": _safe_text(record.get("surface"), "surface"),
    }


def render_decision(record: Mapping[str, Any]) -> str:
    """Stable text for one decision: sorted keys, no whitespace drift."""
    return json.dumps(
        replay_decision(record), sort_keys=True, separators=(",", ":"), default=str
    )
