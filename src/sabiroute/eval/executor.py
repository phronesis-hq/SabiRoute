"""The one place the shadow runner touches a provider (FS-012 §2.1).

Kept in its own module so the runner can be tested with a fake executor and
never imports a client, and so the live path never imports this file.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from ..providers.protocol import EngineError, build_default_engine
from ..routing.router import RouteDecision
from .runner import CallResult, Executor


def _text_of(body: Any) -> str:
    """The assistant text of an OpenAI-shaped completion, or ``""``."""
    if not isinstance(body, dict):
        return ""
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    # A tool-call-only response: hand the assertion the tool calls as JSON so
    # the `tool_call` kind can find them.
    if message.get("tool_calls"):
        import json

        return json.dumps({"tool_calls": message["tool_calls"]})
    return ""


def _cost_of(body: Any) -> float:
    if not isinstance(body, dict):
        return 0.0
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return 0.0
    cost = usage.get("cost")
    return float(cost) if isinstance(cost, (int, float)) else 0.0


def litellm_executor(
    base_url: str | None = None,
    api_key: str | None = None,
) -> Executor:
    """Build an executor that sends each case to LiteLLM as a deployment alias.

    A route id is used as the deployment alias, so a shadow run exercises the
    same alias a live request would be routed to.
    """
    client = build_default_engine(
        base_url=base_url or os.environ.get("LITELLM_BASE_URL", "http://127.0.0.1:4000"),
        api_key=api_key or os.environ.get("LITELLM_API_KEY"),
    )

    def execute(route: str, prompt: str) -> CallResult:
        decision = RouteDecision(deployment=route, provider="litellm")
        started = time.monotonic()
        try:
            body = asyncio.run(
                client.chat_completion(
                    decision,
                    [{"role": "user", "content": prompt}],
                    temperature=0.0,
                )
            )
        except EngineError as exc:
            return CallResult(
                latency_ms=(time.monotonic() - started) * 1000.0,
                error_class="route_unreachable" if exc.status_code is None else "route_error",
            )
        return CallResult(
            text=_text_of(body),
            cost_usd=_cost_of(body),
            latency_ms=(time.monotonic() - started) * 1000.0,
        )

    return execute
