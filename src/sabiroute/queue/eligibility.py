"""What may be queued (FS-013 §1, §6).

Every refusal here returns a stable code and leaves the caller's original
error untouched. The queue is allowed to say "no"; it is never allowed to say
"yes" on the caller's behalf about something that cannot be replayed honestly.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

#: Refusal codes, in the order the spec's failure table lists them.
QUEUE_FULL = "queue_full"
BODY_TOO_LARGE = "body_too_large"
IDEMPOTENCY_KEY_REQUIRED = "idempotency_key_required"
STREAM_NOT_QUEUEABLE = "stream_not_queueable"
TOOL_CALLS_NOT_REPLAY_SAFE = "tool_calls_not_replay_safe"

ORDINARY_COMPLETION_ORIGIN = "ordinary_completion_v1"
ADMIN_JOB_ORIGIN = "admin_job_v1"
DURABLE_ORIGIN = "durable_idempotency_v1"


def _origin_pair_valid(execution_scope: str | None, admission_origin: str | None) -> bool:
    if execution_scope == "ordinary":
        return admission_origin == ORDINARY_COMPLETION_ORIGIN
    if execution_scope == "admin_unkeyed":
        return admission_origin == ADMIN_JOB_ORIGIN
    if execution_scope == "durable":
        return admission_origin == DURABLE_ORIGIN
    return False


def is_origin_provenance_eligible(entry: Any) -> bool:
    """Return whether a queue row has server-derived origin provenance."""
    if getattr(entry, "state", None) == "quarantined":
        # OD-3: a parked row is terminal. It is never expired, deleted or
        # resumed, and the label grants nothing.
        return False
    execution_scope = getattr(entry, "execution_scope", None)
    admission_origin = getattr(entry, "admission_origin", None)
    if not _origin_pair_valid(execution_scope, admission_origin):
        return False
    if getattr(entry, "state", None) == "replaying":
        return False
    return True


def is_replay_eligible(
    entry: Any,
    *,
    now: datetime | None = None,
    provenance_verifier: Any | None = None,
    signed_admission_record: Any | None = None,
    evidence_object_reference: str | None = None,
) -> bool:
    """Central fail-closed policy for every SQLite provider replay claim."""
    if getattr(entry, "state", None) != "pending":
        return False
    if not is_origin_provenance_eligible(entry):
        return False

    execution_scope = getattr(entry, "execution_scope", None)
    if execution_scope != "ordinary":
        return False

    expires_at = getattr(entry, "expires_at", None)
    if not isinstance(expires_at, str):
        return False
    try:
        expires = datetime.fromisoformat(expires_at)
    except (TypeError, ValueError):
        return False
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    moment = now or datetime.now(UTC)
    if expires <= moment:
        return False
    if provenance_verifier is not None:
        verification = provenance_verifier.verify(
            entry,
            signed_admission_record,
            evidence_object_reference,
        )
        if getattr(verification, "status", None) != "verified":
            return False
    return True


@dataclass(frozen=True, slots=True)
class Eligibility:
    """The facts the gate needs, gathered by the caller."""

    idempotency_key: str | None
    stream: bool
    has_tool_calls: bool
    replay_safe: bool
    body_bytes: int


def check_eligibility(
    request: Eligibility,
    *,
    max_body_bytes: int,
    max_entries: int,
    current_entries: int,
) -> str | None:
    """Return the refusal code, or ``None`` when the request may be queued."""
    if current_entries >= max_entries:
        return QUEUE_FULL
    if request.body_bytes > max_body_bytes:
        return BODY_TOO_LARGE
    if not request.idempotency_key:
        # Without a key, replay cannot be deduplicated, so replay would be a
        # guess about how many times the user meant to ask (D-2).
        return IDEMPOTENCY_KEY_REQUIRED
    if request.stream:
        # The caller is gone by the time a stream could be replayed (D-3).
        return STREAM_NOT_QUEUEABLE
    if request.has_tool_calls and not request.replay_safe:
        # Tool calls have side effects; replaying them is the client's call
        # to make, explicitly (D-4).
        return TOOL_CALLS_NOT_REPLAY_SAFE
    return None
