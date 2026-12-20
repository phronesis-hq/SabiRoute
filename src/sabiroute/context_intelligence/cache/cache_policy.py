"""TE-2 cache alignment policy: config, alignment pass, drift registry, guard.

Consumers (stated for the change record):

- ``api/completions.py`` (~line 2540 seam) calls ``align`` once per logical
  request, before ``run_transform``, with provider, tools schema, key id and
  route name.
- ``request_transform/pipeline.py`` calls ``guard_prefix_immutability``
  after ``compress`` (inside the fail-to-original boundary).
- ``request_transform/compression.py`` ``protected_indices`` uses
  ``prefix.protected_prefix_end`` as the shared last-breakpoint authority.
- ``context_intelligence/api/routes.py`` serves config + recent drift
  records on ``GET /internal/context/cache-alignment``.
- ``config/models.py`` root ``SabiRouteConfig`` carries ``cache_alignment``.

No existing file serves this purpose (the package did not exist). Schemas
read: chat ``messages`` (list of dicts with ``role``/``content`` and optional
``cache_control``) and the request's ``tools`` array. Schema written:
``cache_control: {"type": "ephemeral"}`` metadata and drift records
``{key, route, reasons, digest, previous_digest}``.

Verbatim instruction (SCIE WAVE A build plan, phase 66): "TE-2 ``cache/cache_policy.py``
+ ``prefix.py``: (1) stable prefix ordering system→tools→static context→conversation
canonicalised; (2) breakpoint placement ``cache_control`` at end of each stable
block, never inside volatile; (3) prefix immutability guard: expose
``protected_prefix_end(messages) -> int`` used by pipeline and R6.4; (4) drift
detection: computed prefix digest per (key, route), change ⇒ record
``cache_prefix_drift`` with reason (tool schema changed / system prompt changed /
ordering changed); config block ``cache_alignment`` (enabled, order, breakpoints,
min_prefix_tokens, drift_detection)". Alignment never changes content, only order
and breakpoint metadata; unsafe shapes pass through untouched ``aligned: false``
with a reason; idempotent.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .prefix import (
    CANONICAL_ORDER,
    STABLE_ROLES,
    PrefixSnapshot,
    attach_breakpoint,
    canonicalize_order_with_map,
    content_is_multimodal,
    has_cache_control,
    prefix_snapshot,
    protected_prefix_end,
    stable_block_ends,
    tool_breakpoint_count,
)
from .provider_profiles import CacheCapabilityProfile, profile_for

_logger = logging.getLogger(__name__)

_DRIFT_CAPACITY = 1024
_RECENT_DRIFT = 256


class CacheAlignmentConfig(BaseModel):
    """The ``cache_alignment`` config block (spec TE-2 sample).

    Off by default: while disabled the request path is byte-identical to a
    deployment without TE-2.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    order: list[str] = Field(default_factory=lambda: list(CANONICAL_ORDER))
    breakpoints: Literal["per_stable_block", "none"] = "per_stable_block"
    min_prefix_tokens: int = Field(default=1024, ge=1)
    drift_detection: bool = True

    @field_validator("order")
    @classmethod
    def _canonical_order(cls, value: list[str]) -> list[str]:
        if tuple(value) != CANONICAL_ORDER:
            raise ValueError(
                f"order must be the canonical prompt-cache order {list(CANONICAL_ORDER)}"
            )
        return value


class PrefixImmutabilityViolation(ValueError):
    """A transform tried to rewrite a message at/before the last breakpoint."""

    def __init__(self, indices: Iterable[int], last_breakpoint: int) -> None:
        self.indices = tuple(sorted(indices))
        self.last_breakpoint = last_breakpoint
        super().__init__(
            f"prefix immutability violated at indices {list(self.indices)} "
            f"(last breakpoint {last_breakpoint})"
        )


def guard_prefix_immutability(
    before: list[dict[str, Any]], after: list[dict[str, Any]]
) -> None:
    """Every message at/before the last ``cache_control`` must be unchanged.

    Raises ``PrefixImmutabilityViolation`` on the first protected prefix that
    differs or was removed. A list with no breakpoint has no protected prefix.
    """
    last = protected_prefix_end(before)
    if last < 0:
        return
    limit = min(last + 1, len(before))
    missing = [i for i in range(limit) if i >= len(after)]
    if missing:
        raise PrefixImmutabilityViolation(missing, last)
    changed = [i for i in range(limit) if before[i] != after[i]]
    if changed:
        raise PrefixImmutabilityViolation(changed, last)


