"""FS-010 phase 41: executing a local fallback and its visibility surfaces.

Split from :mod:`sabiroute.routing.local_fallback` on purpose. That module
decides; this one performs the call and builds the three surfaces spec §4
requires. Keeping them apart means the decision stays testable with no client,
and the call stays a thin, auditable wrapper.

Spec §4 is the whole point of this file: a response that came from a local
model and does not carry the header, the body field **and** the decision-record
fields is a bug. The helpers here make all three come from one plan object, so
a caller cannot produce two of them and forget the third.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..providers.litellm_client import LiteLLMStream
from ..providers.protocol import EngineClient
from .local_fallback import FallbackPlan
from .router import RouteDecision

#: Response header naming the fallback. Lower-case because Starlette normalises
#: header names on the wire; the value is what a caller reads.
FALLBACK_HEADER = "x-sabiroute-fallback"
FALLBACK_PROVIDER_HEADER = "x-sabiroute-fallback-provider"
FALLBACK_DEGRADED_HEADER = "x-sabiroute-fallback-degraded"

#: The additive body key. Existing clients ignore unknown keys, so this is
#: safe to add to an OpenAI-compatible envelope.
FALLBACK_BODY_KEY = "sabiroute"


def build_local_decision(plan: FallbackPlan) -> RouteDecision:
    """A :class:`RouteDecision` pointing at the plan's local deployment.

    The client only reads ``deployment`` from the decision, but the rest is
    filled so a decision record built from it is honest about where the answer
    came from.
    """
    if plan.deployment is None:
        raise ValueError("a fallback plan with no deployment cannot be executed")
    return RouteDecision(
        deployment=plan.deployment.name,
        provider=plan.deployment.provider,
        reason="local_fallback",
        priority=0,
        metadata={"kind": "local", "cost_basis": "local"},
    )


async def execute_fallback(
    client: EngineClient,
    plan: FallbackPlan,
    messages: Sequence[Mapping[str, Any]],
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
    extras: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Perform the local call. Raises whatever the client raises.

    The caller owns the failure policy (spec §6): a local failure returns the
    **original** cloud error, so this function deliberately does not swallow
    anything.
    """
    decision = build_local_decision(plan)
    return await client.chat_completion(
        decision,
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
        **dict(extras or {}),
    )


def fallback_headers(plan: FallbackPlan) -> dict[str, str]:
    """The response headers for a served fallback (spec §4.1)."""
    if plan.provider is None:
        return {}
    headers = {
        FALLBACK_HEADER: "local",
        FALLBACK_PROVIDER_HEADER: plan.provider,
    }
    if plan.degraded:
        headers[FALLBACK_DEGRADED_HEADER] = "true"
    return headers


async def execute_fallback_stream(
    client: EngineClient,
    plan: FallbackPlan,
    messages: Sequence[Mapping[str, Any]],
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
    extras: Mapping[str, Any] | None = None,
) -> LiteLLMStream:
    """Open the local call as a stream (R-DB-03 / QA-05).

    The non-streaming path has always been able to fall back; the streaming
    path refused, so a client that asked for ``stream: true`` got the cloud
    error even when a healthy local model was configured to serve it. This
    is the same call as :func:`execute_fallback`, opened as SSE.

    The client raises before returning on an HTTP error, so a local model
    that is down fails here rather than mid-stream. The caller still owns
    the failure policy (spec §6): a local failure returns the **original**
    cloud error.
    """
    if plan.deployment is None:
        raise ValueError("a fallback plan with no deployment cannot be executed")
    return await client.start_chat_completion_stream(
        build_local_decision(plan),
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
        **(dict(extras) if extras else {}),
    )


def fallback_body_field(plan: FallbackPlan) -> dict[str, Any]:
    """The additive body field for a served fallback (spec §4.2)."""
    return {
        FALLBACK_BODY_KEY: {
            "fallback": {
                "provider": plan.provider,
                "reason": plan.reason.value,
                "degraded": plan.degraded,
                "stripped": list(plan.stripped),
            }
        }
    }


def apply_fallback_to_body(
    body: dict[str, Any], plan: FallbackPlan
) -> dict[str, Any]:
    """Return ``body`` with the fallback field merged in.

    Merged rather than replaced: ``sabiroute`` may already carry other keys,
    and a fallback must not erase them.
    """
    existing = body.get(FALLBACK_BODY_KEY)
    merged: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
    merged.update(fallback_body_field(plan)[FALLBACK_BODY_KEY])
    updated = dict(body)
    updated[FALLBACK_BODY_KEY] = merged
    return updated


def decision_record_fields(plan: FallbackPlan) -> dict[str, Any]:
    """The decision-record fields for a served fallback (spec §4.3).

    ``fallback_used`` is the field a query filters on; the rest explain it.
    """
    return {
        "fallback_used": plan.attempted,
        "fallback_provider": plan.provider,
        "fallback_reason": plan.reason.value,
        "fallback_degraded": plan.degraded,
        "fallback_stripped": list(plan.stripped),
    }


def strip_unsupported_features(
    messages: Sequence[Mapping[str, Any]],
    extras: Mapping[str, Any],
    stripped: Sequence[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Remove the features named in ``stripped`` from a request.

    Only called under ``allow-degraded``. Tools are dropped from ``extras``;
    image content parts are dropped from messages, and a message left with no
    parts is reduced to empty text. The caller labels the response, so the
    caller always knows what it lost.
    """
    stripped_set = set(stripped)
    new_extras = dict(extras)
    if "tool_use" in stripped_set:
        new_extras.pop("tools", None)
        new_extras.pop("tool_choice", None)

    new_messages: list[dict[str, Any]] = []
    for message in messages:
        content = message.get("content")
        if "vision" in stripped_set and isinstance(content, list):
            kept_parts = [
                part
                for part in content
                if not (isinstance(part, dict) and part.get("type") == "image_url")
            ]
            if not kept_parts:
                # Nothing but images: keep the turn as empty text rather than
                # dropping it, so the conversation shape is preserved.
                kept_parts = [{"type": "text", "text": ""}]
            updated = dict(message)
            updated["content"] = kept_parts
            new_messages.append(updated)
        else:
            new_messages.append(dict(message))
    return new_messages, new_extras
