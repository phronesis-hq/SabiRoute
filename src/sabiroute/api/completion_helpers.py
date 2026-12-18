"""R-DB-09: the pure helpers of the completion pipeline.

Split out of :mod:`sabiroute.api.completions` by stage, with no behaviour
change: every function here was moved verbatim. They are the parts of the
pipeline that touch no request state -- token accounting, SSE frame
inspection, error classification, and cost provenance -- so they can be
read and tested without standing up a gateway.

``completions`` re-exports each name, so existing imports keep working.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from fastapi.responses import JSONResponse

from ..context_intelligence.token_accounting import CacheUsage, parse_provider_cache_usage
from ..cost import CostProvenance, resolve_actual_cost
from ..gateway import GatewayState
from ..providers.protocol import EngineError
from ..security.budgets import UnsupportedBudgetRequest, estimate_input_tokens


def _has_image_content(messages: Any) -> bool:
    """True when any message carries an image content part (FS-010 §3.1)."""
    if not isinstance(messages, list):
        return False
    for message in messages:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if isinstance(part, dict) and part.get("type") == "image_url":
                return True
    return False


def _estimate_prompt_tokens(messages: Any) -> int:
    """Conservative prompt-token estimate for the FS-010 context gate.

    Reuses the byte-based estimator the budget layer already trusts. A
    multimodal request cannot be estimated by it, and returns 0: the vision
    capability gate is what decides those, and guessing a size here would
    refuse a request the gate had already approved.
    """
    if not isinstance(messages, list):
        return 0
    try:
        return estimate_input_tokens(messages)
    except UnsupportedBudgetRequest:
        return 0


def _error_category(exc: EngineError) -> str:
    if exc.status_code is None:
        return "timeout" if exc.timed_out else "transport"
    if exc.status_code in {401, 403}:
        return "auth"
    if exc.status_code == 429:
        return "rate_limit"
    if exc.status_code >= 500:
        return "server"
    return "client"


def _record_usage(state: GatewayState, deployment: str, body: dict[str, Any]) -> None:
    usage = _usage_object(body)
    if not isinstance(usage, dict):
        return

    prompt_tokens = _safe_token_count(usage.get("prompt_tokens"))
    completion_tokens = _safe_token_count(usage.get("completion_tokens"))
    if prompt_tokens is None and completion_tokens is None:
        return
    state.usage.record(
        model=deployment,
        prompt_tokens=prompt_tokens or 0,
        completion_tokens=completion_tokens or 0,
    )


def _usage_object(body: Any) -> dict[str, Any] | None:
    if not isinstance(body, dict):
        return None
    usage = body.get("usage")
    if not isinstance(usage, dict) and isinstance(body.get("error"), dict):
        usage = body["error"].get("usage")
    return usage if isinstance(usage, dict) else None


def _safe_token_count(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _cache_usage(body: Any) -> CacheUsage | None:
    """TE-1: the provider-reported cache fields of one response body.

    ``None`` when the body carries no usage object; otherwise exactly what
    the provider reported — missing fields stay ``None``, never ``0``.
    """

    usage = _usage_object(body)
    if usage is None:
        return None
    return parse_provider_cache_usage(usage)


def _actual_tokens(body: Any) -> tuple[int | None, int | None, int | None] | None:
    usage = _usage_object(body)
    if usage is None:
        return None
    prompt = _safe_token_count(usage.get("prompt_tokens"))
    completion = _safe_token_count(usage.get("completion_tokens"))
    total = _safe_token_count(usage.get("total_tokens"))
    if total is None and prompt is not None and completion is not None:
        total = prompt + completion
    if prompt is None and completion is None and total is None:
        return None
    return prompt, completion, total


def _sum_actual_tokens(
    parts: list[tuple[int | None, int | None, int | None]],
) -> tuple[int | None, int | None, int | None]:
    prompt_values = [part[0] for part in parts if part[0] is not None]
    completion_values = [part[1] for part in parts if part[1] is not None]
    total_values = [part[2] for part in parts if part[2] is not None]
    prompt = sum(prompt_values) if prompt_values else None
    completion = sum(completion_values) if completion_values else None
    total = sum(total_values) if total_values else None
    if total is None and prompt is not None and completion is not None:
        total = prompt + completion
    return prompt, completion, total


def _error_response(
    status_code: int,
    message: str,
    error_type: str,
    **extra: Any,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"message": message, "type": error_type, **extra}},
    )


def _sse_data(frame: bytes) -> list[str]:
    return [
        line[5:].strip()
        for line in frame.decode("utf-8", errors="replace").splitlines()
        if line.startswith("data:")
    ]


def _sse_usage(frame: bytes) -> dict[str, Any] | None:
    for data in _sse_data(frame):
        if data == "[DONE]":
            continue
        try:
            event = json.loads(data)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and isinstance(event.get("usage"), dict):
            return event
    return None


def _cost_provenance(
    state: GatewayState,
    parts: list[tuple[str, tuple[int | None, int | None, int | None]]],
    has_unknown_usage: bool,
) -> CostProvenance:
    """Labelled actual cost for one logical request.

    The parts are joined to config prices, currency and price_version here, then
    handed to :func:`sabiroute.cost.resolve_actual_cost`. That function owns the
    cost/provenance invariant, so returning a priced figure under an ``unknown``
    label — or summing two units — is impossible by construction rather than by
    the caller remembering to check.
    """
    # Prices are authoritative on the registered deployment; currency and the
    # price label come from the matching config entry, which is where an owner
    # sets them.
    config = getattr(state, "config", None)
    entries = {
        getattr(entry, "model_name", None): entry
        for entry in getattr(config, "model_list", ()) or ()
    }
    joined = []
    for deployment, (prompt, completion, _total) in parts:
        entry = entries.get(deployment)
        registered = None
        try:
            registered = state.registry.get(deployment)
        except Exception:
            registered = None
        joined.append(
            (
                deployment,
                getattr(registered, "input_cost_per_million_tokens", None),
                getattr(registered, "output_cost_per_million_tokens", None),
                prompt,
                completion,
                getattr(entry, "currency", None),
                getattr(entry, "price_version", None),
            )
        )
    return resolve_actual_cost(
        joined,
        has_unknown_usage=has_unknown_usage,
        config_currency=getattr(config, "currency", None),
    )


def _actual_cost(
    state: GatewayState,
    parts: list[tuple[str, tuple[int | None, int | None, int | None]]],
    has_unknown_usage: bool,
) -> Decimal | None:
    """Backwards-compatible view of the labelled cost."""
    return _cost_provenance(state, parts, has_unknown_usage).cost_usd


def _cost_fields(state: GatewayState, provenance: CostProvenance) -> dict[str, Any]:
    """FS-003 provenance columns, taken verbatim from the resolved record."""
    if provenance.currency_mismatch:
        try:
            state.metrics.record_cost_currency_mismatch()
        except Exception:  # pragma: no cover - a metric must never fail a request
            pass
    return {
        "cost_source": provenance.cost_source,
        "currency": provenance.currency,
        "price_version": provenance.price_version,
    }
