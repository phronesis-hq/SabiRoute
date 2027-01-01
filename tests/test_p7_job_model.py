"""P-7 slice 1 (phase 55) — unified batch job model over the FS-013 queue.

Per ``docs/planning/parking-lot/P-7_batch_scheduler.md`` §1 and §4:

* One queue, refuse duplication: the façade reads/writes the FS-013
  ``QueueStore`` rows only — there is no second store to drift.
* Submit, poll, cancel, pause are first-class (slice 1: model + verbs;
  bounded-concurrency scheduling is slice 2).
* Budgets and health are enforced per job via caller predicates; a
  refusal names its reason and writes nothing.
* Paused and cancelled jobs never replay (drain selects pending only).

The async-workload precondition (D-P7-A) is already met: FS-013 replay
and the TBR-09 batch worker both run in the gateway today.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sabiroute.queue.jobs import JobFacade, JobRefusal, JobState
from sabiroute.queue.store import (
    CANCELLED,
    ORDINARY_EXECUTION_SCOPE,
    PAUSED,
    PENDING,
    QueueStore,
)

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)


class _FakePostgresAuthority:
    durable = True

    def ready(self) -> bool:
        return True

    def bind_queue_authority(self, **kwargs: Any) -> tuple[str, dict[str, Any] | None]:
        queue_id = str(kwargs["queue_id"])
        authority = {
            "operation_id": f"operation-{queue_id}",
            "reservation_owner": f"owner-{queue_id}",
            "lease_id": f"lease-{queue_id}",
            "fencing_generation": 1,
            **kwargs,
        }
        return "bound", authority

    def release(self, *args: Any) -> bool:
        return True


@pytest.fixture
def store(tmp_path: Path) -> QueueStore:
    return QueueStore(tmp_path / "queue.db")


@pytest.fixture
def facade(store: QueueStore) -> JobFacade:
    return JobFacade(store)


def _body(text: str = "hello") -> dict[str, Any]:
    return {"model": "balanced", "messages": [{"role": "user", "content": text}]}


def _submit(facade: JobFacade, key: str = "k1", **kw: Any) -> Any:
    return facade.submit(
        idempotency_key=key,
        scope="acme",
        body=_body(),
        execution_scope=ORDINARY_EXECUTION_SCOPE,
        now=NOW,
        authority_store=_FakePostgresAuthority(),
        authority_identity={
            "organisation_id": "org-a",
            "workspace_id": "ws-a",
            "lineage_id": "lineage-a",
            "key_id": "key-a",
        },
        **kw,
    )


def _authority_kwargs() -> dict[str, Any]:
    return {
        "authority_store": _FakePostgresAuthority(),
        "authority_identity": {
            "organisation_id": "org-a",
            "workspace_id": "ws-a",
            "lineage_id": "lineage-a",
            "key_id": "key-a",
        },
    }


def test_submit_queues_one_job_in_the_fs013_store(facade: JobFacade, store: QueueStore) -> None:
    result = _submit(facade)
    assert result.accepted
    assert result.job is not None
    assert result.job.state is JobState.QUEUED
    # Same rows drain would see: one pending entry, same id.
    entries = store.entries()
    assert len(entries) == 1
    assert entries[0].queue_id == result.job.job_id
    assert entries[0].state == PENDING


def test_resubmit_same_key_returns_the_same_job(facade: JobFacade) -> None:
    first = _submit(facade)
    second = _submit(facade)
    assert first.job is not None and second.job is not None
    assert first.job.job_id == second.job.job_id
    assert len(facade.list_jobs()) == 1


def test_poll_unknown_job_is_none(facade: JobFacade) -> None:
    assert facade.poll("nope") is None


def test_pause_then_resume_round_trip(facade: JobFacade, store: QueueStore) -> None:
    job = _submit(facade).job
    assert job is not None
    paused = facade.pause(job.job_id)
    assert paused.job is not None
    assert paused.job.state is JobState.PAUSED
    entry = store.get(job.job_id)
    assert entry is not None and entry.state == PAUSED

    resumed = facade.resume(job.job_id)
    assert resumed.job is not None
    assert resumed.job.state is JobState.QUEUED
    entry = store.get(job.job_id)
    assert entry is not None and entry.state == PENDING


def test_resume_rejects_mutated_admission_origin(
    facade: JobFacade, store: QueueStore
) -> None:
    job = _submit(facade).job
    assert job is not None
    assert facade.pause(job.job_id).accepted
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET admission_origin = NULL WHERE queue_id = ?",
            (job.job_id,),
        )

    refused = facade.resume(job.job_id)

    assert not refused.accepted
    assert refused.detail == "replay_not_allowed"
    assert store.get(job.job_id).state == PAUSED


def test_cancel_is_terminal_and_never_replays(facade: JobFacade, store: QueueStore) -> None:
    job = _submit(facade).job
    assert job is not None
    cancelled = facade.cancel(job.job_id)
    assert cancelled.job is not None
    assert cancelled.job.state is JobState.CANCELLED
    assert cancelled.job.state.terminal
    entry = store.get(job.job_id)
    assert entry is not None and entry.state == CANCELLED

    delivered: list[str] = []
    store.drain(lambda e: delivered.append(e.queue_id) or True, now=NOW)
    assert delivered == []


def test_paused_job_never_replays_until_resumed(facade: JobFacade, store: QueueStore) -> None:
    job = _submit(facade).job
    assert job is not None
    facade.pause(job.job_id)
    delivered: list[str] = []
    store.drain(lambda e: delivered.append(e.queue_id) or True, now=NOW)
    assert delivered == []

    facade.resume(job.job_id)
    store.drain(lambda e: delivered.append(e.queue_id) or True, now=NOW)
    assert delivered == []
    view = facade.poll(job.job_id)
    assert view is not None and view.state is JobState.RUNNING


def test_invalid_transitions_name_the_refusal(facade: JobFacade) -> None:
    job = _submit(facade).job
    assert job is not None
    # Resume a queued (not paused) job.
    refused = facade.resume(job.job_id)
    assert not refused.accepted
    assert refused.detail == "invalid_state"
    # Cancel twice: second is a refusal, not a silent no-op.
    assert facade.cancel(job.job_id).accepted
    again = facade.cancel(job.job_id)
    assert again.detail == "invalid_state"
    # Unknown job.
    assert facade.pause("ghost").detail == "unknown_job"


def test_budget_refusal_writes_nothing(facade: JobFacade) -> None:
    result = facade.submit(
        idempotency_key="k1",
        scope="acme",
        body=_body(),
        execution_scope=ORDINARY_EXECUTION_SCOPE,
        budget_ok=lambda: "over_budget",
        now=NOW,
    )
    assert result.refusal is JobRefusal.BUDGET
    assert result.detail == "over_budget"
    assert facade.list_jobs() == []


@pytest.mark.parametrize(
    ("key", "body", "detail"),
    [
        ("client-key", _body(), "admin_replay_not_supported"),
        (
            None,
            {**_body(), "extra_headers": {"Idempotency-Key": "durable-key"}},
            "admin_replay_not_supported",
        ),
        (
            None,
            {**_body(), "EXTRA_HEADERS": {"Idempotency-Key": "durable-key"}},
            "admin_replay_not_supported",
        ),
        (
            None,
            {**_body(), "idempotency_key": "durable-key"},
            "admin_replay_not_supported",
        ),
        (
            None,
            {**_body(), "extra_headers": "malformed"},
            "admin_replay_not_supported",
        ),
    ],
)
def test_admin_scope_rejects_all_new_admission(
    facade: JobFacade, key: str | None, body: dict[str, Any], detail: str
) -> None:
    from sabiroute.queue.store import ADMIN_JOB_EXECUTION_SCOPE

    result = facade.submit(
        idempotency_key=key,
        scope="acme",
        body=body,
        execution_scope=ADMIN_JOB_EXECUTION_SCOPE,
        now=NOW,
    )

    assert result.refusal is JobRefusal.QUEUE_ERROR
    assert result.detail == detail
    assert facade.list_jobs() == []


def test_health_refusal_writes_nothing(facade: JobFacade) -> None:
    result = facade.submit(
        idempotency_key="k1",
        scope="acme",
        body=_body(),
        execution_scope=ORDINARY_EXECUTION_SCOPE,
        health_ok=lambda: "route_down",
        now=NOW,
    )
    assert result.refusal is JobRefusal.HEALTH
    assert facade.list_jobs() == []


def test_past_deadline_refuses(facade: JobFacade) -> None:
    result = facade.submit(
        idempotency_key="k1",
        scope="acme",
        body=_body(),
        execution_scope=ORDINARY_EXECUTION_SCOPE,
        deadline=NOW - timedelta(seconds=1),
        now=NOW,
    )
    assert result.refusal is JobRefusal.DEADLINE
    assert facade.list_jobs() == []


def test_future_deadline_and_passing_gates_accept(facade: JobFacade) -> None:
    result = facade.submit(
        idempotency_key="k1",
        scope="acme",
        body=_body(),
        execution_scope=ORDINARY_EXECUTION_SCOPE,
        deadline=NOW + timedelta(hours=1),
        budget_ok=lambda: None,
        health_ok=lambda: None,
        now=NOW,
        **_authority_kwargs(),
    )
    assert result.accepted


def test_list_jobs_is_scoped_and_ordered(facade: JobFacade) -> None:
    _submit(facade, "k1")
    facade.submit(
        idempotency_key="k2",
        scope="globex",
        body=_body(),
        execution_scope=ORDINARY_EXECUTION_SCOPE,
        now=NOW,
        **_authority_kwargs(),
    )
    _submit(facade, "k3")
    assert [j.idempotency_key for j in facade.list_jobs()] == ["k1", "k2", "k3"]
    assert [j.idempotency_key for j in facade.list_jobs(scope="acme")] == ["k1", "k3"]


def test_no_second_store_the_facade_sees_drain_outcomes(
    facade: JobFacade, store: QueueStore
) -> None:
    """§4: outcomes appear through the façade because there is one store."""
    job = _submit(facade).job
    assert job is not None
    store.drain(lambda e: False, now=NOW)  # fails, retained under max attempts
    view = facade.poll(job.job_id)
    assert view is not None
    assert view.attempts == 1
    assert view.last_error_class == "unauthorized_executor"
    done = facade.poll(job.job_id)
    assert done is not None and done.state is JobState.RUNNING
