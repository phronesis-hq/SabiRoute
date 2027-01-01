"""The enqueue decision, kept out of the request handler (FS-013 §1, §2, §6).

The handler calls :func:`maybe_queue` once, on the exhaustion path, and gets
back either a receipt or ``None``. Everything that could go wrong -- a full
queue, a missing key, a storage failure -- comes back as ``None`` with the
reason recorded, so the caller returns its original error unchanged (D-7).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ..config.models import QueueSettings
from .eligibility import Eligibility, check_eligibility
from .store import (
    QueueError,
    QueueStore,
    client_scope,
    new_queue_id,
)

#: The header a client sets to opt a tool-call request into replay (D-4).
REPLAY_SAFE_HEADER = "x-sabiroute-replay-safe"
IDEMPOTENCY_HEADER = "idempotency-key"

QUEUED_REASON = "all_routes_unavailable"


@dataclass(frozen=True, slots=True)
class Receipt:
    """What the caller gets instead of an error: a promise, not an answer."""

    queue_id: str
    idempotency_key: str
    expires_at: str
    position: int

    def body(self) -> dict[str, Any]:
        return {
            "queued": True,
            "queue_id": self.queue_id,
            "idempotency_key": self.idempotency_key,
            "expires_at": self.expires_at,
            "position": self.position,
            "sabiroute": {"queued_reason": QUEUED_REASON},
        }


def _header(headers: Any, name: str) -> str | None:
    try:
        value = headers.get(name)
    except Exception:  # pragma: no cover - defensive for odd header objects
        return None
    return value if isinstance(value, str) and value else None


def _body_bytes(body: Any) -> int:
    try:
        return len(json.dumps(body, default=str).encode())
    except (TypeError, ValueError):
        return 0


def maybe_queue(
    *,
    settings: QueueSettings,
    headers: Any,
    body: Any,
    identity: str,
    has_tool_calls: bool,
    stream: bool,
    store: QueueStore | None = None,
    now: datetime | None = None,
    durable_idempotent: bool = False,
    authority_store: Any | None = None,
    authority_identity: dict[str, str] | None = None,
) -> tuple[Receipt | None, str | None]:
    """Queue the request if it is eligible; return ``(receipt, refusal_code)``.

    ``(None, None)`` means the queue is off. ``(None, code)`` means the request
    was refused and the caller must return its original error, naming ``code``.
    """
    if not settings.enabled:
        return None, None
    if durable_idempotent:
        return None, "durable_idempotent_not_queueable"

    queue = store or QueueStore(settings.path)
    try:
        current = queue.count()
    except QueueError:
        # A queue we cannot read is a queue we cannot promise anything about.
        return None, "storage_unavailable"

    refusal = check_eligibility(
        Eligibility(
            idempotency_key=_header(headers, IDEMPOTENCY_HEADER),
            stream=stream,
            has_tool_calls=has_tool_calls,
            replay_safe=_header(headers, REPLAY_SAFE_HEADER) == "true",
            body_bytes=_body_bytes(body),
        ),
        max_body_bytes=settings.max_body_bytes,
        max_entries=settings.max_entries,
        current_entries=current,
    )
    if refusal is not None:
        return None, refusal

    key = _header(headers, IDEMPOTENCY_HEADER) or ""
    if (
        authority_store is None
        or not getattr(authority_store, "durable", False)
        or not callable(getattr(authority_store, "bind_queue_authority", None))
        or authority_identity is None
    ):
        return None, "durable_authority_unavailable"
    try:
        if not authority_store.ready():
            return None, "durable_authority_unavailable"
    except Exception:
        return None, "durable_authority_unavailable"
    organisation_id = authority_identity.get("organisation_id")
    workspace_id = authority_identity.get("workspace_id")
    lineage_id = authority_identity.get("lineage_id")
    key_id = authority_identity.get("key_id")
    if not all((organisation_id, workspace_id, lineage_id, key_id)):
        return None, "durable_authority_unavailable"

    moment = now or datetime.now(UTC)
    queue_id = new_queue_id(moment)
    from ..idempotency import payload_fingerprint

    fingerprint = payload_fingerprint(body)
    try:
        outcome, authority = authority_store.bind_queue_authority(
            queue_id=queue_id,
            organisation_id=organisation_id,
            workspace_id=workspace_id,
            key_lineage_id=lineage_id,
            authenticated_key_id=key_id,
            operation_class="chat_completion",
            client_key=key,
            fingerprint=fingerprint,
        )
    except Exception:
        return None, "durable_authority_unavailable"
    if outcome != "bound" or authority is None:
        return None, "durable_authority_unavailable"
    authority = dict(authority)
    authority.update(
        queue_id=queue_id,
        organisation_id=organisation_id,
        workspace_id=workspace_id,
        key_lineage_id=lineage_id,
        authenticated_key_id=key_id,
        fingerprint=fingerprint,
    )
    try:
        entry = queue.enqueue_ordinary_completion(
            idempotency_key=key,
            scope=client_scope(identity),
            body=body,
            ttl_hours=settings.ttl_hours,
            now=moment,
            authority=authority,
        )
    except QueueError as exc:
        try:
            authority_store.release(
                authority["operation_id"],
                authority["reservation_owner"],
                authority["lease_id"],
                authority["fencing_generation"],
            )
        except Exception:
            pass
        # Duplicate keys and storage failures both leave the caller with its
        # original error; neither is a queue success.
        return None, exc.kind

    # Phase 2 admission site: when the offline provenance wiring is
    # installed, the enqueued row is signed and bound to the evidence
    # log and WORM store before the receipt is granted. Any admission
    # refusal fails closed: the authority is released and the caller
    # keeps its original error. With no wiring installed nothing here
    # runs (no new default grants authority).
    from .provenance_wiring import current_provenance_wiring

    wiring = current_provenance_wiring()
    if wiring is not None and wiring.admit(entry) is None:
        try:
            authority_store.release(
                authority["operation_id"],
                authority["reservation_owner"],
                authority["lease_id"],
                authority["fencing_generation"],
            )
        except Exception:
            pass
        return None, "provenance_unavailable"

    return (
        Receipt(
            queue_id=entry.queue_id,
            idempotency_key=entry.idempotency_key,
            expires_at=entry.expires_at,
            position=current + 1,
        ),
        None,
    )
