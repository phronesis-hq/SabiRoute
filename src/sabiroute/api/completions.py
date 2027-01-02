"""OpenAI-compatible chat completions with health-aware routing and fallback."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from collections.abc import AsyncIterator, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from decimal import ROUND_FLOOR, Decimal
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..cache.cache_metrics import EXACT_LAYER, SEMANTIC_LAYER
from ..cache.media_cache import (
    BYPASS_NO_MEDIA,
    MEDIA_CACHE_HEADER,
    MediaCache,
    iter_inline_media,
    media_digest,
)
from ..cache.response_cache import CACHE_HEADER, cache_key, cacheability
from ..cache.semantic_cache import (
    SEMANTIC_HIT,
    SIMILARITY_HEADER,
    embed_for_lookup,
)
from ..capabilities import RequestType, classify_request
from ..config.validation import resolve_optimization_policy
from ..context_intelligence.cache import align as align_cache_prefix
from ..context_intelligence.token_accounting import CacheUsage, summarize_cache_usage
from ..conversations.store import CONVERSATION_HEADER
from ..cost import (
    COST_SOURCE_LOCAL,
    COST_SOURCE_UNKNOWN,
    CostProvenance,
)
from ..freepool.eligibility import (
    FREE_CHAT_MARKER,
    FREE_POOL_NO_CAPABLE_DEPLOYMENT,
    FREE_POOL_ROUTE_CONFIGURATION_ERROR,
    FREE_POOL_UNAVAILABLE,
    FREE_POOL_UNMAPPED_DEPLOYMENT,
    SHARED_INFERENCE_DISABLED,
    deny_reason_for_evaluation,
    evaluate_free_pool,
    shared_inference_denial,
)
from ..gateway import GatewayState
from ..idempotency import payload_fingerprint
from ..intelligence.dataset import FEATURE_SCHEMA_VERSION, make_pre_routing_snapshot
from ..memory.injection import INJECTION_HEADER
from ..memory.lifecycle import get_settings as get_memory_settings
from ..memory.retrieval import (
    RetrievalOutcome,
    memory_cap_bytes,
)
from ..memory.retrieval import (
    assemble as assemble_memory,
)
from ..memory.trust import Capability as MemoryCapability
from ..memory.trust import can_read as memory_can_read
from ..monitoring.request_log import REQUEST_LOG
from ..providers.protocol import EngineError
from ..providers.registry import credential_route_id

if TYPE_CHECKING:
    from ..providers.litellm_client import LiteLLMStream
from ..quotas import (
    QUOTA_EXCEEDED,
    QUOTA_MAX_TOKENS_REQUIRED,
    QUOTA_UNAVAILABLE,
    quota_reset_at,
    quota_window_start,
)
from ..request_transform import run as run_transform
from ..request_transform import transform_usage_record
from ..routing.hedge_metering import HedgeMeter
from ..routing.hedge_race import RaceResult, run_hedged
from ..routing.hedging import HedgeRequest, plan_hedge
from ..routing.local_fallback import RequestRequirements, plan_fallback
from ..routing.local_fallback_exec import (
    apply_fallback_to_body,
    execute_fallback,
    execute_fallback_stream,
    fallback_headers,
    strip_unsupported_features,
)
from ..routing.policies import RoutingPolicy
from ..routing.router import NoCapableDeploymentError, NoHealthyDeploymentError
from ..security.auth import require_client_key
from ..security.budgets import UnsupportedBudgetRequest, estimate_input_tokens, estimated_cost_usd
from ..security.keys import (
    MAX_USER_ID_CHARS,
    SABI_USER_ID_FIELD,
    ApiKeyIdentity,
    RequestUsageEvent,
    UsageEventValidationError,
)
from ..security.redaction import redact_secrets
from ..security.tool_policy import (
    STREAM_HEADER,
    ToolPolicyError,
    allowlist_for,
    apply_to_body,
    decision_headers,
    filter_stream_frames,
)
from ..security.workspace_budgets import (
    WorkspaceBudgetRefusal,
    admission_order,
    evaluate_admission,
    usd_to_micro_usd,
    workspace_refusal_body,
)

# R-DB-09: the pure helpers now live in ``completion_helpers``. They are
# re-exported here so every existing import path keeps working; the
# ``__all__``-style re-export is deliberate, not an unused import.
from .completion_helpers import (
    _actual_cost,
    _actual_tokens,
    _cache_usage,
    _cost_fields,
    _cost_provenance,
    _error_category,
    _error_response,
    _estimate_prompt_tokens,
    _has_image_content,
    _record_usage,
    _safe_token_count,
    _sse_data,
    _sse_usage,
    _sum_actual_tokens,
    _usage_object,
)

# R-DB-09: ``_safe_token_count`` and ``_usage_object`` are re-exported for
# the accounting tests, which import them from here; nothing in this module
# calls them directly any more.
_ = (_safe_token_count, _usage_object)

router = APIRouter(tags=["completions"], dependencies=[Depends(require_client_key)])

# Non-5xx statuses that a different deployment may still resolve
# (expired key on one provider, quota exhausted, throttling).
RETRYABLE_STATUS_CODES = {401, 403, 429}
logger = logging.getLogger(__name__)

#: Recent-request ring size. Bounded so the console can never become a log
#: store, and small enough that `/admin/requests/recent` stays a few KB.
RECENT_REQUESTS_MAXLEN = 50


class UnknownModelError(KeyError):
    """Raised when a requested model matches neither alias nor policy."""


#: Hard caps on user-controlled request shape. Conservative values that
#: admit every supported use case while bounding validation, telemetry, and
#: provider payloads. Operators cannot raise these via environment; they are
#: release constants, not tuning knobs.
MAX_MESSAGES_PER_REQUEST = 256
MAX_MESSAGE_CHARS = 500_000


#: BYOK-0 deny-list, normalized to lowercase alphanumerics only. Owner decision
#: D-R3-1: the gateway owns provider credentials, so a caller supplying or
#: overriding them is denied outright rather than silently stripped.
#:
#: ``apikey``/``apibase``/``authorization`` are credential channels.
#: ``customllmprovider``/``provider`` are provider-*identity* selectors, which
#: D-R3-1 also names: provider selection belongs to SabiRoute's routing layer,
#: not to the request body. (These two are a policy extension per D-R3-1, not a
#: proven live bypass — no provider call was made to demonstrate one.)
_FORBIDDEN_PROVIDER_FIELDS = frozenset(
    {
        "apikey",
        "apibase",
        "authorization",
        "customllmprovider",
        "provider",
    }
)

#: Bound on scanned nodes, so a hostile deeply-nested body cannot turn rejection
#: into an expensive walk. This bounds *work*, not depth: a legitimate JSON
#: Schema under ``tools[*].function.parameters`` nests deeper than any useful
#: depth cutoff, and the old depth rule denied those requests outright — an
#: OpenAI tool call carrying ``properties`` could not pass this guard at all
#: (reproduced on ``/v1/chat/completions`` as a 400).
_FORBIDDEN_SCAN_MAX_NODES = 4096


def _store_media(cache: MediaCache, identity: Any, body: Any) -> str:
    """Store a response's inline media and report what happened.

    ``hit`` means this tenant already held these exact bytes, ``miss`` means
    they were stored now, and ``bypass`` means the response carried no inline
    media at all. A hosted URL is never fetched, so it never reaches here.
    """
    assets = iter_inline_media(body)
    if not assets:
        cache.record_bypass(BYPASS_NO_MEDIA)
        return "bypass"
    outcome = "miss"
    for data in assets:
        digest = media_digest(data)
        if (
            cache.get(
                tenant_id=identity.project_id,
                project_id=identity.project_id,
                digest=digest,
            )
            is not None
        ):
            outcome = "hit"
            continue
        cache.put(
            tenant_id=identity.project_id,
            project_id=identity.project_id,
            data=data,
        )
    return outcome


def _normalize_field_name(value: Any) -> str:
    """Reduce a field name to lowercase alphanumerics.

    Drops case plus dash, underscore, dot, whitespace and unicode separator
    spelling differences, so ``api_key``, ``API-KEY``, ``api.key`` and
    ``"api key"`` all normalize to ``apikey``. Before this, the guard stripped
    only ``-`` and ``_``, so ``api.key``, ``"api key"``, ``"api_key "`` and
    ``"\\tapi_key"`` were admitted and forwarded to the provider.
    """
    return "".join(ch for ch in str(value).lower() if ch.isalnum())


def _contains_forbidden_provider_field(value: Any) -> bool:
    """True if any mapping key at any nesting level is provider credentials.

    Nesting is scanned because the request body is serialized to JSON and sent
    to LiteLLM verbatim: a credential under ``extra_body`` or ``litellm_params``
    reaches the provider exactly as a top-level one does.

    Traversal is iterative and bounded by a node count. Past the bound the scan
    fails *closed* — the body is refused rather than forwarded unscanned — so
    the bound itself can never become a bypass.

    Message *content* is never inspected — only mapping keys — so a user prompt
    that merely discusses API keys is unaffected.
    """
    stack: list[Any] = [value]
    visited = 0
    while stack:
        current = stack.pop()
        visited += 1
        if visited > _FORBIDDEN_SCAN_MAX_NODES:
            return True
        if isinstance(current, Mapping):
            for key, item in current.items():
                if _normalize_field_name(key) in _FORBIDDEN_PROVIDER_FIELDS:
                    return True
                stack.append(item)
        elif isinstance(current, (list, tuple)):
            stack.extend(current)
    return False


class ChatCompletionRequest(BaseModel):
    """OpenAI-compatible request body; unknown fields pass through."""

    model_config = ConfigDict(extra="allow")

    model: str = Field(min_length=1, max_length=256)
    messages: list[dict[str, Any]] = Field(min_length=1, max_length=MAX_MESSAGES_PER_REQUEST)
    sabi_route_request_type: RequestType | None = None


def _route_source_filter(policy: Any) -> dict[str, Any]:
    """C0: pass a route's allowed source types only when the route declares them.

    Empty routes pass no keyword at all, so default-off behaviour and any
    router test double keep the pre-C0 call shape.
    """
    allowed = getattr(policy, "allowed_source_types", ())
    return {"allowed_source_types": allowed} if allowed else {}

def _key_provider_filter(identity: Any) -> dict[str, Any]:
    """S2 (P-S2-08/09): pass the key's declared-provider allowlist, if any.

    ``None`` (every legacy key) passes no keyword at all, so the pre-S2 call
    shape is unchanged. A set is fail-closed inside ``evaluate_candidates``.
    """
    allowed = getattr(identity, "allowed_providers", None)
    return {"allowed_providers": allowed} if allowed is not None else {}


def _resolve_target(
    state: GatewayState, model: str, protocol: str | None = None
) -> tuple[list[str], RoutingPolicy]:
    """Resolve the requested model to candidate deployments and a policy.

    A request may name a deployment alias directly (``sabiroute-openai``)
    or a routing policy (``fast``, ``SabiRoute_Ultimate``). Policy
    requests fan out over the policy's deployments, or every registered
    deployment when the policy defines none.

    FS-007: on a protocol that declares aliases, its own entry is consulted
    first and shadows the shared name *only on that protocol*. The alias
    target is then resolved through the shared namespace, in exactly one hop:
    aliases never chain, so a target that happens to share a name with another
    alias resolves as the shared name, not as a second alias. ``protocol=None``
    (chat completions, and any caller that does not name a protocol) reads the
    shared namespace untouched — the pre-FS-007 path.

    Because that hop recurses with ``protocol=None``, the alias only selects a
    target *name*; the shared namespace then resolves that name. So an FS-005
    policy file that names the target still applies, and the two features
    compose rather than compete.
    """

    alias = model.strip()
    if protocol is not None:
        declared = getattr(state, "protocol_aliases", None) or {}
        target = declared.get(protocol, {}).get(alias)
        if target is not None:
            return _resolve_target(state, target)
    # FS-005: a policy file naming this alias outranks the alias itself.
    # Without this, the short-circuit below returns before the file's choice
    # is ever consulted, so the file changed nothing observable.
    chosen_by_file = alias in getattr(state, "policy_names", {})
    if state.registry.has_deployment(alias) and not chosen_by_file:
        return (
            [alias],
            RoutingPolicy(name="alias", max_attempts=2, strategy="priority"),
        )

    # A1: a combo is an explicit, user-authored chain. It resolves to the same
    # pair a policy does, so every downstream stage is unchanged. Resolution
    # order is deployment alias, then combo, then policy: a name that is a real
    # deployment must never be shadowed by a combo of the same name.
    combo_key = alias.lower()
    combos = getattr(state, "combos", None)
    if combos is not None and combos.has(combo_key):
        combo = combos.get(combo_key)
        return (
            list(combo.deployments),
            RoutingPolicy(
                name=f"combo:{combo.name}",
                deployments=list(combo.deployments),
                strategy=combo.strategy,
                max_attempts=combo.max_attempts,
            ),
        )

    # FS-005: a policy file may name the policy for this alias. That mapping is
    # what makes the file live; without it the merged table had no reader.
    policy_key = getattr(state, "policy_names", {}).get(alias) or alias.lower().removeprefix(
        "sabiroute_"
    )
    try:
        policy = state.policies.get(policy_key)
    except ValueError as exc:
        raise UnknownModelError(model) from exc

    candidates = policy.deployments or [
        deployment.name for deployment in state.registry.list_deployments()
    ]
    return candidates, policy


def _deadline_at(request: Any) -> float | None:
    """Absolute monotonic deadline published by DeadlineMiddleware, if any."""
    state = getattr(request, "state", None)
    value = getattr(state, "sabiroute_deadline_at", None)
    return value if isinstance(value, (int, float)) else None


def _deadline_expired(request: Any) -> bool:
    """Whether this request's absolute deadline has passed, if one exists.

    The middleware enforces the deadline by cancelling the downstream task,
    which arrives here as CancelledError — indistinguishable from a caller
    disconnect without comparing against the published instant.
    """
    deadline_at = _deadline_at(request)
    return deadline_at is not None and time.monotonic() >= deadline_at


class RecentRequests:
    """Bounded per-request telemetry for the console's Recent Requests panel.

    Six fields only, and deliberately nothing else: no prompt text, no
    response text, no client IP, no API key, no request body. This is
    telemetry, not a transcript. The console's acceptance test A13 greps
    this append path for message content and must find none.

    Scope is one process. A restart clears the ring, which is the honest
    behaviour: ``os.execv`` starts a new process with no request history.
    """

    __slots__ = ("_items",)

    def __init__(self, maxlen: int = RECENT_REQUESTS_MAXLEN) -> None:
        self._items: deque[dict[str, Any]] = deque(maxlen=maxlen)

    def record(
        self,
        *,
        route: str | None,
        status: int,
        latency_ms: float,
        tokens: int | None,
        category: str,
    ) -> None:
        """Append one finished request. Never raises into the request path."""
        try:
            self._items.append(
                {
                    "ts": datetime.now(UTC).isoformat(timespec="seconds"),
                    "route": route,
                    "status": int(status),
                    "latency_ms": int(round(latency_ms)),
                    "tokens": tokens,
                    "category": category,
                }
            )
        except Exception:  # pragma: no cover - telemetry must never break a request
            logger.debug("recent-request record failed", exc_info=True)

    def snapshot(self) -> list[dict[str, Any]]:
        """Newest first, as a plain list safe to serialise by the admin router."""
        return list(reversed(self._items))

    def clear(self) -> None:
        self._items.clear()


#: Process-wide ring read by ``GET /admin/requests/recent``.
RECENT_REQUESTS = RecentRequests()


def _export_otel(state: Any, fields: dict[str, Any]) -> None:
    """PL3-T2-02: an exporter failure must never fail the request.

    The built-in exporter already catches its own errors, but the seam is a
    protocol, and a third-party implementation that raises would otherwise
    turn a successful completion into a 500. ``CancelledError`` is a
    ``BaseException`` and still propagates, so cancellation is unaffected.
    """
    dropped_before = getattr(state.otel, "dropped_total", 0)
    try:
        state.otel.export_request(fields)
    except Exception: # noqa: BLE001 - telemetry must never break a request
        logger.warning("OpenTelemetry export raised; ignored.", exc_info=True)
    else:
        # PL3-T2-02: an exporter that swallows its own failure internally
        # never raises here; sync its self-counted drops into Metrics.
        for _ in range(max(0, getattr(state.otel, "dropped_total", 0) - dropped_before)):
            state.metrics.record_exporter_drop()
        return
    try:
        state.metrics.record_exporter_drop()
    except Exception: # noqa: BLE001 - counting must never break a request
        pass


def _otel_fields(
    *,
    request_id: str,
    protocol: str,
    requested_model: str | None,
    deployment: str | None,
    attempts: list[Any],
    status: int,
    failure_category: str | None,
    latency_ms: float,
    tokens: tuple[int | None, int | None, int | None],
    actual_cost_usd: Decimal | None,
) -> dict[str, Any]:
    """The ids and counts an exported span may carry, and nothing else.

    The routing policy is read from the attempt events the router already
    built, so the span cannot disagree with the request log about which
    policy served the request. Every value here is a name, a number or a
    status — there is no field a prompt, a completion or a key could occupy.
    """
    policies = [
        item.get("routing_policy_id")
        for item in attempts
        if isinstance(item, dict) and item.get("routing_policy_id")
    ]
    return {
        "request_id": request_id,
        "protocol": protocol,
        "requested_model": requested_model,
        "deployment": deployment,
        "routing_policy": policies[0] if policies else None,
        "attempts": len(attempts),
        "status": int(status),
        "failure_category": failure_category,
        "latency_ms": round(latency_ms, 3),
        "prompt_tokens": tokens[0],
        "completion_tokens": tokens[1],
        "total_tokens": tokens[2],
        "actual_cost_usd": float(actual_cost_usd) if actual_cost_usd is not None else None,
        "route_decision_id": request_id,
        "selection_reason": next(
            (
                item.get("selection_reason")
                for item in attempts
                if isinstance(item, dict) and item.get("selection_reason")
            ),
            None,
        ),
    }


def _cache_key_for(
    state: GatewayState,
    *,
    identity: Any,
    payload: ChatCompletionRequest,
    candidates: list[str],
    stream: bool,
    extras: dict[str, Any],
    temperature: Any,
) -> str | None:
    """TBR-12: the cache key for this request, or ``None`` when it bypasses.

    D-12-C: only non-streaming, tool-free, ``temperature == 0`` requests to a
    known, priced deployment are cacheable. The deployment is the first
    candidate the router would consider, so a hit is only ever served for the
    deployment a miss would have chosen. A bypass is recorded with its reason
    so the admin surface can say why the cache is not helping.
    """
    cache = state.response_cache
    if cache is None:
        return None
    deployment = candidates[0] if candidates else None
    known_model = deployment is not None
    priced = False
    if deployment is not None:
        try:
            registered = state.registry.get(deployment)
        except Exception:
            registered = None
        priced = (
            getattr(registered, "input_cost_per_million_tokens", None) is not None
            and getattr(registered, "output_cost_per_million_tokens", None) is not None
        )
    reason = cacheability(
        stream=stream,
        has_tools=bool(extras.get("tools")),
        temperature=temperature,
        priced=priced,
        known_model=known_model,
    )
    if reason is not None:
        cache.record_bypass(reason)
        cache.metrics.record_bypass(EXACT_LAYER)
        return None
    assert deployment is not None
    return cache_key(
        tenant_id=identity.project_id,
        project_id=identity.project_id,
        deployment=deployment,
        model=payload.model,
        body={"messages": payload.messages, "extras": extras},
    )


def _semantic_prompt_text(payload: ChatCompletionRequest) -> str:
    """The text a semantic lookup embeds: the model plus the message text.

    Only the text of the messages is used, never the whole body: tool
    definitions and sampling parameters are already excluded by the
    cacheability verdict, and embedding them would make two prompts that
    differ only in a tool schema look similar.
    """
    parts = [payload.model]
    for message in payload.messages:
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, str):
                parts.append(content)
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and isinstance(block.get("text"), str):
                        parts.append(block["text"])
    return "\n".join(parts)


def _semantic_lookup(
    state: GatewayState,
    *,
    identity: Any,
    payload: ChatCompletionRequest,
    cache_key_value: str | None,
) -> tuple[Any, tuple[float, ...] | None]:
    """P-2 slice 2: the semantic hit for this request, and its vector.

    Returns ``(None, None)`` when the layer is off, when the request would
    have bypassed the exact layer (``cache_key_value is None``), or when the
    embedder is unavailable or fails. A semantic hit is only ever served for
    a request the exact layer would have cached (D-P2-C), and only from this
    tenant's and project's scope (D-P2-D).
    """
    semantic = getattr(state, "semantic_cache", None)
    if semantic is None or cache_key_value is None:
        return None, None
    embedder = getattr(state, "semantic_embedder", None)
    vector = embed_for_lookup(semantic, embedder, _semantic_prompt_text(payload))
    if vector is None:
        return None, None
    hit = semantic.lookup(
        tenant_id=identity.project_id,
        project_id=identity.project_id,
        vector=vector,
    )
    return hit, vector


def _store_conversation_turn(
    state: GatewayState,
    *,
    request: Request,
    identity: Any,
    payload: ChatCompletionRequest,
    body: Any,
) -> None:
    """TBR-13: append the last user turn and the reply, when opted in.

    Fail-soft by contract: a storage fault must never fail the traffic it
    observes. Nothing is written without the header and the config flag, and
    the store redacts before keeping anything.
    """
    store = state.conversations
    if store is None:
        return
    conversation_id = request.headers.get(CONVERSATION_HEADER, "").strip()
    if not conversation_id:
        return
    try:
        last_user = next(
            (
                message.get("content")
                for message in reversed(payload.messages)
                if isinstance(message, dict)
                and message.get("role") == "user"
                and isinstance(message.get("content"), str)
            ),
            None,
        )
        if last_user:
            store.append(
                tenant_id=identity.project_id,
                project_id=identity.project_id,
                conversation_id=conversation_id,
                role="user",
                text=last_user,
            )
        reply = None
        if isinstance(body, dict):
            choices = body.get("choices")
            if isinstance(choices, list) and choices:
                first = choices[0]
                if isinstance(first, dict):
                    message = first.get("message")
                    if isinstance(message, dict) and isinstance(message.get("content"), str):
                        reply = message["content"]
        if reply:
            store.append(
                tenant_id=identity.project_id,
                project_id=identity.project_id,
                conversation_id=conversation_id,
                role="assistant",
                text=reply,
            )
    except Exception as exc:
        logger.error("Conversation storage failed: %s", redact_secrets(exc))


def _credit_cache_hit(state: GatewayState, layer: str, cached: Any) -> None:
    """P-2 slice 3: credit a served hit with what its stored body would
    have cost at the stored deployment's recorded prices.

    Fail-soft by contract: a metrics fault must never fail traffic, and a
    body without usage (or a deployment without recorded prices) counts
    as an unpriced hit inside the accumulator, never as invented savings.
    """
    cache = state.response_cache if layer == EXACT_LAYER else getattr(state, "semantic_cache", None)
    if cache is None:
        return
    registered = None
    try:
        registered = state.registry.get(cached.deployment)
    except Exception:
        registered = None
    try:
        cache.metrics.record_hit(
            layer,
            body=cached.body,
            input_price=getattr(registered, "input_cost_per_million_tokens", None),
            output_price=getattr(registered, "output_cost_per_million_tokens", None),
        )
    except Exception:
        return


def _cache_hit_decision(deployment: str) -> Any:
    """A minimal decision object for the attempt event of a cache hit.

    The router's explanation is not available on a hit — no routing happened —
    so the event records the deployment that produced the cached body and
    nothing it cannot know. ``selection_reason`` says so in words.

    The cached deployment is the only candidate, and it is eligible on every
    axis, because it is the deployment that already answered this exact
    request. The attempt contract requires the selected deployment to appear
    in each eligibility set, so a hit that omitted them could not be recorded.
    """

    _name = deployment

    class _Explanation:
        candidate_deployments: list[str] = [_name]
        capability_eligible_deployments: list[str] = [_name]
        eligible_deployments: list[str] = [_name]
        capability_excluded_deployments: dict[str, list[str]] = {}
        unhealthy_deployments: list[str] = []
        scoring_policy_version = "cache"
        scoring_weights: dict[str, Any] = {}
        scoring_fallback_reason = "cache_hit"
        scoring_as_of: Any = None
        required_capabilities: tuple[Any, ...] = ()
        candidate_scores: list[Any] = []
        ranked_candidates: list[str] = [_name]
        selection_reason = "served from the response cache"

    class _HitDecision:
        name = _name
        deployment = _name
        reason = "cache:hit"
        explanation = _Explanation()

    return _HitDecision()


def _recent_category(failure_category: str | None, status: int) -> str:
    """The classifier's own word for the outcome, never a new vocabulary."""
    if failure_category:
        return failure_category
    return "ok" if status < 400 else "error"


