"""FS-013 (phase 44) -- durable offline queue.

A request that every route, including the local fallback, failed to serve is
persisted here and replayed later. The queue is a last resort: it is consulted
only after exhaustion, it never turns a failure into a success, and it never
replays something it cannot replay honestly.
"""

from .eligibility import (
    Eligibility,
    check_eligibility,
    is_origin_provenance_eligible,
    is_replay_eligible,
)
from .store import (
    QueueEntry,
    QueueError,
    QueueStore,
    client_scope,
    default_path,
    redact_body,
)

__all__ = [
    "Eligibility",
    "QueueEntry",
    "QueueError",
    "QueueStore",
    "check_eligibility",
    "is_origin_provenance_eligible",
    "is_replay_eligible",
    "client_scope",
    "default_path",
    "redact_body",
]
