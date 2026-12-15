"""PL12-T5: gateway-side ``Idempotency-Key`` dedupe for chat completions.

Exactly one provider execution per (tenant, key) within the retention
window: a duplicate request carrying the same key and the same payload
fingerprint replays the stored successful response instead of executing
again. The same key with a *different* payload is a conflict (409), the
Stripe-style rule the SDK retry contract depends on.

Bounded and expirable: at most ``max_entries`` completed records and a
``ttl_seconds`` lifetime, both from the store defaults. In-memory only —
a restart forgets records, which degrades to ordinary re-execution,
never to a wrong replay. Keys are scoped by ``(project_id, key_id)`` so
one tenant can never replay another tenant's response, and the key
value itself is never logged or stored in plaintext beyond the dict
key of this process-local store.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

#: Retention window for a completed record. Long enough to cover client
#: retries after a lost response, short enough to bound memory.
DEFAULT_TTL_SECONDS = 600.0
#: Hard cap on completed records; oldest evicted first.
DEFAULT_MAX_ENTRIES = 1024
#: Header name (case-insensitive per HTTP).
IDEMPOTENCY_HEADER = "idempotency-key"


def payload_fingerprint(payload: Any) -> str:
    """Stable digest of a request payload for mismatch detection.

    Canonical JSON (sorted keys) over the parsed payload; falls back to
    ``repr`` for non-serializable shapes so fingerprinting never raises
    into the request path.
    """
    try:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        canonical = repr(payload)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class _Entry:
    fingerprint: str
    state: str  # "in_flight" | "complete"
    body: dict[str, Any] | None = None
    deployment: str | None = None
    stored_at: float = 0.0


@dataclass
class IdempotencyStore:
    """Claim/store/replay for (tenant, key) pairs. Thread-safe."""

    ttl_seconds: float = DEFAULT_TTL_SECONDS
    max_entries: int = DEFAULT_MAX_ENTRIES
    _clock: Any = field(default=time.monotonic, repr=False)
    _entries: OrderedDict[tuple[str, str, str], _Entry] = field(default_factory=OrderedDict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @staticmethod
    def _scope(project_id: str, key_id: str, key: str) -> tuple[str, str, str]:
        return (project_id, key_id, key)

    def _purge_expired(self) -> None:
        now = self._clock()
        expired = [
            scope
            for scope, entry in self._entries.items()
            if entry.state == "complete" and now - entry.stored_at > self.ttl_seconds
        ]
        for scope in expired:
            del self._entries[scope]

    def claim(
        self, project_id: str, key_id: str, key: str, fingerprint: str
    ) -> tuple[str, _Entry | None]:
        """Reserve ``key`` for execution, or report the existing state.

        Returns ``("claimed", entry)`` when the caller now owns execution,
        ``("replay", entry)`` for a completed record with a matching
        fingerprint, ``("conflict", entry)`` for a fingerprint mismatch,
        and ``("in_flight", entry)`` when another request owns the key.
        """
        scope = self._scope(project_id, key_id, key)
        with self._lock:
            self._purge_expired()
            existing = self._entries.get(scope)
            if existing is None:
                entry = _Entry(fingerprint=fingerprint, state="in_flight")
                self._entries[scope] = entry
                return "claimed", entry
            if existing.fingerprint != fingerprint:
                return "conflict", existing
            if existing.state == "complete":
                self._entries.move_to_end(scope)
                return "replay", existing
            return "in_flight", existing

    def complete(
        self,
        project_id: str,
        key_id: str,
        key: str,
        *,
        body: dict[str, Any],
        deployment: str,
    ) -> None:
        """Mark a claimed key complete with its successful response."""
        scope = self._scope(project_id, key_id, key)
        with self._lock:
            entry = self._entries.get(scope)
            if entry is None or entry.state != "in_flight":
                return
            entry.state = "complete"
            entry.body = body
            entry.deployment = deployment
            entry.stored_at = self._clock()
            self._entries.move_to_end(scope)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)

    def release(self, project_id: str, key_id: str, key: str) -> None:
        """Drop an in-flight claim whose execution did not succeed.

        Only the in-flight marker is removed; a completed record (the
        claim owner's own store racing a release) is kept.
        """
        scope = self._scope(project_id, key_id, key)
        with self._lock:
            entry = self._entries.get(scope)
            if entry is not None and entry.state == "in_flight":
                del self._entries[scope]

    def get(self, project_id: str, key_id: str, key: str) -> _Entry | None:
        scope = self._scope(project_id, key_id, key)
        with self._lock:
            entry = self._entries.get(scope)
            if entry is not None and entry.state == "complete":
                return entry
            return None

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
