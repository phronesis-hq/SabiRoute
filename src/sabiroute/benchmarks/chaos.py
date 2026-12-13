"""A7 — one prompt, N deployments, side by side.

Phases 12 and 14 both describe benchmark evidence the repository does not have:
the scoring formula's inputs are reported as synthetic, and the benchmark phase
is Planned. This module produces real evidence the cheapest way available —
send the same request to several named deployments concurrently and measure what
comes back.

Three rules keep it from becoming a policy bypass (FS-001 goal 4):

* **It is not on the routing path.** Selection, capability filtering and health
  filtering are not consulted. The caller names the branches.
* **It is admin-only.** The endpoint sits behind ``require_admin_key`` like
  every other admin route; no client credential reaches it.
* **It is bounded.** A hard branch cap, a per-branch timeout, and a max-token
  ceiling. An unbounded fan-out is a denial-of-service tool with a benchmark
  label.

What it reports is measured, never inferred: latency from the same
``perf_counter`` bracket the request path uses, tokens from the upstream usage
object, and cost from the deployment's configured price — with unknown cost
reported as ``null`` rather than assumed to be zero.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ..providers.litellm_client import LiteLLMClientError
from ..providers.protocol import EngineClient
from ..providers.registry import ProviderRegistry
from ..routing.router import RouteDecision

#: Hard ceiling on branches per call. Eight is enough to compare every
#: OpenAI-compatible deployment in the catalog and small enough that one
#: admin request cannot saturate the provider rate limits of a shared account.
MAX_BRANCHES = 8

#: Per-branch deadline. The client has its own timeout; this is the outer
#: bound so one hung provider cannot hold the whole comparison open.
DEFAULT_BRANCH_TIMEOUT_SECONDS = 60.0


@dataclass(frozen=True, slots=True)
class BranchResult:
    """One deployment's measured answer to the shared prompt."""

    deployment: str
    ok: bool
    status: int
    latency_ms: int
    output: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    cost_usd: Decimal | None
    failure_category: str | None
    error: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "deployment": self.deployment,
            "ok": self.ok,
            "status": self.status,
            "latency_ms": self.latency_ms,
            "output": self.output,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": str(self.cost_usd) if self.cost_usd is not None else None,
            "failure_category": self.failure_category,
            "error": self.error,
        }


def classify(exc: LiteLLMClientError) -> str:
    """The CLAUDE.md §7 failure class for one client error. Never "unknown"."""
    if getattr(exc, "timed_out", False):
        return "timeout"
    status = getattr(exc, "status_code", None)
    if status is None:
        return "transport"
    if status in (401, 403):
        return "auth"
    if status == 429:
        return "rate_limit"
    if status >= 500:
        return "server"
    return "client"


def _usage(body: Mapping[str, Any]) -> tuple[int | None, int | None, int | None]:
    usage = body.get("usage")
    if not isinstance(usage, Mapping):
        return None, None, None
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    total = usage.get("total_tokens")
    return (
        prompt if isinstance(prompt, int) else None,
        completion if isinstance(completion, int) else None,
        total if isinstance(total, int) else None,
    )


def _cost(
    deployment: Any,
    prompt_tokens: int | None,
    completion_tokens: int | None,
) -> Decimal | None:
    input_price = deployment.input_cost_per_million_tokens
    output_price = deployment.output_cost_per_million_tokens
    if input_price is None or output_price is None:
        return None
    if prompt_tokens is None or completion_tokens is None:
        return None
    million = Decimal(1_000_000)
    return (Decimal(prompt_tokens) * Decimal(input_price) / million) + (
        Decimal(completion_tokens) * Decimal(output_price) / million
    )


async def _run_branch(
    client: EngineClient,
    registry: ProviderRegistry,
    name: str,
    messages: Sequence[Mapping[str, Any]],
    *,
    max_tokens: int,
    temperature: float | None,
    timeout_seconds: float,
) -> BranchResult:
    deployment = registry.get(name)
    decision = RouteDecision(
        deployment=name,
        provider=deployment.provider,
        reason="chaos:explicit",
    )
    started = time.perf_counter()
    try:
        body = await asyncio.wait_for(
            client.chat_completion(
                decision,
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
            ),
            timeout=timeout_seconds,
        )
    except TimeoutError:
        return BranchResult(
            deployment=name,
            ok=False,
            status=504,
            latency_ms=int(round((time.perf_counter() - started) * 1000)),
            output=None,
            prompt_tokens=None,
            completion_tokens=None,
            total_tokens=None,
            cost_usd=None,
            failure_category="timeout",
            error=f"branch exceeded {timeout_seconds:.0f}s",
        )
    except LiteLLMClientError as exc:
        return BranchResult(
            deployment=name,
            ok=False,
            status=getattr(exc, "status_code", None) or 502,
            latency_ms=int(round((time.perf_counter() - started) * 1000)),
            output=None,
            prompt_tokens=None,
            completion_tokens=None,
            total_tokens=None,
            cost_usd=None,
            failure_category=classify(exc),
            error=str(exc),
        )

    elapsed_ms = int(round((time.perf_counter() - started) * 1000))
    prompt_tokens, completion_tokens, total_tokens = _usage(body)
    choices = body.get("choices")
    output: str | None = None
    if isinstance(choices, list) and choices:
        message = choices[0].get("message") if isinstance(choices[0], Mapping) else None
        if isinstance(message, Mapping):
            content = message.get("content")
            output = content if isinstance(content, str) else None
    return BranchResult(
        deployment=name,
        ok=True,
        status=200,
        latency_ms=elapsed_ms,
        output=output,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        cost_usd=_cost(deployment, prompt_tokens, completion_tokens),
        failure_category=None,
        error=None,
    )


async def run_branches(
    client: EngineClient,
    registry: ProviderRegistry,
    deployments: Sequence[str],
    messages: Sequence[Mapping[str, Any]],
    *,
    max_tokens: int = 256,
    temperature: float | None = None,
    timeout_seconds: float = DEFAULT_BRANCH_TIMEOUT_SECONDS,
) -> list[BranchResult]:
    """Send one request to every named deployment concurrently and collect results."""
    if not deployments:
        raise ValueError("At least one deployment is required.")
    if len(deployments) > MAX_BRANCHES:
        raise ValueError(f"At most {MAX_BRANCHES} branches may be compared.")
    if len(set(deployments)) != len(deployments):
        raise ValueError("Duplicate deployments in the branch list.")

    return list(
        await asyncio.gather(
            *(
                _run_branch(
                    client,
                    registry,
                    name,
                    messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    timeout_seconds=timeout_seconds,
                )
                for name in deployments
            )
        )
    )


__all__ = [
    "DEFAULT_BRANCH_TIMEOUT_SECONDS",
    "MAX_BRANCHES",
    "BranchResult",
    "classify",
    "run_branches",
]