#: TBR-17: the only surface label a caller may attach to its own trace. The
#: value is descriptive, never an authorization input, and anything else is
#: dropped rather than echoed into the log.
_SURFACE_HEADER = "x-sabiroute-surface"
_KNOWN_SURFACES = frozenset({"playground"})


def _surface_of(request: Request) -> str | None:
    """The originating console surface, or None for an ordinary client call."""
    raw = request.headers.get(_SURFACE_HEADER)
    if raw is None:
        return None
    value = raw.strip().lower()
    return value if value in _KNOWN_SURFACES else None


def _hedge_second_price(state: GatewayState, deployment: str) -> Decimal | None:
    """Phase 53: estimated per-request USD cost of a candidate.

    ``priced()`` in the trigger is compared against USD caps, so this
    must be a *request* cost, not the raw per-million-token price.
    Returns None when the candidate is unpriced or unknown.
    """
    try:
        entry = state.registry.get(deployment)
    except KeyError:
        return None
    return _hedge_request_cost(entry)


def _hedge_request_cost(entry: Any) -> Decimal | None:
    """Estimated cost of one request against a registry entry (0 tokens)."""
    try:
        return estimated_cost_usd([entry], 0, 0)
    except Exception:
        return None


_HEDGE_METERS: dict[int, HedgeMeter] = {}


def _gateway_hedge_meter(state: GatewayState) -> HedgeMeter:
    """One meter per gateway state, created lazily (caps are per-process)."""
    key = id(state)
    meter = _HEDGE_METERS.get(key)
    if meter is None:
        meter = HedgeMeter()
        _HEDGE_METERS[key] = meter
    return meter


async def _complete_hedged_or_plain(
    state: GatewayState,
    *,
    route_decision: Any,
    candidates: list[str],
    provider_messages: Any,
    temperature: Any,
    max_tokens: Any,
    extras: dict[str, Any],
    durable_idempotent: bool = False,
) -> Any:
    """Phase 53 wiring: race a hedged second branch when the trigger arms.

    Off by default: with hedging unconfigured (or refused for any named
    reason) this is exactly today's single call. When armed, the meter
    check runs first; a cap refusal falls back to the plain call, never
    to a silent unmetered hedge. The winner's body is returned and the
    loser is cancelled by ``run_hedged``. Streaming never hedges (the
    trigger refuses it), so races only run on the non-streaming path.
    """
    config = state.config.hedging

    if durable_idempotent:
        return await state.client.chat_completion(
            route_decision,
            provider_messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **extras,
        )

    async def _plain() -> Any:
        return await state.client.chat_completion(
            route_decision,
            provider_messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **extras,
        )

    if not config.enabled:
        return await _plain()
    plan = plan_hedge(
        config,
        route=route_decision.deployment,
        request=HedgeRequest(
            tools=bool(extras.get("tools")),
            streaming=False,
            write=False,
        ),
        candidates=list(candidates),
        healthy=lambda name: state.health.available(name),
        latency_samples={},
        priced=lambda name: _hedge_second_price(state, name),
    )
    if not plan.armed or plan.second_deployment is None:
        return await _plain()
    try:
        second_entry = state.registry.get(plan.second_deployment)
    except KeyError:
        return await _plain()
    from ..routing.router import RouteDecision as _RD

    second_decision = _RD(
        deployment=plan.second_deployment,
        provider=second_entry.provider,
        reason="hedged_second_branch",
    )
    meter = _gateway_hedge_meter(state)
    # The meter prices the hedge at the configured per-request cap when
    # set, else at the second branch's known price. Passing the cap as
    # the cost would refuse every hedge whenever the cap itself is the
    # estimate; the branch price is the honest estimate, and the cap is
    # compared against it inside ``check``.
    # F1: price the hedge as an estimated *request* cost for the actual
    # prompt/output sizes, not the per-million-token rate. The trigger's
    # priced() above stays a 0-token existence check (priced vs not).
    _prompt_tokens = (
        estimate_input_tokens(provider_messages)
        if isinstance(provider_messages, list)
        else 0
    )
    _out_tokens = max_tokens if isinstance(max_tokens, int) and max_tokens > 0 else 0
    try:
        _estimate = estimated_cost_usd([second_entry], _prompt_tokens, _out_tokens)
    except Exception:
        _estimate = None
    if _estimate is None:
        return await _plain()
    cap = meter.check(
        route=plan.route,
        hedge_cost_usd=_estimate,
        max_extra_cost_usd=config.max_extra_cost_usd,
        max_window_extra_cost_usd=config.max_window_extra_cost_usd,
    )
    if not cap.allowed:
        return await _plain()

    async def _primary() -> Any:
        return await _plain()

    async def _second() -> Any:
        return await state.client.chat_completion(
            second_decision,
            provider_messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **extras,
        )

    race: RaceResult[Any] = await run_hedged(
        plan,
        primary=route_decision.deployment,
        primary_branch=_primary,
        hedge_branch=_second,
        durable_idempotent=durable_idempotent,
    )
    # F2: price completed branches from response usage so the window
    # cap accumulates real spend. Branches without usage/pricing stay
    # explicitly unpriced in the charge record.
    _branch_costs: dict[str, Any] = {}
    for _branch in race.branches:
        _bname = getattr(_branch, "deployment", None)
        _bresult = getattr(_branch, "result", None)
        if _bname is None:
            continue
        _cost: Any = None
        try:
            _usage = getattr(_bresult, "usage", None) or {}
            _pt = int(_usage.get("prompt_tokens") or 0) if isinstance(_usage, dict) else 0
            _ct = (
                int(_usage.get("completion_tokens") or 0)
                if isinstance(_usage, dict)
                else 0
            )
            _bentry = state.registry.get(str(_bname))
            _cost = estimated_cost_usd([_bentry], _pt, _ct)
        except Exception:
            _cost = None
        if _cost is not None:
            _branch_costs[str(_bname)] = _cost
    meter.charge(plan.route, race, costs_usd=_branch_costs)
    body = race.result
    if body is not None:
        try:
            body._sabi_hedge_winner = race.winner
            body._sabi_hedge_second = plan.second_deployment
        except Exception:
            pass
    return body