@dataclass(frozen=True, slots=True)
class AlignmentResult:
    """Outcome of one alignment pass. ``messages`` is always a new list."""

    messages: list[dict[str, Any]]
    aligned: bool
    reason: str
    prefix_digest: str | None = None
    breakpoints: tuple[int, ...] = ()
    drift: tuple[str, ...] = ()


def _untouched(
    original: list[dict[str, Any]], reason: str
) -> AlignmentResult:
    return AlignmentResult(messages=list(original), aligned=False, reason=reason)


@dataclass(frozen=True, slots=True)
class DriftRecord:
    key: str
    route: str | None
    reasons: tuple[str, ...]
    digest: str
    previous_digest: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "route": self.route,
            "reasons": list(self.reasons),
            "digest": self.digest,
            "previous_digest": self.previous_digest,
        }


def classify_drift(previous: PrefixSnapshot, current: PrefixSnapshot) -> tuple[str, ...]:
    """Name what changed between two prefix snapshots (deterministic order)."""
    reasons: list[str] = []
    if previous.tools_sha != current.tools_sha:
        reasons.append("tool_schema_changed")
    if previous.system_sha != current.system_sha:
        reasons.append("system_prompt_changed")
    if previous.context_sha != current.context_sha:
        reasons.append("context_changed")
    if previous.order_signature != current.order_signature:
        reasons.append("ordering_changed")
    if not reasons:
        reasons.append("prefix_content_changed")
    return tuple(reasons)


class DriftRegistry:
    """Bounded per-(key, route) prefix digest store with a recent-drift log.

    In-memory only (like the Phase 07 trackers): one process, reset on
    restart. A digest change is a *drift observation* — it is never treated
    as a cache miss and never as a cache hit; only provider usage is.
    """

    def __init__(self, capacity: int = _DRIFT_CAPACITY) -> None:
        self._capacity = capacity
        self._items: OrderedDict[str, PrefixSnapshot] = OrderedDict()
        self._recent: deque[DriftRecord] = deque(maxlen=_RECENT_DRIFT)
        self._lock = threading.Lock()

    def observe(
        self, *, key: str, route: str | None, snapshot: PrefixSnapshot
    ) -> DriftRecord | None:
        store_key = f"{key}|{route or '-'}"
        with self._lock:
            previous = self._items.get(store_key)
            self._items[store_key] = snapshot
            self._items.move_to_end(store_key)
            if len(self._items) > self._capacity:
                self._items.popitem(last=False)
            if previous is None or previous.digest == snapshot.digest:
                return None
            record = DriftRecord(
                key=key,
                route=route,
                reasons=classify_drift(previous, snapshot),
                digest=snapshot.digest,
                previous_digest=previous.digest,
            )
            self._recent.append(record)
            return record

    def recent(self, limit: int = 100) -> list[DriftRecord]:
        with self._lock:
            items = list(self._recent)
        return items[-limit:]

    def reset(self) -> None:
        with self._lock:
            self._items.clear()
            self._recent.clear()


DRIFT_REGISTRY = DriftRegistry()


def reset_drift_cache() -> None:
    """Test helper: clear the process-wide drift registry."""
    DRIFT_REGISTRY.reset()


def recent_drift(limit: int = 100) -> list[dict[str, Any]]:
    return [record.as_dict() for record in DRIFT_REGISTRY.recent(limit)]


