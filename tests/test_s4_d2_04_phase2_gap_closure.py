"""Phase 2 blocking-gap closure regressions (S4-D2-04 / S4R-01 /
IDEM-07AR-01): the scheduler concurrent drain path supplies the installed
wiring's per-row verifier, and the jobs-facade ordinary-completion
admission runs the same signing/binding hook as the normal enqueue path.
Pure SQLite + offline fakes, no services, no external calls.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sabiroute.queue import provenance_wiring
from sabiroute.queue.jobs import JobFacade, JobRefusal, JobState
from sabiroute.queue.provenance_wiring import AdmissionProvenanceWiring
from sabiroute.queue.scheduler import BatchScheduler
from sabiroute.queue.store import PENDING, QueueStore

FIXED_TIME = datetime(2026, 12, 31, tzinfo=UTC)
FAKE_SECRET = b"phase2-offline-signer-test-key"

BODY: dict[str, Any] = {
    "model": "default",
    "messages": [{"role": "user", "content": "ok"}],
}

_IDENTITY = {
    "organisation_id": "org-a",
    "workspace_id": "ws-a",
    "lineage_id": "lineage-a",
    "key_id": "key-a",
}


def _enqueue_row(
    store: QueueStore,
    *,
    queue_id: str = "queue-1",
    key: str = "idem-key",
    now: datetime = FIXED_TIME,
) -> Any:
    return store._enqueue(
        idempotency_key=key,
        scope="scope-1",
        body=BODY,
        ttl_hours=24,
        now=now,
        execution_scope="ordinary",
        admission_origin="ordinary_completion_v1",
        queue_id=queue_id,
    )


def _wiring(**overrides: Any) -> AdmissionProvenanceWiring:
    return AdmissionProvenanceWiring(secret=FAKE_SECRET, **overrides)


def _counting_executor(calls: list[str]) -> Any:
    def executor(entry: Any) -> bool:
        calls.append(str(getattr(entry, "queue_id", "")))
        return True

    return executor


class _FakePostgresAuthority:
    durable = True

    def __init__(self) -> None:
        self.releases: list[tuple[Any, ...]] = []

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
        self.releases.append(args)
        return True


# --- Gap 1: the scheduler concurrent drain path -------------------------------


def test_scheduler_blocks_unadmitted_row_when_wiring_installed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Once wiring is installed, a row with no signed record must not be
    # claimed or state-mutated by the scheduler path: the drain_one call
    # inside _run_one now supplies the installed verifier.
    store = QueueStore(tmp_path / "queue.sqlite3")
    _enqueue_row(store, now=datetime.now(UTC))
    wiring = _wiring()
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", wiring)
    calls: list[str] = []
    report = BatchScheduler(JobFacade(store)).run_pending(_counting_executor(calls))
    assert report.attempted == 1
    assert report.delivered == 0
    assert calls == []
    row = store.get("queue-1")
    assert row is not None and row.state == PENDING and row.attempts == 0


def test_scheduler_claims_admitted_row_when_wiring_installed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # The accepted case: an admitted row passes the scheduler's provenance
    # gate and is claimed (the non-canonical executor is then stopped by
    # the existing executor-identity guard, which is unchanged behaviour).
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = _enqueue_row(store, now=datetime.now(UTC))
    wiring = _wiring()
    assert wiring.admit(entry) is not None
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", wiring)
    calls: list[str] = []
    report = BatchScheduler(JobFacade(store)).run_pending(_counting_executor(calls))
    assert report.attempted == 1
    row = store.get("queue-1")
    assert row is not None and row.attempts == 1  # claimed: the gate passed
    assert calls == []  # execution itself stays behind the identity guard


def test_scheduler_blocks_tampered_record(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = _enqueue_row(store, now=datetime.now(UTC))
    wiring = _wiring()
    assert wiring.admit(entry) is not None
    binding = wiring.registry_binding("queue-1")
    assert binding is not None
    signed, reference = binding
    tampered = replace(signed, signature="0" * len(signed.signature))
    wiring._registry["queue-1"] = (tampered, reference)
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", wiring)
    calls: list[str] = []
    BatchScheduler(JobFacade(store)).run_pending(_counting_executor(calls))
    assert calls == []
    row = store.get("queue-1")
    assert row is not None and row.state == PENDING and row.attempts == 0


def test_scheduler_without_wiring_is_unchanged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # No wiring installed: the scheduler supplies None and behaviour is
    # byte-identical to pre-closure (no new default grant, no new refusal).
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", None)
    store = QueueStore(tmp_path / "queue.sqlite3")
    _enqueue_row(store, now=datetime.now(UTC))
    calls: list[str] = []
    report = BatchScheduler(JobFacade(store)).run_pending(_counting_executor(calls))
    assert report.attempted == 1
    row = store.get("queue-1")
    # Claimed by the static pair check, as before; execution still stopped
    # by the executor-identity guard.
    assert row is not None and row.attempts == 1
    assert calls == []


# --- Gap 2: the jobs-facade admission hook ------------------------------------


def test_jobs_facade_submit_signs_and_binds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    wiring = _wiring()
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", wiring)
    authority_store = _FakePostgresAuthority()
    result = JobFacade(store).submit(
        idempotency_key="job-key",
        scope="scope-1",
        body=BODY,
        execution_scope="ordinary",
        authority_store=authority_store,
        authority_identity=_IDENTITY,
        now=FIXED_TIME,
    )
    assert result.accepted
    assert result.job is not None
    queue_id = result.job.job_id
    binding = wiring.registry_binding(queue_id)
    assert binding is not None
    signed, _reference = binding
    assert signed.record.queue_id == queue_id
    entry = store.get(queue_id)
    assert entry is not None
    assert wiring.verify_entry(entry).status == "verified"


def test_jobs_facade_submit_refuses_when_signer_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    wiring = _wiring(signer_available=False)
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", wiring)
    authority_store = _FakePostgresAuthority()
    result = JobFacade(store).submit(
        idempotency_key="job-key",
        scope="scope-1",
        body=BODY,
        execution_scope="ordinary",
        authority_store=authority_store,
        authority_identity=_IDENTITY,
        now=FIXED_TIME,
    )
    # Fail closed: no job is returned, the authority is released, and any
    # row left behind can never be claimed (no registry binding).
    assert not result.accepted
    assert result.refusal is JobRefusal.PROVENANCE_UNAVAILABLE
    assert result.detail == "provenance_unavailable"
    assert len(authority_store.releases) == 1
    for entry in store.entries(state=PENDING):
        assert wiring.verify_entry(entry).status == "not_found"
        assert wiring.registry_binding(entry.queue_id) is None


def test_jobs_facade_submit_without_wiring_is_unchanged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # No wiring installed: submit behaves exactly as before Phase 2 —
    # accepted, no signing, no new refusal.
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", None)
    store = QueueStore(tmp_path / "queue.sqlite3")
    authority_store = _FakePostgresAuthority()
    result = JobFacade(store).submit(
        idempotency_key="job-key",
        scope="scope-1",
        body=BODY,
        execution_scope="ordinary",
        authority_store=authority_store,
        authority_identity=_IDENTITY,
        now=FIXED_TIME,
    )
    assert result.accepted
    assert result.job is not None
    assert result.job.state is JobState.QUEUED