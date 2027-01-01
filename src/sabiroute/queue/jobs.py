"""P-7 (phase 55) slice 1 — the unified batch job model over FS-013.

Two execution paths exist today and they disagree about everything
except the problem: FS-013's durable offline queue (single SQLite file,
replay-oriented, no lifecycle verbs) and TBR-09's in-process batch
worker (transient jobs, no durability). This module is the one job
model the spec asks for — and it is a facade over the FS-013
``QueueStore``, not a second store (D-P7-B): submit, poll, pause,
resume and cancel all read and write the same rows drain replays.

What slice 1 adds on top of the store:

* A stable job vocabulary mapped onto queue states (``queued``,
  ``running``, ``paused``, ``succeeded``, ...), so callers never see
  ``replaying``.
* Lifecycle verbs: pause holds a job out of drain; resume re-queues it;
  cancel is terminal. Each is a single guarded transition on the store.
* Submission gates that belong to the job, not the transport:
  idempotency (the store deduplicates on the key), a per-job deadline,
  and budget/health *predicates* the caller supplies. A predicate that
  refuses produces a refused submission with a named reason — never a
  silent drop and never a queue entry.

Execution stays where it already is: the worker (slice 2) drives drain
with bounded concurrency, and replayed bodies pass through the gateway,
so budgets and health are enforced by the same code path as live
traffic (spec §2). This module decides and records; it never calls a
provider.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from .store import (
    ADMIN_JOB_EXECUTION_SCOPE,
    CANCELLED,
    DELIVERED,
    EXPIRED,
    FAILED,
    ORDINARY_EXECUTION_SCOPE,
    PAUSED,
    PENDING,
    REPLAYING,
    QueueEntry,
    QueueError,
    QueueStore,
    new_queue_id,
)

__all__ = [
    "JobFacade",
    "JobRefusal",
    "JobState",
    "JobView",
    "SubmitResult",
]


class JobState(StrEnum):
    """Caller-facing job states. ``running`` is the replay itself."""

    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"

    @property
    def terminal(self) -> bool:
        return self in (
            JobState.SUCCEEDED,
            JobState.FAILED,
            JobState.CANCELLED,
            JobState.EXPIRED,
        )


_QUEUE_TO_JOB: dict[str, JobState] = {
    PENDING: JobState.QUEUED,
    REPLAYING: JobState.RUNNING,
    PAUSED: JobState.PAUSED,
    DELIVERED: JobState.SUCCEEDED,
    FAILED: JobState.FAILED,
    CANCELLED: JobState.CANCELLED,
    EXPIRED: JobState.EXPIRED,
}


class JobRefusal(StrEnum):
    """Named reasons a submission was refused before enqueueing."""

    BUDGET = "budget"
    HEALTH = "health"
    DEADLINE = "deadline"
    QUEUE_ERROR = "queue_error"
    PROVENANCE_UNAVAILABLE = "provenance_unavailable"


@dataclass(frozen=True, slots=True)
class SubmitResult:
    """Outcome of a submission: a job, or a named refusal."""

    job: JobView | None = None
    refusal: JobRefusal | None = None
    detail: str = ""

    @property
    def accepted(self) -> bool:
        return self.job is not None


@dataclass(frozen=True, slots=True)
class JobView:
    """A job as callers see it: no queue internals, no body."""

    job_id: str
    state: JobState
    idempotency_key: str | None
    client_scope: str
    attempts: int
    enqueued_at: str
    expires_at: str
    last_error_class: str | None

    @classmethod
    def from_entry(cls, entry: QueueEntry) -> JobView:
        return cls(
            job_id=entry.queue_id,
            state=_QUEUE_TO_JOB.get(entry.state, JobState.FAILED),
            idempotency_key=(
                entry.idempotency_key
                if entry.execution_scope != ADMIN_JOB_EXECUTION_SCOPE
                else None
            ),
            client_scope=entry.client_scope,
            attempts=entry.attempts,
            enqueued_at=entry.enqueued_at,
            expires_at=entry.expires_at,
            last_error_class=entry.last_error_class,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "state": self.state.value,
            "idempotency_key": self.idempotency_key,
            "client_scope": self.client_scope,
            "attempts": self.attempts,
            "enqueued_at": self.enqueued_at,
            "expires_at": self.expires_at,
            "last_error_class": self.last_error_class,
            "terminal": self.state.terminal,
        }


#: Predicates are callables returning ``None`` to allow, or a reason string.
Gate = Callable[[], str | None]


class JobFacade:
    """Submit / poll / pause / resume / cancel over one ``QueueStore``."""

    def __init__(self, store: QueueStore, *, default_ttl_hours: float = 24.0) -> None:
        self._store = store
        self._default_ttl_hours = default_ttl_hours

    # -- submit -----------------------------------------------------------

    def _find_by_key(self, scope: str, key: str) -> QueueEntry | None:
        for entry in self._store.entries(scope=scope):
            if entry.idempotency_key == key:
                return entry
        return None

    def submit(
        self,
        *,
        idempotency_key: str | None,
        scope: str,
        body: Any,
        execution_scope: str,
        ttl_hours: float | None = None,
        deadline: datetime | None = None,
        budget_ok: Gate | None = None,
        health_ok: Gate | None = None,
        now: datetime | None = None,
        authority_store: Any | None = None,
        authority_identity: dict[str, str] | None = None,
    ) -> SubmitResult:
        """Enqueue one job, after the caller's gates pass.

        Gates run before anything is written: a refusal names its reason
        and leaves no row. ``deadline`` in the past refuses as
        ``deadline``. Resubmitting an existing idempotency key returns
        the existing job, so submit is safe to retry.
        """
        if execution_scope not in (ORDINARY_EXECUTION_SCOPE, ADMIN_JOB_EXECUTION_SCOPE):
            return SubmitResult(
                refusal=JobRefusal.QUEUE_ERROR,
                detail="invalid_execution_scope",
            )
        if execution_scope == ADMIN_JOB_EXECUTION_SCOPE:
            return SubmitResult(
                refusal=JobRefusal.QUEUE_ERROR,
                detail="admin_replay_not_supported",
            )
        elif not idempotency_key:
            return SubmitResult(
                refusal=JobRefusal.QUEUE_ERROR,
                detail="idempotency_key_required",
            )
        else:
            queue_key = idempotency_key
        if deadline is not None:
            moment = now or datetime.now(deadline.tzinfo)
            if deadline <= moment:
                return SubmitResult(refusal=JobRefusal.DEADLINE, detail="deadline_has_passed")
        if budget_ok is not None and (reason := budget_ok()) is not None:
            return SubmitResult(refusal=JobRefusal.BUDGET, detail=reason)
        if health_ok is not None and (reason := health_ok()) is not None:
            return SubmitResult(refusal=JobRefusal.HEALTH, detail=reason)
        try:
            if execution_scope == ADMIN_JOB_EXECUTION_SCOPE:
                entry = self._store.enqueue_admin_job(
                    idempotency_key=queue_key,
                    scope=scope,
                    body=body,
                    ttl_hours=(self._default_ttl_hours if ttl_hours is None else ttl_hours),
                    now=now,
                )
            else:
                if (
                    authority_store is None
                    or not getattr(authority_store, "durable", False)
                    or not callable(getattr(authority_store, "bind_queue_authority", None))
                    or authority_identity is None
                ):
                    return SubmitResult(
                        refusal=JobRefusal.QUEUE_ERROR,
                        detail="durable_authority_unavailable",
                    )
                try:
                    if not authority_store.ready():
                        return SubmitResult(
                            refusal=JobRefusal.QUEUE_ERROR,
                            detail="durable_authority_unavailable",
                        )
                except Exception:
                    return SubmitResult(
                        refusal=JobRefusal.QUEUE_ERROR,
                        detail="durable_authority_unavailable",
                    )
                organisation_id = authority_identity.get("organisation_id")
                workspace_id = authority_identity.get("workspace_id")
                lineage_id = authority_identity.get("lineage_id")
                key_id = authority_identity.get("key_id")
                if not all((organisation_id, workspace_id, lineage_id, key_id)):
                    return SubmitResult(
                        refusal=JobRefusal.QUEUE_ERROR,
                        detail="durable_authority_unavailable",
                    )
                from ..idempotency import payload_fingerprint

                moment = now or datetime.now()
                queue_id = new_queue_id(moment)
                fingerprint = payload_fingerprint(body)
                try:
                    outcome, authority = authority_store.bind_queue_authority(
                        queue_id=queue_id,
                        organisation_id=organisation_id,
                        workspace_id=workspace_id,
                        key_lineage_id=lineage_id,
                        authenticated_key_id=key_id,
                        operation_class="chat_completion",
                        client_key=queue_key,
                        fingerprint=fingerprint,
                    )
                except Exception:
                    return SubmitResult(
                        refusal=JobRefusal.QUEUE_ERROR,
                        detail="durable_authority_unavailable",
                    )
                if outcome != "bound" or authority is None:
                    return SubmitResult(
                        refusal=JobRefusal.QUEUE_ERROR,
                        detail="durable_authority_unavailable",
                    )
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
                    entry = self._store.enqueue_ordinary_completion(
                        idempotency_key=queue_key,
                        scope=scope,
                        body=body,
                        ttl_hours=(self._default_ttl_hours if ttl_hours is None else ttl_hours),
                        now=moment,
                        authority=authority,
                    )
                except QueueError:
                    try:
                        authority_store.release(
                            authority["operation_id"],
                            authority["reservation_owner"],
                            authority["lease_id"],
                            authority["fencing_generation"],
                        )
                    except Exception:
                        pass
                    raise
        except QueueError as exc:
            if exc.kind == "duplicate_idempotency_key":
                existing = self._find_by_key(scope, queue_key)
                if existing is not None:
                    return SubmitResult(job=JobView.from_entry(existing))
            return SubmitResult(refusal=JobRefusal.QUEUE_ERROR, detail=exc.kind)

        # Phase 2 gap closure: the same signing/binding hook the normal
        # enqueue path uses (queue/enqueue.py maybe_queue). When the
        # offline provenance wiring is installed, this row is signed and
        # bound before the job is returned; an admission refusal releases
        # the queue authority and refuses with provenance_unavailable
        # instead of leaving a claimable unsigned row. With no wiring
        # installed nothing runs and behaviour is unchanged.
        from .provenance_wiring import current_provenance_wiring

        wiring = current_provenance_wiring()
        if wiring is not None and wiring.admit(entry) is None:
            if authority_store is not None:
                try:
                    authority_store.release(
                        authority["operation_id"],
                        authority["reservation_owner"],
                        authority["lease_id"],
                        authority["fencing_generation"],
                    )
                except Exception:
                    pass
            return SubmitResult(
                refusal=JobRefusal.PROVENANCE_UNAVAILABLE,
                detail="provenance_unavailable",
            )
        return SubmitResult(job=JobView.from_entry(entry))

    # -- poll -------------------------------------------------------------

    def poll(self, job_id: str) -> JobView | None:
        """The current view of one job, or ``None`` when it does not exist."""
        entry = self._store.get(job_id)
        return None if entry is None else JobView.from_entry(entry)

    def list_jobs(self, *, scope: str | None = None) -> list[JobView]:
        """Jobs in enqueue order, optionally narrowed to one client scope."""
        return [JobView.from_entry(e) for e in self._store.entries(scope=scope)]

    # -- lifecycle ----------------------------------------------------------

    def pause(self, job_id: str) -> SubmitResult:
        """Hold a queued job out of drain until resumed. Names refusals."""
        return self._lifecycle(job_id, self._store.pause)

    def resume(self, job_id: str) -> SubmitResult:
        """Return a paused job to the queue."""
        return self._lifecycle(job_id, self._store.resume)

    def cancel(self, job_id: str) -> SubmitResult:
        """Terminal: the job will never replay."""
        return self._lifecycle(job_id, self._store.cancel)

    def _lifecycle(self, job_id: str, verb: Callable[[str], QueueEntry]) -> SubmitResult:
        try:
            entry = verb(job_id)
        except QueueError as exc:
            return SubmitResult(refusal=JobRefusal.QUEUE_ERROR, detail=exc.kind)
        return SubmitResult(job=JobView.from_entry(entry))
