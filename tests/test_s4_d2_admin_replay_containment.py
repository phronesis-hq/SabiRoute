from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sabiroute import commands
from sabiroute.idempotency import payload_fingerprint
from sabiroute.providers.litellm_client import LiteLLMClientError
from sabiroute.queue import redact_body
from sabiroute.queue.jobs import JobFacade, JobRefusal
from sabiroute.queue.scheduler import BatchScheduler
from sabiroute.queue.store import (
    ADMIN_JOB_EXECUTION_SCOPE,
    PENDING,
    QueueError,
    QueueStore,
)

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)


def _body() -> dict[str, Any]:
    return {"model": "primary", "messages": [{"role": "user", "content": "hi"}]}


def _insert_admin(
    tmp_path: Path,
    *,
    state: str = PENDING,
    queue_id: str = "01admin00000000000000000001",
    body: dict[str, Any] | None = None,
    expires_at: datetime | None = None,
    authority_operation_id: str | None = None,
    admission_origin: str = "admin_job_v1",
    db_name: str = "queue.db",
) -> tuple[QueueStore, Any]:
    store = QueueStore(tmp_path / db_name)
    stored = redact_body(body or _body())
    with store._connect() as connection:
        connection.execute(
            "INSERT INTO queue_entries (queue_id, idempotency_key, client_scope,"
            " body_sha256, body, enqueued_at, expires_at, attempts,"
            " last_error_class, state, execution_scope, admission_origin,"
            " authority_operation_id, authority_owner, authority_lease_id,"
            " authority_generation, authority_organisation_id,"
            " authority_workspace_id, authority_key_lineage_id,"
            " authority_authenticated_key_id, authority_fingerprint)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                queue_id,
                f"internal-admin-key-{queue_id}",
                "acme",
                hashlib.sha256(stored.encode()).hexdigest(),
                stored,
                NOW.isoformat(),
                (expires_at or NOW + timedelta(hours=24)).isoformat(),
                0,
                None,
                state,
                "admin_unkeyed",
                admission_origin,
                authority_operation_id,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
            ),
        )
    entry = store.get(queue_id)
    assert entry is not None
    return store, entry


def test_existing_admin_direct_drain_scheduler_and_serial_are_denied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, entry = _insert_admin(tmp_path)
    calls = 0

    class _Engine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine", lambda: _Engine()
    )

    assert commands._replay_entry(entry) is False
    assert store.drain_one(entry.queue_id, commands._replay_entry, now=NOW) == PENDING
    report = store.drain(commands._replay_entry, now=NOW)
    assert report["blocked"] == [entry.queue_id]
    scheduler_report = BatchScheduler(JobFacade(store)).run_pending(
        commands._replay_entry, now=NOW
    )
    assert scheduler_report.attempted == 1
    assert calls == 0
    unchanged = store.get(entry.queue_id)
    assert unchanged is not None
    assert unchanged.state == PENDING
    assert unchanged.attempts == 0
    assert unchanged.last_error_class is None


def test_mutation_variants_and_stale_substitution_are_denied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, entry = _insert_admin(
        tmp_path,
        admission_origin="ordinary_completion_v1",
    )
    calls = 0

    class _Engine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine", lambda: _Engine()
    )
    assert commands._replay_entry(entry) is False

    store, entry = _insert_admin(
        tmp_path,
        queue_id="01admin00000000000000000002",
        authority_operation_id="operation-present",
    )
    assert commands._replay_entry(entry) is False

    ordinary = QueueStore(tmp_path / "ordinary.db")
    body = _body()
    queue_id = "01ordinary0000000000000000001"
    authority = {
        "queue_id": queue_id,
        "operation_id": "operation",
        "reservation_owner": "owner",
        "lease_id": "lease",
        "fencing_generation": 1,
        "organisation_id": "org",
        "workspace_id": "ws",
        "key_lineage_id": "lineage",
        "authenticated_key_id": "key",
        "fingerprint": payload_fingerprint(body),
    }
    stale = ordinary.enqueue_ordinary_completion(
        idempotency_key="key",
        scope="acme",
        body=body,
        ttl_hours=24,
        now=NOW,
        authority=authority,
    )
    with ordinary._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET execution_scope = ?, admission_origin = ?,"
            " authority_operation_id = NULL, authority_owner = NULL,"
            " authority_lease_id = NULL, authority_generation = NULL,"
            " authority_organisation_id = NULL, authority_workspace_id = NULL,"
            " authority_key_lineage_id = NULL,"
            " authority_authenticated_key_id = NULL,"
            " authority_fingerprint = NULL WHERE queue_id = ?",
            ("admin_unkeyed", "admin_job_v1", queue_id),
        )
    assert commands._replay_entry(stale, queue_store=ordinary) is False
    assert calls == 0