@router.post("/v1/chat/completions")
async def chat_completions(
    payload: ChatCompletionRequest,
    request: Request,
) -> Response:
    state: GatewayState = request.app.state.gateway

    # Request-scoped clock for the recent-requests ring. Captured here, at
    # entry, so a terminal ``finish()`` on an early-denial path (rate limit,
    # quota, unsupported model) can still measure a real elapsed time instead
    # of reading a variable that has not been bound yet.
    request_started = time.perf_counter()
    # At most one ring row per request, whichever terminal path is taken.
    recent_recorded = False

    identity = getattr(request.state, "api_identity", None)
    if not isinstance(identity, ApiKeyIdentity):
        return _error_response(
            500,
            "Authenticated request identity is unavailable.",
            "request_identity_unavailable",
        )
    # TBR-07: resolve the project's terminal-tool allowlist once, before the
    # provider call, but apply it only to the final projected response. A
    # policy failure is a SabiRoute failure and fails closed (empty allowlist)
    # instead of becoming a provider error.
    policy_error: str | None = None
    try:
        tool_allowlist = allowlist_for(state.config, identity.project_id)
    except ToolPolicyError as exc:
        tool_allowlist = frozenset()
        policy_error = exc.category

    store = state.key_store
    if store is None:
        return _error_response(
            503,
            "Request accounting is unavailable.",
            "usage_store_unavailable",
        )

    # BYOK-0: reject caller-controlled provider identity/endpoint fields.
    # These must never influence routing or provider invocation. Guard
    # placed after auth/identity, before request_id creation and any
    # accounting write, so rejected requests leave no usage row, reservation,
    # snapshot, rate token, or provider call.
    # Comparison is case-, separator- and nesting-insensitive so that
    # "API_KEY", "ApiKey", "api-key", "api.key", "api key", "Authorization"
    # and nested ``extra_body``/``litellm_params`` forms are all rejected.
    # The rejected field name is deliberately not echoed back (D-R3-3).
    # The scan covers the *whole* request body, not just the top-level extras.
    # ``messages`` is ``list[dict[str, Any]]`` and the LiteLLM client forwards
    # it verbatim (``"messages": list(messages)``), so a credential key nested
    # inside a message object travels to the provider exactly like one under
    # ``extra_body``. Before this, ``{"role": "user", "api_key": "..."}`` was
    # accepted and serialized into the outbound body.
    _extra = getattr(payload, "model_extra", None) or {}
    if _contains_forbidden_provider_field(_extra) or _contains_forbidden_provider_field(
        payload.messages
    ):
        return _error_response(
            400,
            "Request contains unsupported provider configuration fields.",
            "invalid_request_error",
        )

    for _msg in payload.messages:
        try:
            _content = _msg.get("content") if isinstance(_msg, dict) else None
        except AttributeError:
            _content = None
        if isinstance(_content, str) and len(_content) > MAX_MESSAGE_CHARS:
            return _error_response(
                413,
                f"Message content exceeds the {MAX_MESSAGE_CHARS}-character limit.",
                "message_content_too_large",
            )

    request_id = str(uuid4())
    # Usage-source attribution starts as "unknown" for every request. It becomes
    # "free_pool" only below, when the Free Pool gate actually allows the
    # request — never from the client-supplied marker alone, and never for
    # denied requests. Historical rows predate the column entirely.
    event = RequestUsageEvent(
        request_id=request_id,
        key_id=identity.key_id,
        project_id=identity.project_id,
        created_at=datetime.now(UTC),
        requested_alias=payload.model[:256],
        feature_schema_version=None,
    )
    try:
        # Durable admission record comes before Redis so a persistence failure
        # cannot consume a request token and then reject the request.
        await state.store_executor.run(store.create_usage_event, event)
    except Exception:
        response = _error_response(
            503,
            "Durable request accounting is unavailable.",
            "usage_store_unavailable",
        )
        response.headers["X-SabiRoute-Request-ID"] = request_id
        return response

    budget_reserved = False
    workspace_budget_reserved = False
    wallet_reserved = False
    consolidated_admission = False
    estimated_input = 0
    reserved_tokens = 0
    estimated_cost: Decimal | None = None
    routing_decisions: list[dict[str, Any]] = []
    pre_routing_features: list[dict[str, Any]] = []
    # FS-006 phase 35: memory state for this request. Everything stays inert
    # unless the project opted in through settings and config, so the
    # non-memory path is byte-identical (regression test:
    # test_gateway_body_byte_identical_when_unused).
    memory_opt_out = request.headers.get("X-SabiRoute-Memory-Opt-Out", "").strip() == "1"
    memory_outcome: RetrievalOutcome | None = None
    memory_cap = 0
    memory_reserved = False
    memory_dropped = False
    memory_injected_messages: list[dict[str, Any]] | None = None
    quota_reserved = False
    quota_user_id: str | None = None
    # Attempt-loop state is bound here, before the first finish() call, so
    # every reachable completion/failure path — including a post-reservation,
    # pre-attempt failure — observes valid state instead of an unbound closure
    # variable. finish() reads ``attempted`` and ``actual_usage_parts``.
    attempted: list[str] = []
    last_error_category: str | None = None
    last_deployment: str | None = None
    # S2 (P-S2-08): the all-excluded provider set of a key allowlist. When the
    # attempt loop ends with nothing attempted and this is set, the request
    # answers the existing no-candidate typed error, never a 502 retry loop.
    provider_no_candidate: tuple[str, ...] | None = None
    actual_usage_parts: list[tuple[int | None, int | None, int | None]] = []
    cost_usage_parts: list[tuple[str, tuple[int | None, int | None, int | None]]] = []
    provider_usage_unknown = False
    # TE-1 (phase 65): provider-reported cache usage per attempt. Recorded
    # only from the provider's own usage object; never inferred. Summarised
    # onto the final event only when telemetry.cache_accounting is enabled.
    cache_usage_parts: list[CacheUsage] = []
    # Request-local accounting ledger: a record of every reservation this
    # request actually holds, appended only after the worker reports success
    # so it never names work that did not commit. It is currently write-only:
    # nothing reads it. The compensation decisions in finish(),
    # _compensate_all() and snapshot_persistence_failure() read the
    # ``budget_reserved`` and ``quota_reserved``/``quota_user_id`` flags, and
    # this list is neither logged nor exported. Treat it as an unused record,
    # not as observability or audit state. Each entry is one of:
    #   ("quota", user_id)  — quota estimate held
    #   ("budget", None)    — budget estimate held
    # (The admission usage row is created before any cancellation window
    # exists, so it needs no ledger entry; finalization covers it exactly
    # once via finish().)
    ledger: list[tuple[str, str | None]] = []
    # Cleanup observability: every failed compensation is appended here
    # instead of being swallowed, so operators can see stuck reservations.
    cleanup_errors: list[str] = []
    # In-flight accounting worker tracking: at most one accounting worker
    # runs per request at a time. ``in_flight`` names it; ``in_flight_done``
    # resolves exactly once when that worker exits (success or failure), on
    # every exit path. finish() waits for it before inspecting the
    # reservation flags, so cleanup decisions always observe committed state.
    # Repeated cancellation re-waits on the same barrier rather than
    # abandoning it.
    in_flight: str | None = None
    in_flight_done: asyncio.Event | None = None

    def _track(name: str) -> asyncio.Event:
        nonlocal in_flight, in_flight_done
        done = asyncio.Event()
        in_flight = name
        in_flight_done = done
        return done

    def _untrack(name: str, done: asyncio.Event | None = None) -> None:
        nonlocal in_flight
        target = done if done is not None else in_flight_done
        if in_flight == name and (done is None or in_flight_done is done):
            in_flight = None
        # Resolve on every exit path, including exceptions: waiters must
        # never hang on a worker that already left.
        if target is not None and not target.is_set():
            target.set()

    def _untrack_closed_loop(name: str, done: asyncio.Event | None = None) -> None:
        """Clear in-flight state when the owning event loop is already closed.

        Safe to call from a worker thread: never invokes ``asyncio.Event.set()``
        off-thread, preventing cross-thread Event mutation or a secondary
        ``RuntimeError`` inside the worker ``finally`` block.
        """
        nonlocal in_flight
        if in_flight == name and (done is None or in_flight_done is done):
            in_flight = None

    async def _run_accounting(
        name: str,
        func: Any,
        /,
        *args: Any,
        shield_cancellation: bool = False,
        **kwargs: Any,
    ) -> Any:
        """Run one accounting mutation with in-flight tracking.

        Returns the worker result. For admission/snapshot steps
        (``shield_cancellation=False``), cancellation while queued propagates to
        the caller without starting work, and cancellation after a worker thread
        has been spawned leaves the worker to finish and raises
        ``CancelledError`` only after the worker exits. For cleanup and
        finalization steps (``shield_cancellation=True``), the executor call
        runs inside a shielded task so repeated cancellations while queued or
        running never withdraw the semaphore waiter, never lose FIFO queue
        position, and always deliver the worker's actual return value or
        exception.
        """
        nonlocal budget_reserved, quota_reserved, quota_user_id
        loop = asyncio.get_running_loop()
        done = _track(name)
        worker_spawned = False
        worker_outcome: tuple[str, Any] | None = None

        def _mark_worker_spawned() -> None:
            nonlocal worker_spawned
            worker_spawned = True

        def _invoke_tracked() -> Any:
            nonlocal worker_spawned, worker_outcome
            worker_spawned = True
            try:
                result = func(*args, **kwargs)
            except BaseException as exc:
                worker_outcome = ("err", exc)
                raise
            else:
                worker_outcome = ("ok", result)
                return result
            finally:
                try:
                    loop.call_soon_threadsafe(_untrack, name, done)
                except RuntimeError:
                    _untrack_closed_loop(name, done)

        _invoke_tracked._on_worker_spawned = _mark_worker_spawned  # type: ignore[attr-defined]

        if shield_cancellation:
            shielded_task = asyncio.create_task(state.store_executor.run(_invoke_tracked))
            # Initialized for the type checker only: the loop below either
            # assigns via break or raises, so this value is never observed.
            result: Any = None
            try:
                while True:
                    try:
                        result = await asyncio.shield(shielded_task)
                        break
                    except asyncio.CancelledError:
                        durable_claim = bool(
                            idem_claim and idem_claim.get("durable") == "true"
                        )
                        if durable_claim:
                            idem_store = state.idempotency
                            if idem_store is not None:
                                idem_store.mark_unknown(
                                    idem_claim["operation_id"],
                                    idem_claim["owner"],
                                    idem_claim["lease_id"],
                                    int(idem_claim["generation"]),
                                )
                        if shielded_task.done() and shielded_task.cancelled():
                            # The worker itself ended cancelled. ``shield``
                            # re-raises that on every await, so retrying here
                            # would spin without ever yielding to a waiter:
                            # surface it instead of hanging the request.
                            raise
                        continue
            except BaseException:
                _untrack(name, done)
                raise
            _untrack(name, done)
            return result

        try:
            result = await state.store_executor.run(_invoke_tracked)
        except asyncio.CancelledError:
            # Pre-capacity cancel: the executor acquired no slot and spawned no
            # worker thread, so untrack and propagate immediately.
            if not worker_spawned:
                _untrack(name, done)
                raise
            while not done.is_set():
                try:
                    await done.wait()
                except asyncio.CancelledError:
                    # Repeated cancellation while waiting: keep waiting
                    # for the worker rather than abandoning cleanup.
                    continue
            _untrack(name, done)
            if name == "quota_reserve" and worker_outcome == ("ok", True):
                quota_reserved = True
                quota_user_id = args[0]
            elif name == "budget_reserve" and worker_outcome == ("ok", None):
                budget_reserved = True
            raise
        except BaseException:
            _untrack(name, done)
            raise
        _untrack(name, done)
        return result

    idem_claim: dict[str, str] = {}

    async def finish(
        response: JSONResponse,
        *,
        deployment: str | None = None,
        tokens: tuple[int | None, int | None, int | None] = (None, None, None),
        failure_category: str | None = None,
        actual_cost: Decimal | None = None,
        cost_fields: dict[str, Any] | None = None,
        release_budget: bool = False,
    ) -> JSONResponse:
        if idem_claim and response.status_code != 200:
            idem_store = state.idempotency
            if getattr(idem_store, "durable", False):
                if idem_store is None:
                    pass
                # PostgreSQL claims are handled by owner/fencing transitions.
            else:
                if idem_store is not None:
                    idem_store.release(
                        idem_claim["project_id"],
                        idem_claim["key_id"],
                        idem_claim["key"],
                    )
            idem_claim.clear()
        # A cost with no labels cannot be stored: that is the defect this
        # feature exists to remove. Reachable only by a programming error.
        if actual_cost is not None and cost_fields is None:
            raise RuntimeError("a settled request computed a cost but supplied no provenance")
        nonlocal budget_reserved, quota_reserved, workspace_budget_reserved
        nonlocal wallet_reserved, recent_recorded
        # Wait for any in-flight accounting worker before inspecting state:
        # cleanup decisions must observe committed outcomes, not races.
        # Repeated cancellation re-waits on the same barrier.
        #
        # The body below is dead by construction today: _run_accounting
        # untracks on every exit path (success, exception, cancellation and
        # self-cancelled shielded worker), so in_flight is already None when
        # finish()/_cancelled_finish() are entered. It is kept, and excluded
        # from coverage, as the barrier a future overlapping accounting call
        # site would need. See docs/phase18-testing-evidence.md.
        while in_flight is not None:
            done = in_flight_done  # pragma: no cover
            if done is None or done.is_set():  # pragma: no cover
                break  # pragma: no cover
            try:  # pragma: no cover
                await done.wait()  # pragma: no cover
            except asyncio.CancelledError:  # pragma: no cover
                continue  # pragma: no cover
        if budget_reserved:
            try:
                if release_budget:
                    await _run_accounting(
                        "budget_cleanup",
                        store.release_budget,
                        identity.key_id,
                        request_id,
                        shield_cancellation=True,
                    )
                    budget_reserved = False
                else:
                    await _run_accounting(
                        "budget_cleanup",
                        store.reconcile_budget,
                        identity.key_id,
                        request_id,
                        tokens[2],
                        actual_cost,
                        shield_cancellation=True,
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Budget reservation could not be reconciled: %s", redact_secrets(exc))
                cleanup_errors.append("budget_cleanup_failed")
                response = _error_response(
                    503,
                    "Budget reservation could not be reconciled.",
                    "budget_store_unavailable",
                )
        if workspace_budget_reserved:
            try:
                if release_budget:
                    await _run_accounting(
                        "workspace_budget_cleanup",
                        store.release_workspace_budget,
                        identity.workspace_id,
                        request_id,
                        shield_cancellation=True,
                    )
                else:
                    await _run_accounting(
                        "workspace_budget_cleanup",
                        store.reconcile_workspace_budget,
                        identity.workspace_id,
                        request_id,
                        usd_to_micro_usd(actual_cost),
                        shield_cancellation=True,
                    )
                workspace_budget_reserved = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error(
                    "Workspace budget reservation could not be reconciled: %s",
                    redact_secrets(exc),
                )
                cleanup_errors.append("workspace_budget_cleanup_failed")
        if wallet_reserved:
            _wstore = getattr(state, "wallet_store", None)
            _worg = getattr(identity, "organisation_id", None)
            if _wstore is not None and _worg:
                try:
                    if release_budget:
                        await _run_accounting(
                            "wallet_cleanup",
                            _wstore.release_wallet_hold,
                            _worg,
                            request_id,
                            shield_cancellation=True,
                        )
                    else:
                        await _run_accounting(
                            "wallet_cleanup",
                            _wstore.settle_wallet_spend,
                            _worg,
                            request_id,
                            usd_to_micro_usd(actual_cost),
                            shield_cancellation=True,
                        )
                    wallet_reserved = False
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error("Wallet hold could not be settled: %s", redact_secrets(exc))
                    cleanup_errors.append("wallet_cleanup_failed")
        if quota_reserved and quota_user_id is not None:
            # Quota settlement mirrors budget reconciliation: attempts made
            # settle with summed actuals (unknown usage holds the estimate);
            # a request denied before any attempt releases its reservation.
            # Exactly one settle-or-release runs per logical request.
            try:
                if attempted:
                    # Consume the same unknown-aware settlement outcome the
                    # budget governor receives: ``tokens[2]`` is None when any
                    # attempt's usage is unknown, which settle_quota holds at
                    # the original estimate. Recomputing _sum_actual_tokens
                    # here would settle at a partial sum and diverge from
                    # budget (B5 / C-07).
                    quota_total = tokens[2]
                    await _run_accounting(
                        "quota_cleanup",
                        store.settle_quota,
                        quota_user_id,
                        request_id,
                        quota_total,
                        shield_cancellation=True,
                    )
                else:
                    await _run_accounting(
                        "quota_cleanup",
                        store.release_quota,
                        quota_user_id,
                        request_id,
                        shield_cancellation=True,
                    )
                quota_reserved = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Quota reservation could not be reconciled: %s", redact_secrets(exc))
                cleanup_errors.append("quota_cleanup_failed")
                response = _error_response(
                    503,
                    "Quota reservation could not be reconciled.",
                    QUOTA_UNAVAILABLE,
                )
        # Telemetry reports the best-known actual usage. ``tokens`` is the
        # settlement value: None when any attempt's usage is unknown, so both
        # governors hold the original estimate (B5). When settlement is
        # unknown, still record the sum of the known attempt parts rather than
        # None, so the usage event reflects what was actually observed.
        telemetry_tokens = _sum_actual_tokens(actual_usage_parts) if tokens[2] is None else tokens
        # TE-1 (phase 65): cache accounting is opt-in. While the block is
        # off (the default) all three fields stay NULL. With it on: a stream
        # that ended without usage records NULL; a provider that reported no
        # cache fields records cache_source="none". Never inferred.
        _cache_accounting = getattr(
            getattr(getattr(state, "config", None), "telemetry", None),
            "cache_accounting",
            None,
        )
        if _cache_accounting is not None and _cache_accounting.enabled and cache_usage_parts:
            _cache_summary = summarize_cache_usage(
                cache_usage_parts,
                allowed_sources=frozenset(_cache_accounting.sources),
            )
            _cached_tokens: int | None = _cache_summary.cached_tokens
            _cache_write: int | None = _cache_summary.cache_write_tokens
            _cache_src: str | None = _cache_summary.cache_source
        else:
            _cached_tokens = _cache_write = _cache_src = None
        # Ensure feature/outcome count consistency to prevent integrity-check
        # mismatches (feature_outcome_count_mismatch, outcome_without_feature_snapshot).
        # Use nonlocal-shadowing local variables so we don't create new locals
        # in this nested function's scope.
        try:
            _prf = list(pre_routing_features)
        except (UnboundLocalError, NameError):
            _prf = []
        try:
            _rd = list(routing_decisions)
        except (UnboundLocalError, NameError):
            _rd = []
        try:
            _cls = classification
        except (UnboundLocalError, NameError):
            _cls = None
        try:
            _rid = request_id
        except (UnboundLocalError, NameError):
            _rid = ""
        # FS-006 phase 35 (steps 8-9): the audit rides the usage row's JSON
        # column — ``{"ids": [...], "tokens": N}`` attached to the last
        # ``routing_decisions`` entry, never a new entry (``validate_usage_
        # event_finalization`` requires feature/outcome parity) — and the
        # nullable ``memory_injected`` column. After a context drop the
        # entry is ``{"ids": [], "tokens": 0}`` and the column stays null:
        # the record describes what reached the provider (D14). The
        # normalized ``_ROUTE_DECISION`` table is not extended (named
        # deviation).
        _memory_record: dict[str, Any] | None = None
        _memory_entry: dict[str, Any] | None = None
        try:
            if memory_outcome is not None and memory_outcome.injected:
                if memory_dropped:
                    _memory_entry = {"ids": [], "tokens": 0}
                else:
                    _memory_record = {
                        "ids": list(memory_outcome.included_ids),
                        "tokens": memory_outcome.tokens_used,
                    }
                    _memory_entry = dict(_memory_record)
        except (UnboundLocalError, NameError):  # pragma: no cover
            _memory_record = None
            _memory_entry = None
        if _memory_entry is not None and _rd:
            _rd[-1]["memory"] = _memory_entry
        # SCIE-14 (phase 77): the R6.4 transform record rides the same usage-row
        # JSON column, attached to the last routing_decisions entry — never a
        # new entry, so feature/outcome parity is unchanged. SCIE-13 reads
        # ``transform.tokens_saved`` from here. Absent when the transform removed
        # nothing (disabled, refused, or nothing removable).
        try:
            _transform_entry = transform_record
        except (UnboundLocalError, NameError): # pragma: no cover
            _transform_entry = None
        if _transform_entry is not None and _rd:
            # SCIE-13: record the deployment that actually served this request
            # (routing may pick a cheaper alias, or fall back), so compression
            # savings are priced at the serving model's input rate instead of
            # the requested alias's.
            if deployment is not None:
                _transform_entry = dict(_transform_entry)
                _transform_entry["priced_deployment"] = deployment
            _rd[-1]["transform"] = _transform_entry
        if not _persist_decision_record(state.key_store, _rid, _cls, _rd):
            state.metrics.record_decision_record_write_failure()
        n_features = len(_prf)
        n_outcomes = len(_rd)
        if n_features < n_outcomes:
            _prf = _prf + [None] * (n_outcomes - n_features)  # type: ignore[list-item]
        elif n_outcomes < n_features:
            _rd = _rd + [None] * (n_features - n_outcomes)  # type: ignore[list-item]

        final_event = replace(
            event,
            final_deployment=deployment,
            final_status=response.status_code,
            prompt_tokens=telemetry_tokens[0],
            completion_tokens=telemetry_tokens[1],
            total_tokens=telemetry_tokens[2],
            failure_category=failure_category,
            estimated_input_tokens=estimated_input or None,
            reserved_tokens=reserved_tokens if budget_reserved else None,
            estimated_cost_usd=estimated_cost,
            actual_cost_usd=actual_cost,
            routing_decisions=tuple(_rd),
            **(cost_fields if cost_fields is not None else _NO_COST_FIELDS),
            feature_schema_version=FEATURE_SCHEMA_VERSION if _prf else None,
            pre_routing_features=tuple(_prf),
            memory_injected=_memory_record,
            cached_tokens=_cached_tokens,
            cache_write_tokens=_cache_write,
            cache_source=_cache_src,
        )
        validation_failed = False
        try:
            persisted = await _run_accounting(
                "finalize",
                store.finalize_usage_event,
                final_event,
                shield_cancellation=True,
            )
        except asyncio.CancelledError:
            raise
        except UsageEventValidationError as exc:
            logger.error("Request telemetry rejected at finalization: %s", redact_secrets(exc))
            persisted = False
            validation_failed = True
        except Exception:
            logger.error("Durable request telemetry finalization failed.")
            persisted = False
        # One ring row per request, recorded at the terminal point where the
        # outcome is known. Read-only console surfaces this; nothing here
        # carries prompt or response text.
        if not recent_recorded:
            recent_recorded = True
            final_status = (
                (500 if validation_failed else 503) if not persisted else response.status_code
            )
            RECENT_REQUESTS.record(
                route=deployment,
                status=final_status,
                latency_ms=(time.perf_counter() - request_started) * 1000.0,
                tokens=tokens[2],
                category=_recent_category(failure_category, final_status),
            )
            # A2: the same terminal point, but with the routing explanation
            # attached. Both rings are process-local and carry no content.
            REQUEST_LOG.record(
                request_id=request_id,
                protocol="chat_completions",
                requested_model=getattr(request, "model", None),
                deployment=deployment,
                status=final_status,
                failure_category=failure_category,
                tokens=tokens,
                actual_cost_usd=actual_cost,
                latency_ms=(time.perf_counter() - request_started) * 1000.0,
                attempts=_rd,
                surface=_surface_of(request),
            )
            # FS-001 M5b: the same terminal point, ids and counts only. The
            # enabled exporter is off by default, and none of these fields is
            # content: no message, no completion, no key, no address.
            _export_otel(
                state,
                _otel_fields(
                    request_id=request_id,
                    protocol="chat_completions",
                    requested_model=getattr(request, "model", None),
                    deployment=deployment,
                    attempts=_rd,
                    status=final_status,
                    failure_category=failure_category,
                    latency_ms=(time.perf_counter() - request_started) * 1000.0,
                    tokens=telemetry_tokens,
                    actual_cost_usd=actual_cost,
                ),
            )
            # FS-002: `request.failed` fires from this same terminal point.
            # Server-side failures only: a 4xx is the caller's problem, not
            # an operator event. `emit` appends to a deque and never does
            # I/O, so the request path cannot be slowed by a receiver.
            if final_status >= 500 and failure_category != "client":
                state.webhooks.emit(
                    "request.failed",
                    request_id=request_id,
                    deployment=deployment,
                    status=final_status,
                    failure_class=failure_category,
                    protocol="chat_completions",
                )
        if not persisted:
            failed = _error_response(
                500 if validation_failed else 503,
                "Request telemetry failed its integrity checks."
                if validation_failed
                else "Durable request accounting could not be finalized.",
                "telemetry_integrity_error" if validation_failed else "usage_store_unavailable",
            )
            failed.headers["X-SabiRoute-Request-ID"] = request_id
            return failed
        response.headers["X-SabiRoute-Request-ID"] = request_id
        return response

    async def _compensate_all() -> None:
        """Release every held reservation, idempotently, in reverse order.

        Each release is a no-op unless its reservation actually committed,
        so calling this after a cancelled admission is safe whether the
        worker ran or not. Flags clear only on observed success; failures
        are recorded in ``cleanup_errors``, and repeated cancellations during
        one cleanup step never skip remaining cleanup steps.
        """
        nonlocal budget_reserved, quota_reserved, workspace_budget_reserved, wallet_reserved
        # Reverse order of acquisition (budget held after quota).
        if budget_reserved:
            try:
                await _run_accounting(
                    "budget_cleanup",
                    store.release_budget,
                    identity.key_id,
                    request_id,
                    shield_cancellation=True,
                )
                budget_reserved = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Budget reservation release failed: %s", redact_secrets(exc))
                cleanup_errors.append("budget_cleanup_failed")
        if workspace_budget_reserved:
            try:
                await _run_accounting(
                    "workspace_budget_cleanup",
                    store.release_workspace_budget,
                    identity.workspace_id,
                    request_id,
                    shield_cancellation=True,
                )
                workspace_budget_reserved = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error(
                    "Workspace budget reservation release failed: %s", redact_secrets(exc)
                )
                cleanup_errors.append("workspace_budget_cleanup_failed")
        if wallet_reserved:
            _wstore = getattr(state, "wallet_store", None)
            _worg = getattr(identity, "organisation_id", None)
            if _wstore is not None and _worg:
                try:
                    await _run_accounting(
                        "wallet_cleanup",
                        _wstore.release_wallet_hold,
                        _worg,
                        request_id,
                        shield_cancellation=True,
                    )
                    wallet_reserved = False
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error("Wallet hold release failed: %s", redact_secrets(exc))
                    cleanup_errors.append("wallet_cleanup_failed")
        if quota_reserved and quota_user_id is not None:
            try:
                await _run_accounting(
                    "quota_cleanup",
                    store.release_quota,
                    quota_user_id,
                    request_id,
                    shield_cancellation=True,
                )
                quota_reserved = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Quota reservation release failed: %s", redact_secrets(exc))
                cleanup_errors.append("quota_cleanup_failed")

    async def _cancelled_finish(
        response: JSONResponse,
        *,
        failure_category: str | None = None,
    ) -> JSONResponse:
        """Finalize a cancelled request without touching reservations.

        Reservations must already be compensated (via _compensate_all or
        the admission handlers above) before calling this: it only
        finalizes the usage event. It waits for any in-flight worker like
        finish() does, preserves the 499 client_cancelled envelope, and
        never marks RELEASED/SETTLED/FINALIZED unless the store confirms.

        The barrier body below is dead by construction for the same reason
        as finish(): _run_accounting always untracks before returning.
        """
        while in_flight is not None:
            done = in_flight_done  # pragma: no cover
            if done is None or done.is_set():  # pragma: no cover
                break  # pragma: no cover
            try:  # pragma: no cover
                await done.wait()  # pragma: no cover
            except asyncio.CancelledError:  # pragma: no cover
                continue  # pragma: no cover
        try:
            _final_decisions = list(routing_decisions)
        except (UnboundLocalError, NameError):
            _final_decisions = []
        try:
            _fcls = classification
        except (UnboundLocalError, NameError):
            _fcls = None
        try:
            _frid = request_id
        except (UnboundLocalError, NameError):
            _frid = ""
        if not _persist_decision_record(state.key_store, _frid, _fcls, _final_decisions):
            state.metrics.record_decision_record_write_failure()
        final_event = replace(
            event,
            final_deployment=None,
            final_status=response.status_code,
            prompt_tokens=None,
            completion_tokens=None,
            total_tokens=None,
            failure_category=failure_category,
            estimated_input_tokens=estimated_input or None,
            reserved_tokens=reserved_tokens if budget_reserved else None,
            estimated_cost_usd=estimated_cost,
            # A cancelled request settles no cost, so it carries no provenance.
            # Unchanged from before FS-003's fix: only the settled path labels.
            actual_cost_usd=None,
            routing_decisions=tuple(routing_decisions),
            **_NO_COST_FIELDS,
            feature_schema_version=FEATURE_SCHEMA_VERSION if pre_routing_features else None,
            pre_routing_features=tuple(pre_routing_features),
        )
        try:
            persisted = await _run_accounting(
                "finalize",
                store.finalize_usage_event,
                final_event,
                shield_cancellation=True,
            )
        except asyncio.CancelledError:
            raise
        except UsageEventValidationError as exc:
            logger.error("Request telemetry rejected at finalization: %s", redact_secrets(exc))
            persisted = False
        except Exception:
            logger.error("Durable request telemetry finalization failed.")
            persisted = False
        if not persisted:
            failed = _error_response(
                503,
                "Durable request accounting could not be finalized.",
                "usage_store_unavailable",
            )
            failed.headers["X-SabiRoute-Request-ID"] = request_id
            return failed
        response.headers["X-SabiRoute-Request-ID"] = request_id
        return response

    async def snapshot_persistence_failure() -> JSONResponse:
        nonlocal budget_reserved, quota_reserved, workspace_budget_reserved, wallet_reserved
        if budget_reserved:
            try:
                await _run_accounting(
                    "budget_cleanup",
                    store.release_budget,
                    identity.key_id,
                    request_id,
                    shield_cancellation=True,
                )
                budget_reserved = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error(
                    "Budget reservation release failed after snapshot persistence error: %s",
                    redact_secrets(exc),
                )
                cleanup_errors.append("budget_cleanup_failed")
        if workspace_budget_reserved:
            try:
                await _run_accounting(
                    "workspace_budget_cleanup",
                    store.release_workspace_budget,
                    identity.workspace_id,
                    request_id,
                    shield_cancellation=True,
                )
                workspace_budget_reserved = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error(
                    "Workspace budget reservation release failed after snapshot error: %s",
                    redact_secrets(exc),
                )
                cleanup_errors.append("workspace_budget_cleanup_failed")
        if wallet_reserved:
            _wstore = getattr(state, "wallet_store", None)
            _worg = getattr(identity, "organisation_id", None)
            if _wstore is not None and _worg:
                try:
                    await _run_accounting(
                        "wallet_cleanup",
                        _wstore.release_wallet_hold,
                        _worg,
                        request_id,
                        shield_cancellation=True,
                    )
                    wallet_reserved = False
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error("Wallet hold release failed: %s", redact_secrets(exc))
                    cleanup_errors.append("wallet_cleanup_failed")
        if quota_reserved and quota_user_id is not None:
            # Same contract as budgets on this path: release, matching the
            # adjacent budget handling exactly.
            try:
                await _run_accounting(
                    "quota_cleanup",
                    store.release_quota,
                    quota_user_id,
                    request_id,
                    shield_cancellation=True,
                )
                quota_reserved = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error(
                    "Quota reservation release failed after snapshot persistence error: %s",
                    redact_secrets(exc),
                )
                cleanup_errors.append("quota_cleanup_failed")
        response = _error_response(
            503,
            "Decision telemetry could not be persisted; provider execution was not started.",
            "telemetry_store_unavailable",
        )
        response.headers["X-SabiRoute-Request-ID"] = request_id
        return response

    _cloud_cfg = getattr(getattr(state, "config", None), "cloud_account", None)
    consolidated_admission = bool(getattr(_cloud_cfg, "enabled", False)) and bool(
        getattr(identity, "workspace_id", None)
    )

    try:
        key_limit = await state.store_executor.run(store.get_rate_limit, identity.key_id)
    except Exception:
        return await finish(
            _error_response(
                503,
                "Rate-limit configuration is unavailable.",
                "rate_limit_unavailable",
            ),
            failure_category="rate_limit_config_unavailable",
        )

    if key_limit is not None and not consolidated_admission:
        if state.rate_limiter is None:
            return await finish(
                _error_response(503, "Rate limiting is unavailable.", "rate_limiter_unavailable"),
                failure_category="redis_unavailable",
            )
        # Rate-limit authority follows the lineage when one exists; fall back
        # to the key_id only for legacy/unmigrated keys. Never use both
        # independently — that would grant excess capacity.
        rate_limit_key = identity.lineage_id or identity.key_id
        try:
            rate_decision = await state.rate_limiter.admit(rate_limit_key, key_limit)
        except Exception:
            return await finish(
                _error_response(503, "Rate limiting is unavailable.", "rate_limiter_unavailable"),
                failure_category="redis_unavailable",
            )
        if not rate_decision.admitted:
            state.metrics.record_rate_limited()
            denied = _error_response(
                429,
                "Per-key request rate limit exceeded.",
                "rate_limit_exceeded",
            )
            denied.headers["Retry-After"] = str(rate_decision.retry_after_seconds or 1)
            return await finish(denied, failure_category="rate_limited")

    if len(state.registry) == 0:
        return await finish(
            _error_response(
                503,
                "SabiRoute has no deployments configured.",
                "sabiroute_not_configured",
            ),
            failure_category="no_deployments",
        )

    # FS-003 eligibility: a key restricted to an allowlist may only reach
    # names in that allowlist. Refused before resolution, health lookup and
    # scoring, so no upstream is contacted and no candidate is consumed.
    allowed_models = getattr(identity, "allowed_models", None)
    if allowed_models is not None and payload.model not in allowed_models:
        return await finish(
            _error_response(
                403,
                f"This API key may not use model {payload.model!r}.",
                "model_not_allowed",
                allowed_models=sorted(allowed_models),
            ),
            failure_category="model_not_allowed",
        )

    # FS-007: the protocol adapters mark the request before handing it here.
    # Chat completions itself carries no mark, so its resolution is unchanged.
    protocol = getattr(request.state, "sabiroute_protocol", None)
    try:
        candidates, policy = _resolve_target(state, payload.model, protocol)
    except UnknownModelError:
        return await finish(
            _error_response(
                404,
                f"Unknown model {payload.model!r}.",
                "invalid_request_error",
                available_models=[
                    deployment.name for deployment in state.registry.list_deployments()
                ],
            ),
            failure_category="unknown_alias",
        )

    extras = {
        key: value
        for key, value in (payload.model_extra or {}).items()
        if value is not None and key not in {"model", "messages"}
    }
    stream_requested = extras.pop("stream", False) is True
    temperature = extras.pop("temperature", None)
    max_tokens = extras.pop("max_tokens", None)
    # Free Chat mode marker. Popped here — alongside the other SabiRoute-owned
    # fields — so it is never forwarded to LiteLLM and never trips the budget
    # estimator's unsupported-parameter contract below. Activation is strict:
    # only the exact marker key with a JSON true value selects Free Chat, so
    # no alias, truthy string, or unrelated field can enable it by accident.
    free_chat_requested = extras.pop(FREE_CHAT_MARKER, None) is True
    # Internal SabiChat user ID, if present. Popped here so it can never
    # reach provider payloads, snapshot options, or budget parameters. It
    # becomes trusted identity only via the service-key provenance check
    # inside the Free Chat gate below; anywhere else it is ignored.
    raw_sabi_user_id = extras.pop(SABI_USER_ID_FIELD, None)
    sabi_user_id: str | None = None

    try:
        budget = await state.store_executor.run(store.get_budget, identity.key_id)
    except Exception:
        return await finish(
            _error_response(
                503,
                "Budget configuration is unavailable.",
                "budget_store_unavailable",
            ),
            failure_category="budget_config_unavailable",
        )
    if budget is not None:
        if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or max_tokens < 1:
            return await finish(
                _error_response(
                    400,
                    "A positive max_tokens is required for budgeted requests.",
                    "budget_output_cap_required",
                ),
                failure_category="budget_output_cap_required",
            )
        try:
            estimated_input = estimate_input_tokens(payload.messages)
        except UnsupportedBudgetRequest:
            # SEC-02: typed code only; the exception text never reaches the client.
            return await finish(
                _error_response(
                    400,
                    "This request shape cannot be budgeted.",
                    "budget_request_unsupported",
                ),
                failure_category="budget_request_unsupported",
            )
        unsupported_parameters = set(extras) - {
            "top_p",
            "frequency_penalty",
            "presence_penalty",
            "stop",
            "stream_options",
        }
        if unsupported_parameters:
            return await finish(
                _error_response(
                    400,
                    "This request includes parameters outside the budget estimator contract.",
                    "budget_request_unsupported",
                ),
                failure_category="budget_request_unsupported",
            )

    # FS-006 phase 35 (work item 3, step 1): compute the retrieval cap in
    # the cost unit (quarter-bytes) and the reservation in bytes
    # (``memory_cap = 4 * cap``, the one conversion, D9). 0 when the project
    # is disabled, has no policy, lacks ``can_read``, or opted out. ``cap``
    # is what ``assemble`` enforces; ``memory_cap`` is what ``reserved_tokens``
    # receives. Do not assign ``reserved_tokens`` here.
    if not memory_opt_out:
        memory_engine = getattr(store, "engine", None)
        if memory_engine is not None:
            try:
                memory_settings = get_memory_settings(memory_engine, project_id=identity.project_id)
            except Exception:
                memory_settings = None
            memory_policy = state.config.memory_policy.get(identity.project_id)
            if (
                memory_settings is not None
                and memory_settings["enabled"]
                and memory_policy is not None
            ):
                try:
                    memory_capabilities = frozenset(
                        MemoryCapability(name) for name in memory_policy.capabilities
                    )
                except ValueError:
                    # Step 10: capability names validate at config load; a
                    # stale row skips instead of raising.
                    logger.warning(
                        "memory_capability_invalid project=%s",
                        identity.project_id,
                    )
                    memory_capabilities = frozenset()
                if memory_can_read(memory_capabilities):
                    memory_cap = memory_cap_bytes(memory_settings)

    classification = classify_request(
        explicit_type=payload.sabi_route_request_type,
        options=payload.model_extra or {},
        messages=payload.messages,
        policy_requirements=policy.required_capabilities,
    )

    if free_chat_requested:
        # Trusted identity provenance: the field is honored only when the
        # request bears the server-held SabiChat service credential, whose
        # key ID the chat backend recorded on gateway state after issuance.
        # Ordinary API-key callers — even ones echoing the field name, a
        # header, or nested metadata — never satisfy this check. A service
        # request with a missing or malformed field is a server-side bug and
        # fails loudly instead of proceeding without identity.
        service_key_id = state.sabichat_service_key_id
        if service_key_id is not None and identity.key_id == service_key_id:
            if (
                not isinstance(raw_sabi_user_id, str)
                or not 1 <= len(raw_sabi_user_id) <= MAX_USER_ID_CHARS
            ):
                return await finish(
                    _error_response(
                        500,
                        "Internal identity unavailable.",
                        "internal_identity_error",
                    ),
                    failure_category="internal_identity_error",
                )
            sabi_user_id = raw_sabi_user_id
        # Free Pool gate: narrow this request to explicitly mapped deployments
        # before the general eligibility checks, any budget reservation, or
        # provider execution. The attempt loop below routes over ``candidates``,
        # so reassigning it here also keeps fallback inside the allowlist.
        # Denial always happens before LiteLLM, with a Free-Pool-typed reason.
        shared_denial = await shared_inference_denial(state, store)
        if shared_denial is not None:
            # Emergency kill-switch: shared inference is not admitted, before
            # any budget reservation or provider execution.
            return await finish(
                _error_response(
                    403,
                    "Shared inference is currently disabled.",
                    shared_denial,
                ),
                failure_category=shared_denial,
            )
        if not state.free_pool.enabled:
            # Fail closed: a disabled gateway is not production-ready Free Chat.
            return await finish(
                _error_response(
                    503,
                    "Free Chat is not enabled on this gateway.",
                    FREE_POOL_UNAVAILABLE,
                ),
                failure_category=FREE_POOL_UNAVAILABLE,
            )
        free_pool_decision = evaluate_free_pool(candidates, state.free_pool)
        if not free_pool_decision.allowed:
            return await finish(
                _error_response(
                    403,
                    "The requested model is not eligible for Free Chat.",
                    free_pool_decision.reason or FREE_POOL_UNMAPPED_DEPLOYMENT,
                ),
                failure_category=free_pool_decision.reason or FREE_POOL_UNMAPPED_DEPLOYMENT,
            )
        try:
            free_pool_eligibility = state.router.evaluate_candidates(
                free_pool_decision.eligible_candidates,
                required_capabilities=classification.required_capabilities,
                **_route_source_filter(policy),
                **_key_provider_filter(identity),
            )
        except (KeyError, ValueError):
            return await finish(
                _error_response(
                    503,
                    "The Free Chat route is misconfigured.",
                    FREE_POOL_ROUTE_CONFIGURATION_ERROR,
                ),
                failure_category=FREE_POOL_ROUTE_CONFIGURATION_ERROR,
            )
        free_pool_denial = deny_reason_for_evaluation(free_pool_eligibility)
        if free_pool_denial is not None:
            if free_pool_denial == FREE_POOL_NO_CAPABLE_DEPLOYMENT:
                message = "No Free Chat deployment is verified for this request's capabilities."
            else:
                message = "No healthy Free Chat deployment is currently eligible for this request."
            return await finish(
                _error_response(503, message, free_pool_denial),
                failure_category=free_pool_denial,
            )
        candidates = list(free_pool_decision.eligible_candidates)
        # Authoritative attribution: the gate allowed this request, so every
        # later exit — success, fallback, provider failure, budget
        # reconciliation — finalizes through finish() with "free_pool".
        event = replace(event, usage_source="free_pool")
        # Per-user quota admission (pilot only): atomic check-and-reserve
        # before budget reservation or provider execution. Only requests
        # carrying trusted identity for an enrolled pilot user enter; every
        # other shape keeps the exact pre-quota path below.
        if sabi_user_id is not None and state.quota_policy.covers(sabi_user_id):
            if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or max_tokens < 1:
                return await finish(
                    _error_response(
                        400,
                        "A positive max_tokens is required for quota-metered requests.",
                        QUOTA_MAX_TOKENS_REQUIRED,
                    ),
                    failure_category=QUOTA_MAX_TOKENS_REQUIRED,
                )
            try:
                quota_input = estimate_input_tokens(payload.messages)
            except UnsupportedBudgetRequest:
                # SEC-02: typed code only; the exception text never reaches the client.
                return await finish(
                    _error_response(
                        400,
                        "This request shape cannot be quota-metered.",
                        QUOTA_MAX_TOKENS_REQUIRED,
                    ),
                    failure_category=QUOTA_MAX_TOKENS_REQUIRED,
                )
            quota_window = quota_window_start(event.created_at)
            try:
                admitted = await _run_accounting(
                    "quota_reserve",
                    store.check_and_reserve_quota,
                    sabi_user_id,
                    request_id,
                    quota_input + max_tokens,
                    quota_window,
                    state.quota_policy.daily_tokens,
                )
            except asyncio.CancelledError:
                # Admission was cancelled: the worker either never started
                # (queued-cancel: nothing reserved) or ran to completion and
                # _run_accounting already waited for its exit. Settle the
                # ambiguity by compensating idempotently: release is a no-op
                # unless this request_id actually holds a reservation.
                try:
                    await _run_accounting(
                        "quota_cleanup",
                        store.release_quota,
                        sabi_user_id,
                        request_id,
                        shield_cancellation=True,
                    )
                    quota_reserved = False
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error(
                        "Quota reservation release failed after cancellation: %s",
                        redact_secrets(exc),
                    )
                    cleanup_errors.append("quota_cleanup_failed")
                return await _cancelled_finish(
                    _error_response(499, "Client cancelled the request.", "client_cancelled"),
                    failure_category="client_cancelled",
                )
            except Exception:
                quota_denial: str | None = QUOTA_UNAVAILABLE
            else:
                quota_denial = None if admitted else QUOTA_EXCEEDED
            if quota_denial is not None:
                quota_status = 503 if quota_denial == QUOTA_UNAVAILABLE else 429
                message = (
                    "Quota enforcement is unavailable."
                    if quota_denial == QUOTA_UNAVAILABLE
                    else "Daily Free Chat quota exceeded."
                )
                reset_at = quota_reset_at(quota_window).isoformat()
                denied = _error_response(
                    quota_status,
                    message,
                    quota_denial,
                    reset_at=reset_at,
                )
                if quota_denial != QUOTA_UNAVAILABLE:
                    retry_after = quota_reset_at(quota_window) - datetime.now(UTC)
                    denied.headers["Retry-After"] = str(max(0, int(retry_after.total_seconds())))
                return await finish(
                    denied,
                    failure_category=quota_denial,
                )
            quota_reserved = True
            quota_user_id = sabi_user_id
            ledger.append(("quota", sabi_user_id))

    if not consolidated_admission:
        try:
            eligibility = state.router.evaluate_candidates(
                candidates,
                required_capabilities=classification.required_capabilities,
                **_route_source_filter(policy),
                **_key_provider_filter(identity),
            )
        except (KeyError, ValueError):
            return await finish(
                _error_response(
                    503,
                    "The requested route is misconfigured.",
                    "route_configuration_error",
                ),
                failure_category="route_configuration_error",
            )
        if not eligibility.capability_eligible_deployments:
            provider_excluded = any(
                reason.startswith("provider:")
                for reasons in eligibility.capability_excluded_deployments.values()
                for reason in reasons
            )
            provider_only = provider_excluded and all(
                all(reason.startswith("provider:") for reason in reasons)
                for reasons in eligibility.capability_excluded_deployments.values()
            )
            return await finish(
                _error_response(
                    503,
                    (
                        "No eligible deployment is allowed for this API key's providers."
                        if provider_only
                        else "No configured deployment is verified for this request's capabilities."
                    ),
                    "no_capable_deployment",
                    **(
                        {
                            "allowed_providers": sorted(
                                getattr(identity, "allowed_providers", ()) or ()
                            )
                        }
                        if provider_only
                        else {}
                    ),
                ),
                failure_category="no_capable_deployment",
            )
        if not eligibility.available_deployments:
            return await finish(
                _error_response(
                    503,
                    "No healthy deployment is currently eligible for this request.",
                    "no_healthy_deployment",
                ),
                failure_category="no_healthy_deployment",
            )

    if consolidated_admission:
        # S3 (WP-04, P-S3-10): consolidated order workspace budget -> key
        # budget -> rate limit -> routing, evaluated by one function. Reached
        # only when cloud_account.enabled is true AND the key is
        # workspace-scoped; the flag-off / legacy path above is unchanged.
        _ws_id = identity.workspace_id
        assert _ws_id is not None
        _billing_cfg = getattr(getattr(state, "config", None), "billing", None)
        _wallet_store = getattr(state, "wallet_store", None)
        _wallet_org = getattr(identity, "organisation_id", None)
        wallet_admission = bool(
            getattr(_billing_cfg, "enabled", False)
            and _wallet_org
            and _wallet_store is not None
        )
        try:
            estimated_input = estimate_input_tokens(payload.messages)
        except UnsupportedBudgetRequest:
            return await finish(
                _error_response(
                    400,
                    "This request shape cannot be budgeted.",
                    "budget_request_unsupported",
                ),
                failure_category="budget_request_unsupported",
            )
        _out_tokens = (
            max_tokens
            if isinstance(max_tokens, int) and not isinstance(max_tokens, bool) and max_tokens > 0
            else 0
        )
        if _out_tokens == 0:
            # Same output-cap requirement the key-budget path enforces: a
            # workspace budget must never admit on a zero worst-case estimate.
            _ws_configured = await state.store_executor.run(
                store.get_workspace_budgets, _ws_id
            )
            if _ws_configured:
                return await finish(
                    _error_response(
                        400,
                        "A positive max_tokens is required for budgeted requests.",
                        "budget_output_cap_required",
                    ),
                    failure_category="budget_output_cap_required",
                )
        candidate_deployments = [state.registry.get(name) for name in candidates]
        _ws_estimated_cost = estimated_cost_usd(
            candidate_deployments, estimated_input, _out_tokens
        )
        _ws_micro = usd_to_micro_usd(_ws_estimated_cost)
        if budget is not None:
            reserved_tokens = estimated_input + memory_cap + max_tokens
        _ws_eligibility: Any = None

        async def _workspace_gate() -> Any:
            nonlocal workspace_budget_reserved
            if _ws_micro is None:
                configured = await state.store_executor.run(
                    store.get_workspace_budgets, _ws_id
                )
                if configured:
                    return _error_response(
                        503,
                        "Pricing metadata is unavailable for this request's routing candidates.",
                        "budget_pricing_unavailable",
                    )
                return None
            denial = await _run_accounting(
                "workspace_budget_reserve",
                store.reserve_workspace_budget,
                _ws_id,
                request_id,
                _ws_micro,
                event.created_at,
            )
            if denial is None:
                workspace_budget_reserved = True
                return None
            refusal = WorkspaceBudgetRefusal(
                interval=denial["interval"],
                limit_micro_usd=denial["limit_micro_usd"],
                spent_micro_usd=denial["spent_micro_usd"],
            )
            state.webhooks.emit(
                "budget.exhausted",
                key_id=identity.key_id,
                window=refusal.interval,
                request_id=request_id,
                scope="workspace",
                workspace_id=_ws_id,
                limit_micro_usd=refusal.limit_micro_usd,
                spent_micro_usd=refusal.spent_micro_usd,
            )
            return JSONResponse(status_code=403, content=workspace_refusal_body(refusal))

        async def _key_budget_gate() -> Any:
            nonlocal budget_reserved
            _kb = budget
            assert _kb is not None
            if (
                _kb.daily_cost_usd is not None or _kb.monthly_cost_usd is not None
            ) and _ws_estimated_cost is None:
                return _error_response(
                    503,
                    "Pricing metadata is unavailable for this request's routing candidates.",
                    "budget_pricing_unavailable",
                )
            try:
                denial = await _run_accounting(
                    "budget_reserve",
                    store.reserve_budget,
                    identity.key_id,
                    request_id,
                    reserved_tokens,
                    _ws_estimated_cost,
                    event.created_at,
                )
            except asyncio.CancelledError:
                raise
            except Exception:
                return _error_response(
                    503,
                    "Budget reservation is unavailable.",
                    "budget_store_unavailable",
                )
            if denial is not None:
                if denial == "budget_changed":
                    return _error_response(
                        503,
                        "Budget configuration changed during admission.",
                        "budget_store_unavailable",
                    )
                if denial.endswith("pricing_unknown"):
                    return _error_response(
                        503,
                        "Pricing metadata is unavailable for the configured monetary budget.",
                        "budget_pricing_unavailable",
                    )
                state.webhooks.emit(
                    "budget.exhausted",
                    key_id=identity.key_id,
                    window=denial.split("_", 1)[0],
                    request_id=request_id,
                )
                return _error_response(
                    429,
                    "The API key's configured budget would be exceeded.",
                    "budget_exceeded",
                    window=denial.split("_", 1)[0],
                )
            budget_reserved = True
            ledger.append(("budget", None))
            return None

        async def _rate_limit_gate() -> Any:
            try:
                _limit = await state.store_executor.run(store.get_rate_limit, identity.key_id)
            except Exception:
                return _error_response(
                    503,
                    "Rate-limit configuration is unavailable.",
                    "rate_limit_unavailable",
                )
            if _limit is None:
                return None
            if state.rate_limiter is None:
                return _error_response(
                    503, "Rate limiting is unavailable.", "rate_limiter_unavailable"
                )
            _rl_key = identity.lineage_id or identity.key_id
            try:
                _decision = await state.rate_limiter.admit(_rl_key, _limit)
            except Exception:
                return _error_response(
                    503, "Rate limiting is unavailable.", "rate_limiter_unavailable"
                )
            if _decision.admitted:
                return None
            state.metrics.record_rate_limited()
            _denied = _error_response(
                429,
                "Per-key request rate limit exceeded.",
                "rate_limit_exceeded",
            )
            _denied.headers["Retry-After"] = str(_decision.retry_after_seconds or 1)
            return _denied

        async def _routing_gate() -> Any:
            nonlocal eligibility, _ws_eligibility
            try:
                _elig = state.router.evaluate_candidates(
                    candidates,
                    required_capabilities=classification.required_capabilities,
                    **_route_source_filter(policy),
                    **_key_provider_filter(identity),
                )
            except (KeyError, ValueError):
                return _error_response(
                    503,
                    "The requested route is misconfigured.",
                    "route_configuration_error",
                )
            if not _elig.capability_eligible_deployments:
                _provider_excluded = any(
                    reason.startswith("provider:")
                    for reasons in _elig.capability_excluded_deployments.values()
                    for reason in reasons
                )
                _provider_only = _provider_excluded and all(
                    all(reason.startswith("provider:") for reason in reasons)
                    for reasons in _elig.capability_excluded_deployments.values()
                )
                return _error_response(
                    503,
                    (
                        "No eligible deployment is allowed for this API key's providers."
                        if _provider_only
                        else "No configured deployment is verified for this request's capabilities."
                    ),
                    "no_capable_deployment",
                    **(
                        {
                            "allowed_providers": sorted(
                                getattr(identity, "allowed_providers", ()) or ()
                            )
                        }
                        if _provider_only
                        else {}
                    ),
                )
            if not _elig.available_deployments:
                return _error_response(
                    503,
                    "No healthy deployment is currently eligible for this request.",
                    "no_healthy_deployment",
                )
            eligibility = _elig
            _ws_eligibility = _elig
            return None

        async def _wallet_gate() -> Any:
            nonlocal wallet_reserved
            assert _wallet_store is not None
            if _ws_micro is None:
                return _error_response(
                    503,
                    "Pricing metadata is unavailable for this request's routing candidates.",
                    "budget_pricing_unavailable",
                )
            denial = await _run_accounting(
                "wallet_reserve",
                _wallet_store.reserve_wallet,
                _wallet_org,
                request_id,
                _ws_micro,
                event.created_at,
            )
            if denial is None:
                wallet_reserved = True
                return None
            return JSONResponse(
                status_code=402,
                content={
                    "detail": {
                        "type": "wallet_insufficient_funds",
                        "message": "Wallet balance is insufficient for this request.",
                        "scope": "wallet",
                        "balance_micro_usd": denial["balance_micro_usd"],
                        "required_micro_usd": denial["required_micro_usd"],
                    }
                },
            )

        _gates: dict[str, Any] = {
            "workspace_budget": _workspace_gate,
            "key_budget": _key_budget_gate if budget is not None else None,
            "wallet": _wallet_gate if wallet_admission else None,
            "rate_limit": _rate_limit_gate,
            "routing": _routing_gate,
        }
        _refusal = await evaluate_admission(
            admission_order(
                cloud_account_enabled=True,
                workspace_id=_ws_id,
                wallet_enabled=wallet_admission,
            ),
            _gates,
        )
        if _refusal is not None:
            _is_budget = _refusal.status_code == 403 or (
                _refusal.status_code == 429
                and b"rate_limit_exceeded" not in _refusal.body
            )
            return await finish(
                _refusal,
                failure_category="budget_exceeded" if _is_budget else None,
                release_budget=True,
            )
        memory_reserved = budget is not None
    if budget is not None and not consolidated_admission:
        # FS-006 phase 35 (step 2): the memory cap joins the reservation in
        # bytes. A non-budgeted project has no reservation, so
        # ``memory_reserved`` stays False and it has nothing to release.
        reserved_tokens = estimated_input + memory_cap + max_tokens
        memory_reserved = True
        candidate_deployments = [state.registry.get(name) for name in candidates]
        estimated_cost = estimated_cost_usd(candidate_deployments, estimated_input, max_tokens)
        if (
            budget.daily_cost_usd is not None or budget.monthly_cost_usd is not None
        ) and estimated_cost is None:
            return await finish(
                _error_response(
                    503,
                    "Pricing metadata is unavailable for this request's routing candidates.",
                    "budget_pricing_unavailable",
                ),
                failure_category="budget_pricing_unavailable",
            )
        try:
            denial = await _run_accounting(
                "budget_reserve",
                store.reserve_budget,
                identity.key_id,
                request_id,
                reserved_tokens,
                estimated_cost,
                event.created_at,
            )
        except asyncio.CancelledError:
            # Same contract as quota admission above: compensate
            # idempotently (release is a no-op without a reservation),
            # then finalize as cancelled.
            try:
                await _run_accounting(
                    "budget_cleanup",
                    store.release_budget,
                    identity.key_id,
                    request_id,
                    shield_cancellation=True,
                )
                budget_reserved = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error(
                    "Budget reservation release failed after cancellation: %s",
                    redact_secrets(exc),
                )
                cleanup_errors.append("budget_cleanup_failed")
            if workspace_budget_reserved:
                try:
                    await _run_accounting(
                        "workspace_budget_cleanup",
                        store.release_workspace_budget,
                        identity.workspace_id,
                        request_id,
                        shield_cancellation=True,
                    )
                    workspace_budget_reserved = False
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error(
                        "Workspace budget reservation release failed after cancellation: %s",
                        redact_secrets(exc),
                    )
                    cleanup_errors.append("workspace_budget_cleanup_failed")
            if wallet_reserved:
                _wstore = getattr(state, "wallet_store", None)
                _worg = getattr(identity, "organisation_id", None)
                if _wstore is not None and _worg:
                    try:
                        await _run_accounting(
                            "wallet_cleanup",
                            _wstore.release_wallet_hold,
                            _worg,
                            request_id,
                            shield_cancellation=True,
                        )
                        wallet_reserved = False
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        logger.error("Wallet hold release failed: %s", redact_secrets(exc))
                        cleanup_errors.append("wallet_cleanup_failed")

            # A quota reservation may already be held from the earlier
            # gate; release it too so pre-dispatch cancellation leaves
            # neither resource reserved.
            if quota_reserved and quota_user_id is not None:
                try:
                    await _run_accounting(
                        "quota_cleanup",
                        store.release_quota,
                        quota_user_id,
                        request_id,
                        shield_cancellation=True,
                    )
                    quota_reserved = False
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error(
                        "Quota reservation release failed after cancellation: %s",
                        redact_secrets(exc),
                    )
                    cleanup_errors.append("quota_cleanup_failed")
            return await _cancelled_finish(
                _error_response(499, "Client cancelled the request.", "client_cancelled"),
                failure_category="client_cancelled",
            )
        except Exception:
            return await finish(
                _error_response(
                    503,
                    "Budget reservation is unavailable.",
                    "budget_store_unavailable",
                ),
                failure_category="budget_reservation_unavailable",
            )
        if denial is not None:
            if denial == "budget_changed":
                return await finish(
                    _error_response(
                        503,
                        "Budget configuration changed during admission.",
                        "budget_store_unavailable",
                    ),
                    failure_category="budget_config_changed",
                )
            if denial.endswith("pricing_unknown"):
                return await finish(
                    _error_response(
                        503,
                        "Pricing metadata is unavailable for the configured monetary budget.",
                        "budget_pricing_unavailable",
                    ),
                    failure_category="budget_pricing_unavailable",
                )
            # FS-002: a budget ceiling refusal is an operator event; a rate
            # limit is not (it is transient and self-clearing). Emitted
            # before the response so the event exists even if settlement is
            # cancelled; `emit` is a deque append and cannot block.
            state.webhooks.emit(
                "budget.exhausted",
                key_id=identity.key_id,
                window=denial.split("_", 1)[0],
                request_id=request_id,
            )
            return await finish(
                _error_response(
                    429,
                    "The API key's configured budget would be exceeded.",
                    "budget_exceeded",
                    window=denial.split("_", 1)[0],
                ),
                failure_category="budget_exceeded",
            )
        budget_reserved = True
        ledger.append(("budget", None))

    # TBR-12: a cache hit is served after admission (rate limit, quota, budget
    # reservation) and before any provider call, so a hit is metered exactly
    # like a miss and can never bypass a governor. ``cache_key_value`` is bound
    # here so the success path can store without an unbound-variable risk.
    # PL12-T5: Idempotency-Key dedupe. Consulted only when the header is
    # present and the request is non-streaming; headerless requests never
    # touch the store and follow the byte-identical pre-existing path.
    idem_key = request.headers.get("idempotency-key")
    idem_replay = None
    if idem_key and not stream_requested:
        if len(idem_key) > 128 or not idem_key.isascii() or any(
            char.isspace() or ord(char) < 33 or ord(char) > 126
            for char in idem_key
        ):
            return await finish(
                _error_response(
                    400,
                    "Idempotency-Key must contain 1-128 ASCII visible characters.",
                    "idempotency_key_invalid",
                ),
                failure_category="idempotency_key_invalid",
            )
        idem_fingerprint = payload_fingerprint(payload.model_dump(mode="json"))
        idem_store = state.idempotency
        if idem_store is None:
            return await finish(
                _error_response(
                    503,
                    "Durable idempotency is unavailable.",
                    "idempotency_store_unavailable",
                ),
                failure_category="idempotency_store_unavailable",
            )
        if getattr(idem_store, "durable", False):
            if (
                not getattr(identity, "organisation_id", None)
                or not getattr(identity, "workspace_id", None)
                or not getattr(identity, "lineage_id", None)
            ):
                return await finish(
                    _error_response(
                        503,
                        "The authenticated key does not have a trusted tenant/lineage identity.",
                        "idempotency_tenant_identity_unavailable",
                    ),
                    failure_category="idempotency_tenant_identity_unavailable",
                )
            if not idem_store.ready():
                return await finish(
                    _error_response(
                        503,
                        "Durable idempotency is unavailable.",
                        "idempotency_store_unavailable",
                    ),
                    failure_category="idempotency_store_unavailable",
                )
            outcome, entry = idem_store.claim(
                organisation_id=identity.organisation_id,
                workspace_id=identity.workspace_id,
                key_lineage_id=identity.lineage_id,
                authenticated_key_id=identity.key_id,
                operation_class="chat_completion",
                client_key=idem_key,
                fingerprint=idem_fingerprint,
            )
            if outcome == "store_unavailable":
                return await finish(
                    _error_response(
                        503,
                        "Durable idempotency is unavailable.",
                        "idempotency_store_unavailable",
                    ),
                    failure_category="idempotency_store_unavailable",
                )
            if outcome == "tenant_identity_unavailable":
                return await finish(
                    _error_response(
                        503,
                        "The authenticated key does not have a trusted tenant/lineage identity.",
                        "idempotency_tenant_identity_unavailable",
                    ),
                    failure_category="idempotency_tenant_identity_unavailable",
                )
            if outcome == "conflict":
                return await finish(
                    _error_response(
                        409,
                        "Idempotency-Key was already used with a different payload.",
                        "idempotency_key_conflict",
                    ),
                    failure_category="idempotency_key_conflict",
                )
            if outcome == "replay" and entry is not None:
                from ..cache.response_cache import CacheEntry as _CacheEntry

                idem_replay = _CacheEntry(
                    body=entry["response_body"],
                    deployment=entry["response_deployment"] or "",
                    stored_at=(
                        entry["completed_at"].timestamp()
                        if hasattr(entry["completed_at"], "timestamp")
                        else 0.0
                    ),
                )
            elif outcome == "in_progress":
                response = _error_response(
                    429,
                    "The matching operation is still in progress.",
                    "operation_in_progress",
                )
                response.headers["Retry-After"] = "1"
                return await finish(response, failure_category="operation_in_progress")
            elif outcome == "unresolved":
                return await finish(
                    _error_response(
                        409,
                        "The matching operation outcome is unresolved.",
                        "idempotency_operation_unresolved",
                    ),
                    failure_category="idempotency_operation_unresolved",
                )
            elif outcome == "response_not_replayable":
                return await finish(
                    _error_response(
                        409,
                        "The matching operation completed but no replay-safe "
                        "response is available.",
                        "idempotency_response_not_replayable",
                    ),
                    failure_category="idempotency_response_not_replayable",
                )
            elif outcome == "confirmed_failure":
                return await finish(
                    _error_response(
                        409,
                        "The matching operation has a confirmed provider failure.",
                        "idempotency_confirmed_failure",
                    ),
                    failure_category="idempotency_confirmed_failure",
                )
            elif outcome == "claimed" and entry is not None:
                operation_id = entry["operation_id"]
                owner = entry["reservation_owner"]
                lease_id = entry["lease_id"]
                generation = entry["fencing_generation"]
                if not idem_store.authorize(
                    operation_id, owner, lease_id, generation
                ):
                    return await finish(
                        _error_response(
                            503,
                            "The durable idempotency reservation could not be authorized.",
                            "idempotency_reservation_unavailable",
                        ),
                        failure_category="idempotency_reservation_unavailable",
                    )
                if not idem_store.mark_invocation_started(
                    operation_id, owner, lease_id, generation
                ):
                    return await finish(
                        _error_response(
                            503,
                            "The durable provider execution boundary could not be recorded.",
                            "idempotency_execution_boundary_unavailable",
                        ),
                        failure_category="idempotency_execution_boundary_unavailable",
                    )
                idem_claim.update(
                    durable="true",
                    operation_id=operation_id,
                    owner=owner,
                    lease_id=lease_id,
                    generation=str(generation),
                )
        else:
            outcome, entry = idem_store.claim(
                identity.project_id, identity.key_id, idem_key, idem_fingerprint
            )
            if outcome == "conflict":
                return await finish(
                    _error_response(
                        409,
                        "Idempotency-Key was already used with a different payload.",
                        "idempotency_key_conflict",
                    ),
                    failure_category="idempotency_key_conflict",
                )
            if outcome == "claimed":
                idem_claim.update(
                    project_id=identity.project_id, key_id=identity.key_id, key=idem_key
                )
            elif outcome == "in_flight":
                done_entry = None
                for _ in range(100):
                    await asyncio.sleep(0.05)
                    done_entry = idem_store.get(identity.project_id, identity.key_id, idem_key)
                    if done_entry is not None:
                        break
                if done_entry is not None and done_entry.body is not None:
                    from ..cache.response_cache import CacheEntry as _CacheEntry

                    idem_replay = _CacheEntry(
                        body=done_entry.body,
                        deployment=done_entry.deployment or "",
                        stored_at=done_entry.stored_at,
                    )
            elif outcome == "replay" and entry is not None and entry.body is not None:
                from ..cache.response_cache import CacheEntry as _CacheEntry

                idem_replay = _CacheEntry(
                    body=entry.body,
                    deployment=entry.deployment or "",
                    stored_at=entry.stored_at,
                )
    cache_key_value: str | None = None
    if state.response_cache is not None or idem_replay is not None:
        cache_key_value = _cache_key_for(
            state,
            identity=identity,
            payload=payload,
            candidates=candidates,
            stream=stream_requested,
            extras=extras,
            temperature=temperature,
        )
        semantic_hit = None
        semantic_vector: tuple[float, ...] | None = None
        cached = idem_replay
        if cache_key_value is not None or idem_replay is not None:
            if cache_key_value is not None and cached is None and state.response_cache is not None:
                cached = state.response_cache.get(cache_key_value)
                state.response_cache.metrics.record_lookup(EXACT_LAYER)
            if cached is None:
                # P-2 slice 2: only after an exact miss, and only for a
                # request the exact layer would have cached. A semantic hit
                # is served through the same path as an exact hit, labelled
                # with its score so a caller can tell them apart.
                semantic_hit, semantic_vector = _semantic_lookup(
                    state,
                    identity=identity,
                    payload=payload,
                    cache_key_value=cache_key_value,
                )
                if semantic_hit is not None:
                    cached = semantic_hit.entry
                    _credit_cache_hit(state, SEMANTIC_LAYER, cached)
            if cached is not None:
                if semantic_hit is None:
                    _credit_cache_hit(state, EXACT_LAYER, cached)
                body = cached.body
                last_deployment = cached.deployment
                success_usage = _actual_tokens(body)
                if success_usage is not None:
                    actual_usage_parts.append(success_usage)
                    cost_usage_parts.append((cached.deployment, success_usage))
                _cache_part = _cache_usage(body)
                if _cache_part is not None:
                    cache_usage_parts.append(_cache_part)
                if success_usage is None or success_usage[2] is None:
                    provider_usage_unknown = True
                hit_cost = _actual_cost(
                    state,
                    [(cached.deployment, success_usage)] if success_usage else [],
                    success_usage is None or success_usage[2] is None,
                )
                # A hit is an attempt like any other: it must carry a feature
                # snapshot, or the finalized event fails its attempt contract
                # (one snapshot per outcome). The snapshot records what is
                # true — the cached deployment answered, nothing was routed.
                hit_decision = _cache_hit_decision(cached.deployment)
                hit_decided_at = datetime.now(UTC)
                try:
                    hit_snapshot = make_pre_routing_snapshot(
                        logical_request_id=request_id,
                        attempt_number=1,
                        decision_timestamp=hit_decided_at,
                        requested_alias=payload.model[:256],
                        request_type=classification.request_type.value,
                        routing_policy_id=policy.name,
                        routing_strategy=policy.strategy,
                        messages=payload.messages,
                        options={
                            **extras,
                            "stream": stream_requested,
                            "temperature": temperature,
                            "max_tokens": max_tokens,
                        },
                        decision=hit_decision,
                    )
                except Exception:
                    logger.error("Cache-hit feature snapshot construction failed.")
                    return await finish(
                        _error_response(
                            500,
                            "Decision telemetry could not be constructed.",
                            "telemetry_integrity_error",
                        ),
                        deployment=last_deployment,
                        tokens=(None, None, None)
                        if provider_usage_unknown
                        else _sum_actual_tokens(actual_usage_parts),
                        actual_cost=(
                            _prov := _cost_provenance(
                                state, cost_usage_parts, provider_usage_unknown
                            )
                        ).cost_usd,
                        cost_fields=_cost_fields(state, _prov),
                        release_budget=False,
                        failure_category="telemetry_snapshot_invalid",
                    )
                try:
                    hit_snapshot_persisted = await _run_accounting(
                        "snapshot",
                        store.append_pre_routing_feature_snapshot,
                        request_id,
                        hit_snapshot,
                    )
                except asyncio.CancelledError:
                    raise
                except UsageEventValidationError as exc:
                    logger.error("Cache-hit feature snapshot rejected: %s", redact_secrets(exc))
                    return await finish(
                        _error_response(
                            500,
                            "Decision telemetry failed its integrity checks.",
                            "telemetry_integrity_error",
                        ),
                        deployment=last_deployment,
                        tokens=(None, None, None)
                        if provider_usage_unknown
                        else _sum_actual_tokens(actual_usage_parts),
                        actual_cost=(
                            _prov := _cost_provenance(
                                state, cost_usage_parts, provider_usage_unknown
                            )
                        ).cost_usd,
                        cost_fields=_cost_fields(state, _prov),
                        release_budget=False,
                        failure_category="telemetry_snapshot_invalid",
                    )
                except Exception:
                    logger.error("Cache-hit feature snapshot persistence failed.")
                    return await finish(
                        _error_response(
                            500,
                            "Decision telemetry could not be persisted.",
                            "telemetry_integrity_error",
                        ),
                        deployment=last_deployment,
                        tokens=(None, None, None)
                        if provider_usage_unknown
                        else _sum_actual_tokens(actual_usage_parts),
                        actual_cost=(
                            _prov := _cost_provenance(
                                state, cost_usage_parts, provider_usage_unknown
                            )
                        ).cost_usd,
                        cost_fields=_cost_fields(state, _prov),
                        release_budget=False,
                        failure_category="telemetry_snapshot_invalid",
                    )
                if not hit_snapshot_persisted:
                    logger.error("Cache-hit feature snapshot persistence was rejected.")
                    return await finish(
                        _error_response(
                            500,
                            "Decision telemetry could not be persisted.",
                            "telemetry_integrity_error",
                        ),
                        deployment=last_deployment,
                        tokens=(None, None, None)
                        if provider_usage_unknown
                        else _sum_actual_tokens(actual_usage_parts),
                        actual_cost=(
                            _prov := _cost_provenance(
                                state, cost_usage_parts, provider_usage_unknown
                            )
                        ).cost_usd,
                        cost_fields=_cost_fields(state, _prov),
                        release_budget=False,
                        failure_category="telemetry_snapshot_invalid",
                    )
                pre_routing_features.append(hit_snapshot)
                routing_decisions.append(
                    _routing_attempt_event(
                        request_id=request_id,
                        attempt=1,
                        decision=hit_decision,
                        request_type=classification.request_type.value,
                        decided_at=hit_decided_at,
                        attempt_started_at=hit_decided_at,
                        attempt_completed_at=hit_decided_at,
                        outcome="success",
                        latency_ms=0.0,
                        usage=success_usage,
                        actual_cost_usd=hit_cost,
                        failure_category=None,
                        http_status=200,
                    )
                )
                hit_headers = {
                    "X-SabiRoute-Deployment": cached.deployment,
                    "X-SabiRoute-Policy": policy.name,
                    "X-SabiRoute-Attempt": "0",
                    CACHE_HEADER: "hit",
                    "X-SabiRoute-Cache-Original-Request": cached.request_id or "",
                }
                if idem_replay is not None:
                    hit_headers["X-SabiRoute-Idempotency"] = "replayed"
                if semantic_hit is not None:
                    hit_headers[CACHE_HEADER] = SEMANTIC_HIT
                    hit_headers[SIMILARITY_HEADER] = f"{semantic_hit.similarity:.6f}"
                if isinstance(body, dict) and tool_allowlist is not None:
                    body, tool_decisions = apply_to_body(body, tool_allowlist)
                    state.tool_audit.record(
                        project_id=identity.project_id,
                        request_id=request_id,
                        decisions=tool_decisions,
                    )
                    hit_headers.update(decision_headers(tool_decisions))
                if policy_error:
                    hit_headers["X-Sabiroute-Tool-Policy-Error"] = policy_error
                return await finish(
                    JSONResponse(status_code=200, content=body, headers=hit_headers),
                    deployment=cached.deployment,
                    tokens=(None, None, None)
                    if provider_usage_unknown
                    else _sum_actual_tokens(actual_usage_parts),
                    actual_cost=(
                        _prov := _cost_provenance(state, cost_usage_parts, provider_usage_unknown)
                    ).cost_usd,
                    cost_fields=_cost_fields(state, _prov),
                    release_budget=False,
                )

    async def _handle_attempt_loop_cancellation(
        exc: asyncio.CancelledError,
    ) -> JSONResponse:
        if attempted:
            await finish(
                _error_response(499, "Client cancelled the request.", "client_cancelled"),
                deployment=last_deployment,
                tokens=(None, None, None)
                if provider_usage_unknown
                else _sum_actual_tokens(actual_usage_parts),
                failure_category="client_cancelled",
                actual_cost=(
                    _prov := _cost_provenance(state, cost_usage_parts, provider_usage_unknown)
                ).cost_usd,
                cost_fields=_cost_fields(state, _prov),
                release_budget=False,
            )
            raise exc
        await _compensate_all()
        return await _cancelled_finish(
            _error_response(499, "Client cancelled the request.", "client_cancelled"),
            failure_category="client_cancelled",
        )

    # I9 window: strictly after the request has been admitted and strictly before
    # any provider call. The transform is resolved per attempt route and cached
    # (see transform_for_route below): I3 requires exactly one effective request
    # per logical request, so every attempt on the same route reuses that route's
    # single transformed message list rather than re-transform and risk sending
    # two different effective requests for one reservation, while a fallback onto
    # another route never carries this route's transform. Built dark — the default
    # policy is disabled and a disabled policy returns the message list untouched, so
    # the bytes reaching the provider are those that always reached it. The guard
    # wraps the whole transform, so no failure here can become a client 4xx.
    # TE-2 (phase 66): prompt-cache alignment runs before the transform
    # pipeline so the protected prefix it emits is the one compression sees.
    # Disabled by default: while off, messages reach run_transform unchanged.
    alignment_config = getattr(state.config, "cache_alignment", None)
    effective_messages = payload.messages
    if alignment_config is not None and alignment_config.enabled:
        alignment_provider: str | None = None
        if candidates and state.registry.has_deployment(candidates[0]):
            alignment_provider = getattr(
                state.registry.get(candidates[0]), "provider", None
            )
        alignment_volatile: frozenset[int] = frozenset()
        if memory_cap > 0 and not memory_opt_out:
            # Memory injection appends volatile content to the final system
            # message: never place a cache breakpoint on it.
            # These are payload-order indices; align() remaps them
            # through any canonical reorder.
            last_system = max(
                (
                    index
                    for index, message in enumerate(payload.messages)
                    if isinstance(message, dict) and message.get("role") == "system"
                ),
                default=None,
            )
            if last_system is not None:
                alignment_volatile = frozenset({last_system})
        alignment_result = align_cache_prefix(
            payload.messages,
            config=alignment_config,
            provider=alignment_provider,
            tools=extras.get("tools"),
            key=identity.key_id,
            route=policy.name,
            volatile_indices=alignment_volatile,
        )
        effective_messages = alignment_result.messages
    # SCIE-14 (phase 77), review-r1 finding 1: the R6.4 transform is resolved
    # per attempt route, never hoisted for the initially selected route alone.
    # A route is a routing-policy name and the effective optimization policy
    # is a function of that name, so the transform is cached per distinct
    # route a logical request reaches. While every attempt stays on the
    # request's routing policy, ``run_transform`` runs exactly once (I3: one
    # effective request per logical request). An attempt that ever runs under
    # another route can only send that route's own transform — a route whose
    # effective policy is disabled gets the input byte-identical.
    route_transforms: dict[str, tuple[Any, dict[str, Any] | None]] = {}

    def transform_for_route(route_name: str) -> tuple[Any, dict[str, Any] | None]:
        cached = route_transforms.get(route_name)
        if cached is None:
            outcome = run_transform(
                messages=effective_messages,
                policy=resolve_optimization_policy(state.optimization, route_name),
                required_capabilities=classification.required_capabilities,
                request_id=request_id,
                tools=extras.get("tools"),
                logger=logger,
            )
            # SCIE-14 (phase 77): the delta the transform actually removed,
            # measured by the same helper the preview reports; None when
            # nothing changed.
            cached = (
                outcome.messages,
                transform_usage_record(effective_messages, outcome),
            )
            route_transforms[route_name] = cached
        return cached

    attempt_messages, transform_record = transform_for_route(policy.name)

    # FS-006 phase 35 (work item 3, steps 3-4, D12): assemble the block
    # once — it never enters ``classify_request``'s messages argument — and
    # keep the payload for every attempt. The request messages are never
    # mutated: ``original_messages`` stays untouched and each attempt builds
    # or sends its own list, so a dropped block is reversible mid-loop and a
    # fallback attempt sees the original messages.
    original_messages = attempt_messages
    def inject_memory(base: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        """The memory-injected copy of ``base`` (D2 placement), or ``None``.

        Built per base list so a fallback attempt on another route injects
        into that route's own transformed messages, never into a copy of
        another route's transform output (SCIE-14, review-r1 finding 1).
        """
        if memory_outcome is None or not memory_outcome.injected:
            return None
        # Placement (D2): append to the final system message, after the
        # stable prompt prefix.
        system_index = next(
            (
                index
                for index in range(len(base) - 1, -1, -1)
                if isinstance(base[index], dict)
                and base[index].get("role") == "system"
            ),
            None,
        )
        if system_index is None:
            logger.warning(
                "memory_no_system_message project=%s",
                identity.project_id,
            )
            return None
        system_message = base[system_index]
        system_content = system_message.get("content")
        if not isinstance(system_content, str):
            # Rev 7 (R6 M2): list content is accepted when no budget is
            # configured; memory must not turn an accepted request into an
            # error. Messages stay untouched.
            logger.warning(
                "memory_system_message_not_text project=%s",
                identity.project_id,
            )
            return None
        injected = list(base)
        edited_system = dict(system_message)
        edited_system["content"] = (
            system_content + "\n" + (memory_outcome.payload or "")
        )
        injected[system_index] = edited_system
        return injected

    if memory_cap > 0 and not memory_opt_out:
        memory_engine = getattr(store, "engine", None)
        if memory_engine is None:
            logger.warning("memory_store_unavailable category=EngineMissing")
        else:
            try:
                memory_outcome = assemble_memory(
                    memory_engine, state.config, identity.project_id
                )
            except Exception:
                memory_outcome = None
            memory_injected_messages = inject_memory(attempt_messages)
            if (
                memory_injected_messages is None
                and memory_outcome is not None
                and memory_outcome.injected
            ):
                # A payload that cannot be placed on this message list (no
                # system message, non-text content) is "no memory", exactly
                # as before: the response carries no injection header.
                memory_outcome = None
    # The reservation covers memory only while the block is actually
    # injected: an assemble that produced no payload releases its cap right
    # away, so the retry math is never inflated by unused memory (D6).
    if memory_reserved and memory_injected_messages is None:
        reserved_tokens -= memory_cap
        memory_reserved = False

    for attempt in range(1, policy.max_attempts + 1):
        if _deadline_expired(request):
            # Absolute deadline passed before this attempt could start.
            # Never begin upstream work merely to report a richer error.
            last_error_category = "deadline_exceeded"
            break
        if free_chat_requested:
            # Kill-switch re-check per attempt: a disable lands no later than
            # the next routing decision on every instance. In-flight attempts
            # are never cancelled by this — documented limitation — but no
            # further deployment is attempted once disabled.
            try:
                allowed_shared = await _run_accounting(
                    "shared_inference_check",
                    store.get_shared_inference,
                )
            except asyncio.CancelledError as exc:
                return await _handle_attempt_loop_cancellation(exc)
            except Exception:
                attempt_denial: str | None = SHARED_INFERENCE_DISABLED
            else:
                attempt_denial = None if allowed_shared is True else SHARED_INFERENCE_DISABLED
            if attempt_denial is not None:
                return await finish(
                    _error_response(
                        403,
                        "Shared inference is currently disabled.",
                        attempt_denial,
                    ),
                    deployment=last_deployment,
                    tokens=(None, None, None)
                    if provider_usage_unknown
                    else _sum_actual_tokens(actual_usage_parts),
                    actual_cost=(
                        _prov := _cost_provenance(state, cost_usage_parts, provider_usage_unknown)
                    ).cost_usd,
                    cost_fields=_cost_fields(state, _prov),
                    release_budget=not attempted,
                    failure_category=attempt_denial,
                )
        decision_at = datetime.now(UTC) if policy.strategy != "measured" else None
        try:
            route_decision = state.router.choose_deployment(
                candidates,
                policy_name=policy.name,
                attempted=attempted,
                required_capabilities=classification.required_capabilities,
                request_type=classification.request_type,
                strategy=policy.strategy,
                **_route_source_filter(policy),
                **_key_provider_filter(identity),
            )
        except (NoCapableDeploymentError, NoHealthyDeploymentError, ValueError):
            if not attempted and getattr(identity, "allowed_providers", None) is not None:
                # S2 (P-S2-08): every candidate was excluded because of the key's
                # declared-provider allowlist. Remember that fact so the post-loop
                # path answers the existing no-candidate typed error.
                try:
                    probe = state.router.evaluate_candidates(
                        candidates,
                        required_capabilities=classification.required_capabilities,
                        **_route_source_filter(policy),
                        **_key_provider_filter(identity),
                    )
                except (KeyError, ValueError):
                    probe = None
                if (
                    probe is not None
                    and not probe.capability_eligible_deployments
                    and probe.capability_excluded_deployments
                    and all(
                        all(reason.startswith("provider:") for reason in reasons)
                        for reasons in probe.capability_excluded_deployments.values()
                    )
                ):
                    provider_no_candidate = tuple(
                        sorted(set(getattr(identity, "allowed_providers", ()) or ()))
                    )
            break  # every candidate has been attempted

        # SCIE-14 (phase 77), review-r1 finding 1: the transform an attempt
        # sends is the transform of the route the attempt actually runs under.
        # ``choose_deployment`` reports the routing policy it ran under in
        # ``metadata["policy"]``. Every reachable attempt uses this request's
        # routing policy (``policy_name=policy.name`` with the candidate list
        # resolved once for it), so the cached transform is reused; an attempt
        # that ever runs under another route selects that route's own cached
        # transform and its own memory-injected copy, and ``transform_record``
        # follows the attempt that is actually sent.
        decision_metadata = getattr(route_decision, "metadata", None)
        attempt_route = policy.name
        if isinstance(decision_metadata, dict):
            attempt_route = str(decision_metadata.get("policy") or policy.name)
        attempt_original = original_messages
        attempt_memory = memory_injected_messages
        if attempt_route != policy.name:
            attempt_original, attempt_record = transform_for_route(attempt_route)
            attempt_memory = inject_memory(attempt_original)
            transform_record = attempt_record

        decision_at = (
            route_decision.explanation.scoring_as_of
            if route_decision.explanation is not None
            and route_decision.explanation.scoring_as_of is not None
            else decision_at or datetime.now(UTC)
        )

        # FS-006 phase 35 (work item 3, step 5): context recheck for this
        # attempt. The deployment is only known now (D8), so the recheck
        # runs per attempt inside the loop — a fallback to a smaller window
        # is checked too (ADR-001 rule 9). ``context_window`` is in provider
        # tokens; the compared figure is the byte count with no division
        # (D11): bytes bound tokens for a byte-oriented tokenizer, so the
        # comparison is conservative and can drop a block that would have
        # fit — the direction to err in.
        if attempt_memory is not None and not memory_dropped:
            attempt_deployment = state.registry.get(route_decision.deployment)
            context_window = getattr(attempt_deployment, "context_window", None)
            if context_window is None:
                # Undeclared means skip and log, never guess (work item 5).
                logger.warning(
                    "memory_context_window_unknown deployment=%s",
                    route_decision.deployment,
                )
            else:
                try:
                    injected_bytes = estimate_input_tokens(attempt_memory)
                except UnsupportedBudgetRequest:
                    # D13 / rev 7 (R6 H1): ``estimate_input_tokens`` raises
                    # on shapes the gateway accepts when no budget is
                    # configured (empty list, non-str content, non-scalar
                    # fields). Skip the recheck and send the injected
                    # messages; memory never turns an accepted request into
                    # an error.
                    logger.warning(
                        "memory_context_check_unsupported deployment=%s",
                        route_decision.deployment,
                    )
                else:
                    if injected_bytes > context_window:
                        memory_dropped = True
                        # Release the cap only while it is still held:
                        # exactly once, and never again in the retry math
                        # (R4 F1).
                        if memory_reserved:
                            reserved_tokens -= memory_cap
                            memory_reserved = False
                        logger.warning(
                            "memory_context_overflow deployment=%s",
                            route_decision.deployment,
                        )

        # Step 5 / D12: this attempt sends the injected copy or the original
        # messages, never a partially edited list. Once dropped, every
        # later attempt sends the original too.
        provider_messages = (
            attempt_original
            if memory_dropped or attempt_memory is None
            else attempt_memory
        )

        attempt_max_tokens = max_tokens
        if budget_reserved and budget is not None:
            if budget.daily_cost_usd is not None or budget.monthly_cost_usd is not None:
                spent_cost = _actual_cost(state, cost_usage_parts, False)
                if spent_cost is None and cost_usage_parts:
                    break
                # Unreachable by construction: ``estimated_cost`` is computed
                # once above and never reassigned, and a cost budget with
                # unpriceable candidates already answered 503 before the loop
                # was entered. Kept as the floor the arithmetic below needs,
                # not as a live branch.
                if estimated_cost is None:  # pragma: no cover
                    break
                remaining_cost = estimated_cost - (spent_cost or Decimal(0))
                deployment = state.registry.get(route_decision.deployment)
                input_price = deployment.input_cost_per_million_tokens
                output_price = deployment.output_cost_per_million_tokens
                if input_price is None or output_price is None:
                    break
                input_cost = Decimal(estimated_input) * input_price / Decimal(1_000_000)
                output_cost = output_price / Decimal(1_000_000)
                if remaining_cost <= input_cost:
                    break
                if output_cost > 0:
                    cost_output_cap = int(
                        ((remaining_cost - input_cost) / output_cost).to_integral_value(
                            rounding=ROUND_FLOOR
                        )
                    )
                    attempt_max_tokens = min(attempt_max_tokens, cost_output_cap)
            if attempt_max_tokens < 1:
                break

        try:
            feature_snapshot = make_pre_routing_snapshot(
                logical_request_id=request_id,
                attempt_number=attempt,
                decision_timestamp=decision_at,
                requested_alias=payload.model[:256],
                request_type=classification.request_type.value,
                routing_policy_id=policy.name,
                routing_strategy=policy.strategy,
                messages=payload.messages,
                options={
                    **extras,
                    "stream": stream_requested,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                },
                decision=route_decision,
            )
        except Exception:
            logger.error("Pre-routing feature snapshot construction failed.")
            return await finish(
                _error_response(
                    500,
                    "Decision telemetry could not be constructed.",
                    "telemetry_integrity_error",
                ),
                deployment=last_deployment,
                tokens=(None, None, None)
                if provider_usage_unknown
                else _sum_actual_tokens(actual_usage_parts),
                actual_cost=(
                    _prov := _cost_provenance(state, cost_usage_parts, provider_usage_unknown)
                ).cost_usd,
                cost_fields=_cost_fields(state, _prov),
                release_budget=not attempted,
                failure_category="telemetry_snapshot_invalid",
            )
        try:
            snapshot_persisted = await _run_accounting(
                "snapshot",
                store.append_pre_routing_feature_snapshot,
                request_id,
                feature_snapshot,
            )
        except asyncio.CancelledError as exc:
            # Snapshot write cancelled: when no upstream attempt has run yet,
            # compensate held reservations and finalize as an unattempted
            # cancelled request; when an earlier attempt already executed,
            # reconcile/settle and finalize with that attempt's attribution.
            return await _handle_attempt_loop_cancellation(exc)
        except UsageEventValidationError as exc:
            logger.error("Pre-routing feature snapshot rejected: %s", redact_secrets(exc))
            return await finish(
                _error_response(
                    500,
                    "Decision telemetry failed its integrity checks.",
                    "telemetry_integrity_error",
                ),
                deployment=last_deployment,
                tokens=(None, None, None)
                if provider_usage_unknown
                else _sum_actual_tokens(actual_usage_parts),
                actual_cost=(
                    _prov := _cost_provenance(state, cost_usage_parts, provider_usage_unknown)
                ).cost_usd,
                cost_fields=_cost_fields(state, _prov),
                release_budget=not attempted,
                failure_category="telemetry_snapshot_invalid",
            )
        except Exception:
            logger.error("Pre-routing feature snapshot persistence failed.")
            return await snapshot_persistence_failure()
        if not snapshot_persisted:
            logger.error("Pre-routing feature snapshot persistence was rejected.")
            return await snapshot_persistence_failure()

        pre_routing_features.append(feature_snapshot)
        attempted.append(route_decision.deployment)
        last_deployment = route_decision.deployment
        state.metrics.record_request(route_decision.deployment)

        attempt_started_at = datetime.now(UTC)
        started = time.perf_counter()
        stream_session: LiteLLMStream | None = None
        stream_iterator: AsyncIterator[bytes] | None = None
        first_frame: bytes | None = None
        try:
            if stream_requested:
                stream_extras = dict(extras)
                stream_extras["stream_options"] = stream_extras.get(
                    "stream_options", {"include_usage": True}
                )
                stream_session = await state.client.start_chat_completion_stream(
                    route_decision,
                    provider_messages,
                    temperature=temperature,
                    max_tokens=attempt_max_tokens,
                    **stream_extras,
                )
                stream_iterator = stream_session.events()
                try:
                    first_frame = await anext(stream_iterator)
                except StopAsyncIteration as exc:
                    raise EngineError(
                        "LiteLLM stream ended before its first event."
                    ) from exc
                except Exception as exc:
                    raise EngineError(
                        "LiteLLM stream failed before its first event."
                    ) from exc
            else:
                body = await _complete_hedged_or_plain(
                    state,
                    route_decision=route_decision,
                    candidates=list(candidates),
                    provider_messages=provider_messages,
                    temperature=temperature,
                    max_tokens=attempt_max_tokens,
                    extras=extras,
                    durable_idempotent=bool(
                        idem_claim and idem_claim.get("durable") == "true"
                    ),
                )
                _hw = getattr(body, "_sabi_hedge_winner", None)
                if _hw and _hw != route_decision.deployment:
                    _second_entry = state.registry.get(_hw)
                    state.metrics.record_request(_hw)
                    route_decision = route_decision.__class__(
                        deployment=_hw,
                        provider=(
                            _second_entry.provider
                            if _second_entry is not None
                            else route_decision.provider
                        ),
                        reason="hedged_second_branch_won",
                    )
        except EngineError as exc:
            attempt_completed_at = datetime.now(UTC)
            durable_claim = bool(
                idem_claim and idem_claim.get("durable") == "true"
            )
            if durable_claim:
                idem_store = state.idempotency
                operation_id = idem_claim["operation_id"]
                owner = idem_claim["owner"]
                lease_id = idem_claim["lease_id"]
                generation = int(idem_claim["generation"])
                # IDEM-06R-04: a status-bearing EngineError here is not
                # proof that the provider did not execute — the response
                # may have been lost after acceptance, and an HTTP status
                # alone cannot distinguish the two. Classify every
                # EngineError on a durable claim as UNKNOWN (owner-led
                # recovery), matching the S4-D2-02 replay path; only
                # proven pre-send outcomes may be confirmed failures.
                if idem_store is not None:
                    idem_store.mark_unknown(
                        operation_id, owner, lease_id, generation
                    )
            if stream_session is not None:
                try:
                    await stream_session.aclose()
                except Exception:
                    # Preserve the provider failure outcome even if cleanup fails.
                    pass
            elapsed_ms = (time.perf_counter() - started) * 1000
            # A4: carry the classified reason, so the health console can say
            # *why* a deployment is resting instead of only that it is.
            error_category = _error_category(exc)
            if exc.status_code in {401, 403}:
                # SEC-A8 owner policy: 401 cools the shared credential route,
                # 403 cools the model route. Neither is retried with the same
                # key/route, and the provider response body is never logged or
                # persisted (it may echo a credential).
                deployment_obj = None
                try:
                    deployment_obj = state.registry.get(route_decision.deployment)
                except Exception:
                    deployment_obj = None
                credential_id = (
                    credential_route_id(deployment_obj)
                    if deployment_obj is not None
                    else route_decision.deployment
                )
                members: list[str] = []
                for entry in state.registry.list_deployments():
                    try:
                        if credential_route_id(entry) == credential_id:
                            members.append(entry.name)
                    except Exception:
                        continue
                cooldown = state.health.mark_auth_failure(
                    route_decision.deployment,
                    exc.status_code,
                    credential_scope=credential_id,
                    member_deployments=members,
                )
                logger.warning(
                "provider_auth_failure deployment=%s status=%d class=auth "
                "scope=%s ttl_seconds=%d",
                    route_decision.deployment,
                    exc.status_code,
                    cooldown.scope,
                    int((cooldown.until - cooldown.set_at).total_seconds()),
                )
                state.errors.record(
                    "auth",
                    route_decision.deployment,
                    "Provider authentication failed (HTTP 401/403); "
                    + redact_secrets(str(exc)),
                )
            else:
                state.health.mark_failure(route_decision.deployment, error_category)
                state.errors.record(
                    error_category, route_decision.deployment, redact_secrets(exc)
                )
            state.metrics.record_failure()
            last_error_category = error_category
            failure_usage = _actual_tokens(exc.response_body)
            _cache_part = _cache_usage(exc.response_body)
            if _cache_part is not None:
                cache_usage_parts.append(_cache_part)
            if failure_usage is not None:
                actual_usage_parts.append(failure_usage)
                cost_usage_parts.append((route_decision.deployment, failure_usage))
                if failure_usage[2] is None:
                    provider_usage_unknown = True
            else:
                # A missing usage object means usage is unknown (B5) for both
                # the budget and quota governors — not only when a budget is
                # reserved.
                provider_usage_unknown = True

            failure_cost = _actual_cost(
                state,
                [(route_decision.deployment, failure_usage)] if failure_usage else [],
                failure_usage is None or failure_usage[2] is None,
            )
            routing_decisions.append(
                _routing_attempt_event(
                    request_id=request_id,
                    attempt=attempt,
                    decision=route_decision,
                    request_type=classification.request_type.value,
                    decided_at=decision_at,
                    attempt_started_at=attempt_started_at,
                    attempt_completed_at=attempt_completed_at,
                    outcome="failure",
                    latency_ms=elapsed_ms,
                    usage=failure_usage,
                    actual_cost_usd=failure_cost,
                    failure_category=last_error_category,
                    http_status=exc.status_code,
                )
            )

            status = exc.status_code
            if durable_claim:
                break
            retryable = status is None or status >= 500 or status in RETRYABLE_STATUS_CODES
            if not retryable or (budget_reserved and provider_usage_unknown):
                break
            if budget_reserved and failure_usage is not None:
                used = sum(part[2] or 0 for part in actual_usage_parts)
                # FS-006 phase 35 (step 6): the memory cap is subtracted
                # exactly once — here, while the flag is still set. After an
                # overflow release the flag is False, so the cap is never
                # subtracted again.
                remaining = reserved_tokens - (memory_cap if memory_reserved else 0) - used
                if remaining <= estimated_input:
                    break
                max_tokens = min(max_tokens, remaining - estimated_input)
            continue
        except asyncio.CancelledError:
            # Cancellation arrives here for caller disconnects AND for the
            # middleware deadline (which cancels the downstream task). The
            # published deadline instant tells them apart: past it, this is
            # our own budget expiring, not proof the caller left.
            attempt_completed_at = datetime.now(UTC)
            if stream_session is not None:
                try:
                    await stream_session.aclose()
                except asyncio.CancelledError:
                    # The request is already being finalized as cancelled;
                    # cleanup cancellation must not bypass its telemetry.
                    pass
                except Exception:
                    pass
            elapsed_ms = (time.perf_counter() - started) * 1000
            if _deadline_expired(request):
                if budget_reserved:
                    provider_usage_unknown = True
                state.errors.record(
                    "deadline_exceeded",
                    route_decision.deployment,
                    "Request deadline exceeded before the attempt completed.",
                )
                routing_decisions.append(
                    _routing_attempt_event(
                        request_id=request_id,
                        attempt=attempt,
                        decision=route_decision,
                        request_type=classification.request_type.value,
                        decided_at=decision_at,
                        attempt_started_at=attempt_started_at,
                        attempt_completed_at=attempt_completed_at,
                        outcome="failure",
                        latency_ms=elapsed_ms,
                        usage=None,
                        actual_cost_usd=None,
                        failure_category="deadline_exceeded",
                        http_status=None,
                    )
                )
                last_error_category = "deadline_exceeded"
                return await finish(
                    _error_response(
                        503,
                        "The request exceeded its processing deadline.",
                        "deadline_exceeded",
                    ),
                    deployment=route_decision.deployment,
                    tokens=(None, None, None),
                    failure_category="deadline_exceeded",
                    actual_cost=None,
                )
            routing_decisions.append(
                _routing_attempt_event(
                    request_id=request_id,
                    attempt=attempt,
                    decision=route_decision,
                    request_type=classification.request_type.value,
                    decided_at=decision_at,
                    attempt_started_at=attempt_started_at,
                    attempt_completed_at=attempt_completed_at,
                    outcome="failure",
                    latency_ms=elapsed_ms,
                    usage=None,
                    actual_cost_usd=None,
                    failure_category="client_cancelled",
                    http_status=None,
                )
            )
            await finish(
                _error_response(499, "Client cancelled the request.", "client_cancelled"),
                deployment=route_decision.deployment,
                tokens=(None, None, None),
                failure_category="client_cancelled",
                actual_cost=None,
            )
            raise
        except Exception:
            # Preserve existing exception propagation (and therefore fallback
            # behavior) while making the executed attempt temporally auditable.
            attempt_completed_at = datetime.now(UTC)
            elapsed_ms = (time.perf_counter() - started) * 1000
            provider_usage_unknown = budget_reserved or provider_usage_unknown
            routing_decisions.append(
                _routing_attempt_event(
                    request_id=request_id,
                    attempt=attempt,
                    decision=route_decision,
                    request_type=classification.request_type.value,
                    decided_at=decision_at,
                    attempt_started_at=attempt_started_at,
                    attempt_completed_at=attempt_completed_at,
                    outcome="failure",
                    latency_ms=elapsed_ms,
                    usage=None,
                    actual_cost_usd=None,
                    failure_category="provider_exception",
                    http_status=None,
                )
            )
            await finish(
                _error_response(
                    500,
                    "Provider execution raised an unexpected exception.",
                    "provider_exception",
                ),
                deployment=route_decision.deployment,
                tokens=(None, None, None)
                if provider_usage_unknown
                else _sum_actual_tokens(actual_usage_parts),
                actual_cost=(
                    _prov := _cost_provenance(state, cost_usage_parts, provider_usage_unknown)
                ).cost_usd,
                cost_fields=_cost_fields(state, _prov),
                release_budget=not attempted,
                failure_category="provider_exception",
            )
            raise

        if stream_requested and stream_session is not None and stream_iterator is not None:
            assert first_frame is not None

            async def stream_body(
                first_event: bytes = first_frame,
                events: AsyncIterator[bytes] = stream_iterator,
                upstream: LiteLLMStream = stream_session,
                attempt_started: float = started,
                attempt_started_at: datetime = attempt_started_at,
                decision: Any = route_decision,
                attempt_number: int = attempt,
                decision_time: datetime = decision_at,
            ) -> AsyncIterator[bytes]:
                nonlocal provider_usage_unknown
                streamed_usage: dict[str, Any] | None = None
                completed = False
                stream_error: str | None = None
                client_cancelled = False
                deadline_expired = False
                try:
                    frame = first_event
                    while True:
                        usage_event = _sse_usage(frame)
                        if usage_event is not None:
                            streamed_usage = usage_event
                        is_done = "[DONE]" in _sse_data(frame)
                        yield frame
                        if is_done:
                            completed = True
                            break
                        try:
                            frame = await anext(events)
                        except StopAsyncIteration:
                            break
                except asyncio.CancelledError:
                    # Same ambiguity as the attempt handler: the middleware
                    # deadline arrives as cancellation too. Compare against
                    # the published instant; a genuine disconnect keeps the
                    # client_cancelled outcome and health stays untouched.
                    if _deadline_expired(request):
                        deadline_expired = True
                        stream_error = "Request deadline exceeded during streaming."
                    else:
                        client_cancelled = True
                        stream_error = "Client disconnected during provider streaming."
                except Exception:
                    stream_error = "Provider stream terminated unexpectedly."
                    error_event = json.dumps(
                        {"error": {"message": stream_error, "type": "upstream_error"}},
                        separators=(",", ":"),
                    )
                    yield f"data: {error_event}\n\n".encode()
                    yield b"data: [DONE]\n\n"
                finally:
                    try:
                        await upstream.aclose()
                    except asyncio.CancelledError:
                        if not completed:
                            client_cancelled = True
                            stream_error = "Client disconnected during provider stream cleanup."
                    except Exception:
                        if not completed and stream_error is None:
                            stream_error = "Provider stream cleanup failed before completion."

                attempt_completed_at = datetime.now(UTC)
                elapsed_ms = (time.perf_counter() - attempt_started) * 1000
                if completed:
                    state.health.mark_success(decision.deployment)
                    state.metrics.record_success()
                    if streamed_usage is not None:
                        _record_usage(state, decision.deployment, streamed_usage)
                    usage = _actual_tokens(streamed_usage) if streamed_usage else None
                    if usage is not None:
                        actual_usage_parts.append(usage)
                        cost_usage_parts.append((decision.deployment, usage))
                    _cache_part = (
                        _cache_usage(streamed_usage) if streamed_usage else None
                    )
                    if _cache_part is not None:
                        cache_usage_parts.append(_cache_part)
                    if usage is None or usage[2] is None:
                        # Missing/underivable usage makes the request unknown
                        # for settlement (B5), matching the non-streaming path.
                        provider_usage_unknown = True
                    actual_cost = _actual_cost(
                        state,
                        [(decision.deployment, usage)] if usage else [],
                        usage is None or usage[2] is None,
                    )
                    outcome = "success"
                    category = None
                else:
                    provider_usage_unknown = budget_reserved or provider_usage_unknown
                    category = (
                        "client_cancelled"
                        if client_cancelled
                        else "deadline_exceeded"
                        if deadline_expired
                        else "stream_interrupted"
                    )
                    if not client_cancelled and not deadline_expired:
                        state.health.mark_failure(
                            decision.deployment,
                            failure_class="stream_interrupted",
                        )
                        state.metrics.record_failure()
                    state.errors.record(
                        category,
                        decision.deployment,
                        stream_error or "Provider stream ended without [DONE].",
                    )
                    usage = _actual_tokens(streamed_usage) if streamed_usage else None
                    actual_cost = _actual_cost(
                        state,
                        [(decision.deployment, usage)] if usage else [],
                        usage is None or usage[2] is None,
                    )
                    outcome = "failure"

                if completed:
                    state.latency.record(decision.deployment, elapsed_ms)
                routing_decisions.append(
                    _routing_attempt_event(
                        request_id=request_id,
                        attempt=attempt_number,
                        decision=decision,
                        request_type=classification.request_type.value,
                        decided_at=decision_time,
                        attempt_started_at=attempt_started_at,
                        attempt_completed_at=attempt_completed_at,
                        outcome=outcome,
                        latency_ms=elapsed_ms,
                        usage=usage,
                        actual_cost_usd=actual_cost,
                        failure_category=category,
                        http_status=None
                        if client_cancelled or deadline_expired
                        else 200
                        if completed
                        else 502,
                    )
                )
                finalize_status = (
                    499
                    if client_cancelled
                    else 503
                    if deadline_expired
                    else 200
                    if completed
                    else 502
                )
                await finish(
                    JSONResponse(status_code=finalize_status, content={}),
                    deployment=decision.deployment,
                    tokens=(None, None, None)
                    if provider_usage_unknown
                    else (usage or _sum_actual_tokens(actual_usage_parts)),
                    failure_category=category,
                    actual_cost=(
                        _prov := _cost_provenance(state, cost_usage_parts, provider_usage_unknown)
                    ).cost_usd,
                    cost_fields=_cost_fields(state, _prov),
                    release_budget=not attempted,
                )
                if client_cancelled:
                    raise asyncio.CancelledError

            stream_response = StreamingResponse(
                stream_body(),
                status_code=200,
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "X-Accel-Buffering": "no",
                    "X-SabiRoute-Deployment": route_decision.deployment,
                    "X-SabiRoute-Policy": policy.name,
                    "X-SabiRoute-Attempt": str(attempt),
                    "X-SabiRoute-Request-ID": request_id,
                    **({STREAM_HEADER: "buffered"} if tool_allowlist is not None else {}),
                    **({"X-Sabiroute-Tool-Policy-Error": policy_error} if policy_error else {}),
                    # FS-006 phase 35 (step 8): same rule as the buffered
                    # path — ids only, and no header at all for a dropped
                    # block.
                    **(
                        {INJECTION_HEADER: ",".join(memory_outcome.included_ids)}
                        if memory_outcome is not None
                        and memory_outcome.injected
                        and not memory_dropped
                        else {}
                    ),
                },
            )
            if tool_allowlist is not None:
                stream_response.body_iterator = filter_stream_frames(
                    cast("AsyncIterator[bytes]", stream_response.body_iterator),
                    allowlist=tool_allowlist,
                    audit=state.tool_audit,
                    project_id=identity.project_id,
                    request_id=request_id,
                )
            return stream_response

        attempt_completed_at = datetime.now(UTC)
        elapsed_ms = (time.perf_counter() - started) * 1000
        state.health.mark_success(route_decision.deployment)
        state.metrics.record_success()
        state.latency.record(route_decision.deployment, elapsed_ms)
        _record_usage(state, route_decision.deployment, body)
        success_usage = _actual_tokens(body)
        if success_usage is not None:
            actual_usage_parts.append(success_usage)
            cost_usage_parts.append((route_decision.deployment, success_usage))
        _cache_part = _cache_usage(body)
        if _cache_part is not None:
            cache_usage_parts.append(_cache_part)
        if success_usage is None or success_usage[2] is None:
            # A missing usage object, or a total that cannot be derived from
            # prompt+completion, makes the whole logical request unknown for
            # settlement (B5): both governors must hold the original estimate.
            provider_usage_unknown = True
        success_cost = _actual_cost(
            state,
            [(route_decision.deployment, success_usage)] if success_usage else [],
            success_usage is None or success_usage[2] is None,
        )
        routing_decisions.append(
            _routing_attempt_event(
                request_id=request_id,
                attempt=attempt,
                decision=route_decision,
                request_type=classification.request_type.value,
                decided_at=decision_at,
                attempt_started_at=attempt_started_at,
                attempt_completed_at=attempt_completed_at,
                outcome="success",
                latency_ms=elapsed_ms,
                usage=success_usage,
                actual_cost_usd=success_cost,
                failure_category=None,
                http_status=200,
            )
        )

        success_headers = {
            "X-SabiRoute-Deployment": route_decision.deployment,
            "X-SabiRoute-Policy": policy.name,
            "X-SabiRoute-Attempt": str(attempt),
        }
        if memory_outcome is not None and memory_outcome.injected and not memory_dropped:
            # ADR-001 rule 11 / D14: the response header lists the injected
            # ids only. A dropped block yields no header at all — the header
            # and the usage record describe what reached the provider, not
            # what was assembled.
            success_headers[INJECTION_HEADER] = ",".join(memory_outcome.included_ids)
        # TBR-12: store only a successful, cacheable response. A failure never
        # reaches this point, so a failed upstream response is never stored.
        if idem_claim and isinstance(body, dict):
            idem_store = state.idempotency
            if getattr(idem_store, "durable", False):
                if idem_store is None:
                    return await finish(
                        _error_response(
                            503,
                            "The provider result could not be durably completed.",
                            "idempotency_completion_unavailable",
                        ),
                        deployment=route_decision.deployment,
                    )
                completed = idem_store.complete(
                    idem_claim["operation_id"],
                    idem_claim["owner"],
                    idem_claim["lease_id"],
                    int(idem_claim["generation"]),
                    body=body,
                    deployment=route_decision.deployment,
                )
                if not completed:
                    return await finish(
                        _error_response(
                            503,
                            "The provider result could not be durably completed.",
                            "idempotency_completion_unavailable",
                        ),
                        deployment=route_decision.deployment,
                        actual_cost=(
                            _prov := _cost_provenance(
                                state,
                                cost_usage_parts,
                                provider_usage_unknown,
                            )
                        ).cost_usd,
                        cost_fields=_cost_fields(state, _prov),
                    )
            else:
                if idem_store is not None:
                    idem_store.complete(
                        idem_claim["project_id"],
                        idem_claim["key_id"],
                        idem_claim["key"],
                        body=body,
                        deployment=route_decision.deployment,
                    )
        if state.response_cache is not None:
            if cache_key_value is not None and isinstance(body, dict):
                state.response_cache.put(
                    cache_key_value, body, route_decision.deployment, request_id=request_id
                )
                success_headers[CACHE_HEADER] = "miss"
                # P-2 slice 2: index the same response for similarity lookup.
                # The vector was computed for the lookup; a request that
                # bypassed the exact layer has none and is never indexed.
                semantic = getattr(state, "semantic_cache", None)
                if semantic is not None and semantic_vector is not None:
                    semantic.put(
                        tenant_id=identity.project_id,
                        project_id=identity.project_id,
                        key_digest=cache_key_value,
                        vector=semantic_vector,
                        body=body,
                        deployment=route_decision.deployment,
                        request_id=request_id,
                    )
            else:
                success_headers[CACHE_HEADER] = "bypass"
        # TBR-16: store inline media from a response that already succeeded.
        # Off unless the config enables it, so an unconfigured gateway never
        # reaches this branch and the request path is unchanged.
        if state.media_cache is not None:
            success_headers[MEDIA_CACHE_HEADER] = _store_media(state.media_cache, identity, body)
        if isinstance(body, dict) and tool_allowlist is not None:
            body, tool_decisions = apply_to_body(body, tool_allowlist)
            state.tool_audit.record(
                project_id=identity.project_id,
                request_id=request_id,
                decisions=tool_decisions,
            )
            success_headers.update(decision_headers(tool_decisions))
        if policy_error:
            success_headers["X-Sabiroute-Tool-Policy-Error"] = policy_error
        if sabi_user_id is not None:
            # Gateway attestation of the accepted identity, for the calling
            # backend only. Never set from client input (see provenance
            # check above) and never forwarded anywhere downstream.
            success_headers["X-SabiRoute-User"] = sabi_user_id
        # TBR-13: store the exchange only when the caller opted in with the
        # header AND the config enables storage. Both gates are required
        # (D-13-B); with either absent nothing is written. The store redacts
        # every turn before it is kept (D-13-C).
        _store_conversation_turn(
            state,
            request=request,
            identity=identity,
            payload=payload,
            body=body,
        )
        response = JSONResponse(
            status_code=200,
            content=body,
            headers=success_headers,
        )
        durable = await finish(
            response,
            deployment=route_decision.deployment,
            tokens=(None, None, None)
            if provider_usage_unknown
            else _sum_actual_tokens(actual_usage_parts),
            actual_cost=(
                _prov := _cost_provenance(state, cost_usage_parts, provider_usage_unknown)
            ).cost_usd,
            cost_fields=_cost_fields(state, _prov),
            release_budget=not attempted,
        )
        return durable

    # FS-010 phase 41: local-model fallback, consulted only on total
    # exhaustion (spec §1). Never speculative, never parallel with a cloud
    # attempt, and never a retry of one failed provider while others remain.
    # The gate decides; this block only performs the call and builds the
    # three visibility surfaces spec §4 requires.
    # Only a request that actually exhausted its route may fall back. A
    # deadline that expired before the first attempt is not exhaustion, and
    # ``provider_messages`` is not bound in that case.
    fallback_plan = (
        plan_fallback(
            state.config.local_fallback,
            state.registry,
            RequestRequirements(
                # ``tools`` and ``response_format`` ride through the model's
                # ``extra="allow"`` passthrough, so they are read defensively.
                tools=bool(getattr(payload, "tools", None)),
                vision=_has_image_content(provider_messages),
                streaming=stream_requested,
                json_mode=getattr(payload, "response_format", None) is not None,
                estimated_prompt_tokens=_estimate_prompt_tokens(provider_messages),
            ),
        )
        if attempted and not (idem_claim and idem_claim.get("durable") == "true")
        else None
    )
    if fallback_plan is not None and fallback_plan.attempted and stream_requested:
        # R-DB-03 / QA-05. The streaming path used to refuse here, so a
        # client that asked for ``stream: true`` got the cloud error even
        # when a healthy local model was configured to serve it. The local
        # call is opened as SSE below; the client raises before returning on
        # an HTTP error, so a local model that is down still yields the
        # original cloud error rather than a half-streamed answer.
        fallback_messages = provider_messages
        fallback_extras = dict(extras)
        if fallback_plan.degraded:
            fallback_messages, fallback_extras = strip_unsupported_features(
                provider_messages, extras, fallback_plan.stripped
            )
        try:
            fallback_stream = await execute_fallback_stream(
                state.client,
                fallback_plan,
                fallback_messages,
                temperature=temperature,
                max_tokens=attempt_max_tokens,
                extras=fallback_extras,
            )
        except EngineError as exc:
            # Spec §6: the original cloud error wins. The local error is
            # diagnostic detail, recorded but never the headline.
            state.errors.record(
                "local_fallback_failed",
                fallback_plan.provider or "local",
                f"Local fallback stream failed: {exc}",
            )
            logger.warning(
                "local_fallback_stream_failed provider=%s error=%s",
                fallback_plan.provider,
                exc,
            )
        else:
            return await _serve_fallback_stream(
                state=state,
                request=request,
                fallback_plan=fallback_plan,
                fallback_stream=fallback_stream,
                request_id=request_id,
                attempted=attempted,
                finish=finish,
            )
    elif fallback_plan is not None and fallback_plan.attempted:
        fallback_messages = provider_messages
        fallback_extras = dict(extras)
        if fallback_plan.degraded:
            fallback_messages, fallback_extras = strip_unsupported_features(
                provider_messages, extras, fallback_plan.stripped
            )
        try:
            fallback_body = await execute_fallback(
                state.client,
                fallback_plan,
                fallback_messages,
                temperature=temperature,
                max_tokens=attempt_max_tokens,
                extras=fallback_extras,
            )
        except EngineError as exc:
            # Spec §6: the original cloud error wins. The local error is
            # diagnostic detail, recorded but never the headline.
            state.errors.record(
                "local_fallback_failed",
                fallback_plan.provider or "local",
                redact_secrets(exc),
            )
        else:
            fallback_body = apply_fallback_to_body(fallback_body, fallback_plan)
            served_headers = fallback_headers(fallback_plan)
            served_headers["X-SabiRoute-Deployment"] = fallback_plan.provider or ""
            served_headers["X-SabiRoute-Policy"] = policy.name
            # Spec §7: a local call is a real zero with its own source, never
            # a free cloud call.
            local_provenance = CostProvenance(
                cost_usd=Decimal("0"),
                cost_source=COST_SOURCE_LOCAL,
            )
            return await finish(
                JSONResponse(
                    status_code=200,
                    content=fallback_body,
                    headers=served_headers,
                ),
                deployment=fallback_plan.provider,
                tokens=(None, None, None),
                actual_cost=local_provenance.cost_usd,
                cost_fields=_cost_fields(state, local_provenance),
                release_budget=not attempted,
            )

    if last_error_category == "deadline_exceeded":
        return await finish(
            _error_response(
                503,
                "The request exceeded its processing deadline.",
                "deadline_exceeded",
                policy=policy.name,
                attempts=attempted,
            ),
            deployment=last_deployment,
            tokens=(None, None, None)
            if provider_usage_unknown
            else _sum_actual_tokens(actual_usage_parts),
            actual_cost=(
                _prov := _cost_provenance(state, cost_usage_parts, provider_usage_unknown)
            ).cost_usd,
            cost_fields=_cost_fields(state, _prov),
            release_budget=not attempted,
            failure_category="deadline_exceeded",
        )
    # FS-013 phase 44: the queue is the last resort, consulted only here --
    # after every route and the local fallback have failed (D-1). A receipt
    # replaces the error only when the entry was actually stored; every
    # refusal leaves the original 502 untouched and names its reason (D-7).
    # F44-5: "every route failed" means at least one route was attempted.
    # A request no route could even start (no capable or healthy deployment)
    # is a configuration or health fact, not an outage to defer, so it is
    # never queued and its 503 stands unchanged.
    queue_refusal: str | None = None
    if not attempted and provider_no_candidate is not None:
        # S2 (P-S2-08): every candidate was excluded by the key's declared
        # provider allowlist before health or selection. Answer the existing
        # no-candidate typed error; never fabricate a fallback or queue it.
        return await finish(
            _error_response(
                503,
                "No eligible deployment is allowed for this API key's providers.",
                "no_capable_deployment",
                allowed_providers=list(provider_no_candidate),
            ),
            deployment=last_deployment,
            tokens=(None, None, None),
            actual_cost=Decimal("0"),
            cost_fields=_cost_fields(
                state,
                CostProvenance(cost_usd=Decimal("0"), cost_source=COST_SOURCE_LOCAL),
            ),
            release_budget=not attempted,
            failure_category="no_capable_deployment",
        )
    if attempted:
        receipt, queue_refusal = _queue_exhausted_request(
            state=state,
            request=request,
            payload=payload,
            identity=identity,
            stream_requested=stream_requested,
            extras=extras,
            durable_idempotent=bool(
                idem_claim and idem_claim.get("durable") == "true"
            ),
        )
        if receipt is not None:
            return await finish(
                JSONResponse(
                    status_code=202,
                    content=receipt.body(),
                    headers={"x-sabiroute-queued": "true"},
                ),
                deployment=last_deployment,
                tokens=(None, None, None),
                actual_cost=Decimal("0"),
                cost_fields=_cost_fields(
                    state,
                    CostProvenance(cost_usd=Decimal("0"), cost_source=COST_SOURCE_LOCAL),
                ),
                release_budget=not attempted,
                failure_category="queued",
            )

    return await finish(
        _error_response(
            502,
            "All routing attempts failed.",
            "sabiroute_upstream_error",
            policy=policy.name,
            attempts=attempted,
            failure_category=last_error_category or "upstream_error",
            **({"queue_refusal": queue_refusal} if queue_refusal else {}),
        ),
        deployment=last_deployment,
        tokens=(None, None, None)
        if provider_usage_unknown
        else _sum_actual_tokens(actual_usage_parts),
        actual_cost=(
            _prov := _cost_provenance(state, cost_usage_parts, provider_usage_unknown)
        ).cost_usd,
        cost_fields=_cost_fields(state, _prov),
        release_budget=not attempted,
        failure_category=last_error_category or "upstream_error",
    )


def _persist_decision_record(
    store: Any,
    request_id: str,
    classification: Any,
    routing_decisions: list[dict[str, Any]],
) -> bool:
    """Write the normalized decision record for this logical request.

    FS-002 Part 2. Called once per request, after the attempt list is final.

    Fail-soft by contract: the spec states that a debugging surface must not be
    able to fail the traffic it observes. Any failure here is swallowed, and the
    JSON column on the usage row still carries the same facts, so the record is
    degraded rather than lost. A store with no engine (the in-memory test
    double) is a normal absence, not an error, and returns silently.
    """
    engine = getattr(store, "_engine", None)
    if engine is None or not routing_decisions:
        return True
    # Imported here rather than at module scope: sabiroute.decisions pulls in
    # security.store, and importing that during completions' own module load
    # perturbs the exception identity other tests rely on.
    from ..decisions import (
        DecisionRecord,
        events_from_attempts,
        redacted_candidates,
        write_decision,
    )

    last = routing_decisions[-1]
    first = routing_decisions[0]
    explanation = first.get("capability_excluded_deployments") or {}
    record = DecisionRecord(
        logical_request_id=request_id,
        request_type=first.get("request_type"),
        policy_id=first.get("policy_id"),
        policy_version=first.get("policy_version"),
        scoring_policy_version=first.get("scoring_policy_version"),
        classifier_source=getattr(classification, "source", None),
        requirements=tuple(first.get("required_capabilities") or ()),
        candidates=redacted_candidates(
            explanation,
            eligible=first.get("capability_eligible_deployments"),
            unhealthy=first.get("unhealthy_deployments"),
        ),
        selected_deployment=last.get("deployment"),
        selection_reason=last.get("selection_reason"),
        events=events_from_attempts(routing_decisions),
    )
    return write_decision(engine, record)


#: Labels for a path that computed no cost at all. Never used on a settled
#: request: a real cost without labels raises below rather than defaulting.
_NO_COST_FIELDS: dict[str, Any] = {
    "cost_source": COST_SOURCE_UNKNOWN,
    "currency": None,
    "price_version": None,
}


async def _serve_fallback_stream(
    *,
    state: Any,
    request: Any,
    fallback_plan: Any,
    fallback_stream: Any,
    request_id: str,
    attempted: list[str],
    finish: Any,
) -> Response:
    """Stream a served local fallback (R-DB-03 / QA-05).

    The non-streaming fallback path returns a JSON body through ``finish``.
    A stream cannot: the client asked for SSE, so the local answer is
    relayed frame by frame and the fallback headers say which provider
    served it. The stream is closed on every exit path, including a client
    disconnect, so a cancelled request does not leak the upstream socket.
    """

    async def relay() -> AsyncIterator[bytes]:
        try:
            async for frame in fallback_stream.events():
                yield frame
        finally:
            try:
                await fallback_stream.aclose()
            except Exception:  # pragma: no cover - cleanup must not mask the stream
                pass

    headers = {
        "X-Request-ID": request_id,
        **fallback_headers(fallback_plan),
    }
    state.metrics.record_request(fallback_plan.provider or "local")
    response: Response = StreamingResponse(
        relay(),
        media_type="text/event-stream",
        headers=headers,
    )
    return response


def _routing_attempt_event(
    *,
    request_id: str,
    attempt: int,
    decision: Any,
    request_type: str,
    decided_at: datetime,
    attempt_started_at: datetime,
    attempt_completed_at: datetime,
    outcome: str,
    latency_ms: float,
    usage: tuple[int | None, int | None, int | None] | None,
    actual_cost_usd: Decimal | None,
    failure_category: str | None,
    http_status: int | None,
) -> dict[str, Any]:
    explanation = decision.explanation
    scores = (
        [
            {
                "deployment": item.deployment,
                "score": item.score,
                "success_rate": item.success_rate,
                "reliability_samples": item.reliability_samples,
                "average_latency_ms": item.average_latency_ms,
                "latency_normalized": item.latency_normalized,
                "latency_samples": item.latency_samples,
            }
            for item in explanation.candidate_scores
        ]
        if explanation is not None
        else []
    )
    return {
        "request_id": request_id,
        "logical_request_id": request_id,
        "request_type": request_type,
        "candidate_deployments": list(explanation.candidate_deployments)
        if explanation is not None
        else [],
        "capability_eligible_deployments": list(explanation.capability_eligible_deployments)
        if explanation is not None
        else [],
        "eligible_deployments": list(explanation.eligible_deployments)
        if explanation is not None
        else [],
        "capability_excluded_deployments": {
            name: list(reasons)
            for name, reasons in explanation.capability_excluded_deployments.items()
        }
        if explanation is not None
        else {},
        "unhealthy_deployments": list(explanation.unhealthy_deployments)
        if explanation is not None
        else [],
        "scoring_policy_version": explanation.scoring_policy_version
        if explanation is not None
        else "unknown",
        "routing_policy_id": decision.reason.removeprefix("policy:"),
        "scoring_weights": explanation.scoring_weights if explanation is not None else {},
        "scoring_fallback_reason": explanation.scoring_fallback_reason
        if explanation is not None
        else "missing_explanation",
        "candidate_scores": scores,
        "ranked_candidates": list(explanation.ranked_candidates) if explanation is not None else [],
        "selected_deployment": decision.deployment,
        "selection_reason": explanation.selection_reason
        if explanation is not None
        else decision.reason,
        "decision_timestamp": decided_at.isoformat(),
        "attempt_schema_version": "1.1",
        "attempt_started_at": attempt_started_at.isoformat(),
        "attempt_completed_at": attempt_completed_at.isoformat(),
        "outcome_recorded_at": datetime.now(UTC).isoformat(),
        "fallback_attempt": attempt,
        "outcome": outcome,
        "http_status": http_status,
        "failure_category": failure_category,
        "latency_ms": latency_ms,
        "usage": {
            "prompt_tokens": usage[0],
            "completion_tokens": usage[1],
            "total_tokens": usage[2],
        }
        if usage is not None
        else None,
        "actual_cost_usd": str(actual_cost_usd) if actual_cost_usd is not None else None,
    }


def _queue_exhausted_request(
    *,
    state: GatewayState,
    request: Request,
    payload: Any,
    identity: Any,
    stream_requested: bool,
    extras: dict[str, Any],
    durable_idempotent: bool = False,
) -> tuple[Any, str | None]:
    """FS-013: offer an exhausted request to the offline queue.

    Returns ``(receipt, None)`` when the entry was stored, ``(None, code)``
    when it was refused, and ``(None, None)`` when the queue is off. Never
    raises: a queue failure must not replace the caller's original error.

    The stored body is the request as the provider would have received it:
    the model, the messages, and every passthrough field (``tools``,
    ``tool_choice``, ``response_format``, sampling parameters) that survived
    the SabiRoute-owned pops. A replay that dropped those would not be the
    request that was stored (F44-1).
    """
    settings = getattr(state.config, "queue", None)
    if settings is None or not getattr(settings, "enabled", False):
        return None, None
    if durable_idempotent:
        return None, "durable_idempotent_not_queueable"
    try:
        from ..queue.enqueue import maybe_queue

        body = payload.model_dump(mode="json", exclude_none=True)
        body.update(extras)
        return maybe_queue(
            settings=settings,
            headers=request.headers,
            body=body,
            identity=_queue_client_identity(identity),
            has_tool_calls=bool(getattr(payload, "tools", None)),
            stream=stream_requested,
            authority_store=getattr(state, "idempotency", None),
            authority_identity={
                "organisation_id": getattr(identity, "organisation_id", None) or "",
                "workspace_id": getattr(identity, "workspace_id", None) or "",
                "lineage_id": getattr(identity, "lineage_id", None) or "",
                "key_id": getattr(identity, "key_id", None) or "",
            },
        )
    except Exception as exc:  # noqa: BLE001 - the original error must survive
        logger.warning("offline_queue_unavailable error=%s", type(exc).__name__)
        return None, "storage_unavailable"


def _queue_client_identity(identity: Any) -> str:
    """A stable, non-empty client identity for the queue's scope hash (F44-6).

    ``project_id`` is the natural scope, but it is optional on an API key. An
    empty one would put every such client into a single scope, so the key id
    is the fallback: it is per-credential, stable, and never empty on an
    authenticated request.
    """
    for field in ("project_id", "key_id", "lineage_id"):
        value = getattr(identity, field, None)
        if value:
            return str(value)
    return "unscoped"