def _measurable(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Text-only view for the conservative estimator (no metadata, no blocks)."""
    view: list[dict[str, Any]] = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            texts = [
                block["text"]
                for block in content
                if isinstance(block, dict) and isinstance(block.get("text"), str)
            ]
            if len(texts) != len(content):
                return messages  # non-text block: let the estimator fail closed
            copied = dict(message)
            copied["content"] = "\n".join(texts)
            view.append(copied)
        else:
            view.append(message)
    return view


def _prefix_tokens(messages: list[dict[str, Any]]) -> int:
    from ...security.budgets import estimate_input_tokens

    return int(estimate_input_tokens(_measurable(messages)))


def _message_breakpoint_budget(
    profile: CacheCapabilityProfile, tool_markers: int
) -> int | None:
    """How many message breakpoints may be added; None means unlimited."""
    if profile.max_breakpoints is None:
        return None
    return max(0, profile.max_breakpoints - tool_markers)


def align(
    messages: list[dict[str, Any]],
    *,
    config: CacheAlignmentConfig,
    provider: str | None = None,
    tools: Any = None,
    key: str | None = None,
    route: str | None = None,
    volatile_indices: frozenset[int] = frozenset(),
) -> AlignmentResult:
    """Align one request's messages for provider prompt caching (TE-2).

    ``volatile_indices`` are indices into ``messages`` as supplied; they are
    carried through any canonical reorder so a volatile message never gets a
    breakpoint (review-r1 HIGH on PR #286). Never raises for caller-shaped
    input: an unsafe or unknown shape is returned untouched as
    ``aligned=False`` with a stable reason. Content is never changed — only
    out-of-order stable messages are moved to the front and ``cache_control``
    metadata is attached at stable block ends within the provider's
    breakpoint budget (client tool-level markers count against it).
    """
    if not config.enabled:
        return _untouched(messages, "disabled")
    if not isinstance(messages, list) or not messages:
        return _untouched(messages, "empty_or_unknown_shape")
    if not all(isinstance(message, dict) for message in messages):
        return _untouched(messages, "unknown_shape")
    if any(content_is_multimodal(message) for message in messages):
        return _untouched(messages, "multimodal")
    if messages[0].get("role") == "assistant":
        return _untouched(messages, "assistant_first")

    profile = profile_for(provider)
    if profile.breakpoint_mode == "unknown":
        # Provider cache behaviour is not known: never guess breakpoints.
        return _untouched(messages, "unknown_provider")

    existing = [i for i, m in enumerate(messages) if has_cache_control(m)]
    ordered, reordered, order_map = canonicalize_order_with_map(messages)
    # Carry volatility across the reorder (new index -> original index).
    volatile_ordered = frozenset(
        new_index
        for new_index, original_index in enumerate(order_map)
        if original_index in volatile_indices
    )
    tool_markers = tool_breakpoint_count(tools)
    budget = _message_breakpoint_budget(profile, tool_markers)

    if existing:
        if reordered:
            # The client placed breakpoints in a non-canonical order:
            # their placement wins, nothing is moved or re-tagged.
            return _untouched(messages, "existing_cache_control")
        ends = stable_block_ends(ordered, volatile_ordered)
        selected = tuple(ends if budget is None else ends[:budget])
        if selected and tuple(existing) == selected:
            snapshot = prefix_snapshot(ordered, tools=tools)
            drift: tuple[str, ...] = ()
            if config.drift_detection and key is not None:
                record = DRIFT_REGISTRY.observe(key=key, route=route, snapshot=snapshot)
                if record is not None:
                    drift = record.reasons
                    _logger.warning(
                        "cache_prefix_drift key=%s route=%s reason=%s",
                        record.key,
                        record.route,
                        ",".join(record.reasons),
                    )
            return AlignmentResult(
                messages=list(ordered),
                aligned=True,
                reason="already_aligned",
                prefix_digest=snapshot.digest,
                breakpoints=selected,
                drift=drift,
            )
        return _untouched(messages, "existing_cache_control")

    if not any(m.get("role") in STABLE_ROLES for m in ordered):
        return _untouched(messages, "no_stable_prefix")
    ends = stable_block_ends(ordered, volatile_ordered)
    if not ends:
        return _untouched(messages, "no_stable_block")

    aligned_messages = list(ordered)
    breakpoints: tuple[int, ...] = ()
    budget_note: str | None = None
    if profile.supports_breakpoints and config.breakpoints == "per_stable_block":
        chosen: list[int] = ends if budget is None else ends[:budget]
        if chosen:
            threshold = max(
                config.min_prefix_tokens, profile.min_cacheable_prefix_tokens or 0
            )
            try:
                tokens = _prefix_tokens(ordered[: ends[-1] + 1])
            except Exception:
                return _untouched(messages, "unmeasurable_prefix")
            if tokens < threshold:
                return _untouched(messages, "prefix_below_min_tokens")
            for index in chosen:
                aligned_messages[index] = attach_breakpoint(aligned_messages[index])
            breakpoints = tuple(chosen)
        else:
            # Client tool-level breakpoints already use the provider budget.
            budget_note = "breakpoint_budget_exhausted"

    snapshot = prefix_snapshot(aligned_messages, tools=tools)
    drift = ()
    if config.drift_detection and key is not None:
        record = DRIFT_REGISTRY.observe(key=key, route=route, snapshot=snapshot)
        if record is not None:
            drift = record.reasons
            _logger.warning(
                "cache_prefix_drift key=%s route=%s reason=%s",
                record.key,
                record.route,
                ",".join(record.reasons),
            )
    if reordered:
        reason = "reordered"
    elif breakpoints:
        reason = "aligned"
    elif budget_note is not None:
        reason = budget_note
    else:
        reason = "automatic_prefix"
    return AlignmentResult(
        messages=aligned_messages,
        aligned=True,
        reason=reason,
        prefix_digest=snapshot.digest,
        breakpoints=breakpoints,
        drift=drift,
    )