def test_existing_admin_resume_purge_pause_cancel_preserve_evidence(
    tmp_path: Path,
) -> None:
    store, paused = _insert_admin(
        tmp_path,
        state="paused",
        queue_id="01admin00000000000000000003",
    )
    with pytest.raises(QueueError) as resume_error:
        store.resume(paused.queue_id)
    assert resume_error.value.kind == "replay_not_allowed"
    assert store.get(paused.queue_id).state == "paused"

    store, pending = _insert_admin(
        tmp_path,
        queue_id="01admin00000000000000000004",
        expires_at=NOW - timedelta(hours=1),
    )
    assert store.purge(now=NOW)["marked_expired"] == 0
    assert store.get(pending.queue_id).state == PENDING

    with pytest.raises(QueueError):
        store.pause(pending.queue_id)
    with pytest.raises(QueueError):
        store.cancel(pending.queue_id)
    assert store.get(pending.queue_id).state == PENDING

    store, expired = _insert_admin(
        tmp_path,
        state="expired",
        queue_id="01admin00000000000000000005",
    )
    assert store.purge(now=NOW)["deleted"] == 0
    assert store.get(expired.queue_id) is not None


def test_past_ttl_admin_drain_one_serial_and_scheduler_preserve_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    class _Engine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine", lambda: _Engine()
    )
    for suffix in (
        "01",
        "02",
        "03",
    ):
        store, entry = _insert_admin(
            tmp_path,
            queue_id=f"01admin000000000000000000{suffix}",
            expires_at=NOW - timedelta(hours=1),
            db_name=f"{suffix}.db",
        )
        before = store.get(entry.queue_id)
        assert before is not None
        if suffix == "01":
            result = store.drain_one(entry.queue_id, commands._replay_entry, now=NOW)
            assert result == PENDING
        elif suffix == "02":
            result = store.drain(commands._replay_entry, now=NOW)
            assert result["blocked"] == [entry.queue_id]
        else:
            report = BatchScheduler(JobFacade(store)).run_pending(
                commands._replay_entry, now=NOW
            )
            assert report.attempted == 1
            assert report.refused == []
        after = store.get(entry.queue_id)
        assert after is not None
        assert (
            after.state,
            after.expires_at,
            after.attempts,
            after.last_error_class,
        ) == (
            before.state,
            before.expires_at,
            before.attempts,
            before.last_error_class,
        )
    assert calls == 0


def test_new_admin_admission_is_rejected_at_facade_and_store(
    tmp_path: Path,
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    facade = JobFacade(store)
    result = facade.submit(
        idempotency_key=None,
        scope="acme",
        body=_body(),
        execution_scope=ADMIN_JOB_EXECUTION_SCOPE,
        now=NOW,
    )
    assert result.refusal is JobRefusal.QUEUE_ERROR
    assert result.detail == "admin_replay_not_supported"
    assert facade.list_jobs() == []

    with pytest.raises(QueueError) as enqueue_error:
        store.enqueue_admin_job(
            idempotency_key="internal-admin-key",
            scope="acme",
            body=_body(),
            ttl_hours=24,
            now=NOW,
        )
    assert enqueue_error.value.kind == "admin_replay_not_supported"

    with pytest.raises(QueueError) as private_error:
        store._enqueue(
            idempotency_key="internal-admin-key",
            scope="acme",
            body=_body(),
            ttl_hours=24,
            now=NOW,
            execution_scope=ADMIN_JOB_EXECUTION_SCOPE,
            admission_origin="admin_job_v1",
        )
    assert private_error.value.kind == "admin_replay_not_supported"

    with pytest.raises(QueueError) as generic_error:
        store.enqueue(
            idempotency_key="internal-admin-key",
            scope="acme",
            body=_body(),
            ttl_hours=24,
            now=NOW,
            execution_scope=ADMIN_JOB_EXECUTION_SCOPE,
        )
    assert generic_error.value.kind == "trusted_admission_required"


def test_valid_mock_authority_ordinary_replay_unit_positive_control(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = QueueStore(tmp_path / "ordinary.db")
    body = _body()
    queue_id = "01ordinary0000000000000000002"
    authority = {
        "queue_id": queue_id,
        "operation_id": "operation",
        "reservation_owner": "owner",
        "lease_id": "lease",
        "fencing_generation": 1,
        "organisation_id": "org",
        "workspace_id": "ws",
        "key_lineage_id": "lineage",
        "authenticated_key_id": "key",
        "fingerprint": payload_fingerprint(body),
    }
    store.enqueue_ordinary_completion(
        idempotency_key="key",
        scope="acme",
        body=body,
        ttl_hours=24,
        now=NOW,
        authority=authority,
    )

    class _Authority:
        durable = True

        def ready(self) -> bool:
            return True

        def claim_queue_authority(self, **_kwargs: Any) -> tuple[str, dict[str, Any]]:
            return "claimed", {
                "operation_id": "operation",
                "reservation_owner": "owner",
                "lease_id": "lease",
                "fencing_generation": 1,
            }

        def authorize_queue_invocation(self, **_kwargs: Any) -> bool:
            return True

        def complete(self, *_args: Any, **_kwargs: Any) -> bool:
            return True

    calls = 0

    class _Engine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine", lambda: _Engine()
    )
    assert commands._replay_entry(
        store.get(queue_id),
        queue_store=store,
        authority_store=_Authority(),
        now=NOW,
    )
    assert calls == 1


@pytest.mark.parametrize(
    "error",
    [
        LiteLLMClientError("timeout", timed_out=True),
        LiteLLMClientError("reset", status_code=None),
    ],
)
def test_ordinary_mock_authority_timeout_reset_through_drain_one_is_quarantined(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: LiteLLMClientError,
) -> None:
    store = QueueStore(tmp_path / "ordinary.db")
    body = _body()
    queue_id = "01ordinary0000000000000000003"
    authority = {
        "queue_id": queue_id,
        "operation_id": "operation",
        "reservation_owner": "owner",
        "lease_id": "lease",
        "fencing_generation": 1,
        "organisation_id": "org",
        "workspace_id": "ws",
        "key_lineage_id": "lineage",
        "authenticated_key_id": "key",
        "fingerprint": payload_fingerprint(body),
    }
    store.enqueue_ordinary_completion(
        idempotency_key="key",
        scope="acme",
        body=body,
        ttl_hours=24,
        now=NOW,
        authority=authority,
    )

    class _UnitAuthority:
        durable = True

        def ready(self) -> bool:
            return True

        def claim_queue_authority(self, **_kwargs: Any) -> tuple[str, dict[str, Any]]:
            return "claimed", {
                "operation_id": "operation",
                "reservation_owner": "owner",
                "lease_id": "lease",
                "fencing_generation": 1,
            }

        def authorize_queue_invocation(self, **_kwargs: Any) -> bool:
            return True

        def mark_unknown(self, *_args: Any) -> bool:
            return True

        def complete(self, *_args: Any, **_kwargs: Any) -> bool:
            return True

    unit_authority = _UnitAuthority()
    monkeypatch.setenv("DATABASE_URL", "postgresql://unit-authority")
    monkeypatch.setattr(
        "sabiroute.idempotency.PostgresIdempotencyStore",
        lambda _url: unit_authority,
    )
    calls = 0

    class _Engine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            raise error

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine", lambda: _Engine()
    )
    assert store.drain_one(queue_id, commands._replay_entry, now=NOW) == "replaying"
    entry = store.get(queue_id)
    assert entry is not None
    assert entry.state == "replaying"
    assert entry.attempts == 1
    assert entry.last_error_class == "provider_outcome_unknown"
    assert calls == 1
    assert store.drain_one(queue_id, commands._replay_entry, now=NOW) == "replaying"
    assert calls == 1


def test_stale_admin_object_current_ordinary_is_not_substituted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = QueueStore(tmp_path / "ordinary.db")
    body = _body()
    queue_id = "01ordinary0000000000000000004"
    authority = {
        "queue_id": queue_id,
        "operation_id": "operation",
        "reservation_owner": "owner",
        "lease_id": "lease",
        "fencing_generation": 1,
        "organisation_id": "org",
        "workspace_id": "ws",
        "key_lineage_id": "lineage",
        "authenticated_key_id": "key",
        "fingerprint": payload_fingerprint(body),
    }
    current = store.enqueue_ordinary_completion(
        idempotency_key="key",
        scope="acme",
        body=body,
        ttl_hours=24,
        now=NOW,
        authority=authority,
    )
    stale_admin = type(
        "StaleAdmin",
        (),
        {
            "queue_id": queue_id,
            "execution_scope": "admin_unkeyed",
            "admission_origin": "admin_job_v1",
            "state": "pending",
            "expires_at": (NOW + timedelta(hours=24)).isoformat(),
        },
    )()
    calls = 0

    class _Engine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine", lambda: _Engine()
    )
    assert commands._replay_entry(stale_admin, queue_store=store) is False
    assert store.get(queue_id).execution_scope == current.execution_scope
    assert calls == 0
