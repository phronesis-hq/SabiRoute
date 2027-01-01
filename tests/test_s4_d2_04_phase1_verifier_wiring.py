"""Phase 1 wiring regression: the accepted provenance verifier is enforced
at the queue drain/replay decision points when supplied, fails closed when
unavailable, and grants nothing new when omitted (S4-D2-04 / S4R-01 /
IDEM-07AR-01). Pure SQLite + offline fakes, no services.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sabiroute.commands import _replay_entry
from sabiroute.provenance import (
    AdmissionRecord,
    InMemoryEvidenceLog,
    InMemorySigner,
    InMemoryWormStore,
    OfflineAdmissionVerifier,
)
from sabiroute.queue.store import QueueStore

FIXED_TIME = datetime(2026, 12, 31, tzinfo=UTC)
FAKE_SECRET = b"phase1-wiring-test-key"

BODY: dict[str, Any] = {
    "model": "default",
    "messages": [{"role": "user", "content": "ok"}],
}


def _harness(
    tmp_path: Path,
    *,
    queue_id: str = "queue-1",
    signer_available: bool = True,
) -> tuple[QueueStore, Any, OfflineAdmissionVerifier, str]:
    """One ordinary pending row, its verifier and the WORM reference."""
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = store._enqueue(
        idempotency_key="idem-key",
        scope="scope-1",
        body=BODY,
        ttl_hours=24,
        now=FIXED_TIME,
        execution_scope="ordinary",
        admission_origin="ordinary_completion_v1",
        queue_id=queue_id,
    )
    signer = InMemorySigner(secret=FAKE_SECRET, available=signer_available)
    log = InMemoryEvidenceLog()
    worm = InMemoryWormStore()
    reference = ""
    if signer_available:
        signed = signer.sign(AdmissionRecord.from_entry(entry, admitted_at=FIXED_TIME))
        assert log.append(signed).status == "appended"
        write = worm.write_immutable(signed.record.canonical_json.encode())
        assert write.reference is not None
        reference = write.reference
    verifier = OfflineAdmissionVerifier(signer=signer, evidence_log=log, worm_store=worm)
    return store, entry, verifier, reference


def _signed_for(store: QueueStore) -> Any:
    entry = store.get("queue-1")
    assert entry is not None
    signer = InMemorySigner(secret=FAKE_SECRET)
    return signer.sign(AdmissionRecord.from_entry(entry, admitted_at=FIXED_TIME))


def _counting_executor(calls: list[str]) -> Any:
    def executor(entry: Any) -> bool:
        calls.append(str(getattr(entry, "queue_id", "")))
        return True

    return executor


def test_verified_signature_allows_claim(tmp_path: Path) -> None:
    store, _entry, verifier, reference = _harness(tmp_path)
    result = store.drain_one(
        "queue-1",
        _replay_entry,
        now=FIXED_TIME,
        provenance_verifier=verifier,
        signed_admission_record=_signed_for(store),
        evidence_object_reference=reference,
    )
    # The claim passed the gate; replay then fails closed without durable
    # PostgreSQL authority, so the row is retained with one recorded attempt.
    row = store.get("queue-1")
    assert result == "pending"
    assert row is not None and row.attempts == 1


def test_invalid_signature_blocks_claim(tmp_path: Path) -> None:
    store, _entry, verifier, reference = _harness(tmp_path)
    signed = _signed_for(store)
    tampered = replace(signed, signature="0" * len(signed.signature))
    result = store.drain_one(
        "queue-1",
        _replay_entry,
        now=FIXED_TIME,
        provenance_verifier=verifier,
        signed_admission_record=tampered,
        evidence_object_reference=reference,
    )
    row = store.get("queue-1")
    assert result == "pending"
    assert row is not None and row.attempts == 0


def test_missing_record_blocks_claim(tmp_path: Path) -> None:
    store, _entry, verifier, reference = _harness(tmp_path)
    result = store.drain_one(
        "queue-1",
        _replay_entry,
        now=FIXED_TIME,
        provenance_verifier=verifier,
        signed_admission_record=None,
        evidence_object_reference=reference,
    )
    row = store.get("queue-1")
    assert result == "pending"
    assert row is not None and row.attempts == 0


def test_substituted_queue_id_is_rejected(tmp_path: Path) -> None:
    # Sign the record for queue-1 but drain queue-2's row: the record must
    # not authorize a different queue id.
    store, _entry, verifier, reference = _harness(tmp_path)
    other = store._enqueue(
        idempotency_key="idem-key-2",
        scope="scope-1",
        body=BODY,
        ttl_hours=24,
        now=FIXED_TIME,
        execution_scope="ordinary",
        admission_origin="ordinary_completion_v1",
        queue_id="queue-2",
    )
    signed = _signed_for(store)  # bound to queue-1
    result = store.drain_one(
        other.queue_id,
        _replay_entry,
        now=FIXED_TIME,
        provenance_verifier=verifier,
        signed_admission_record=signed,
        evidence_object_reference=reference,
    )
    row = store.get(other.queue_id)
    assert result == "pending"
    assert row is not None and row.attempts == 0


def test_stale_duplicate_binding_is_rejected(tmp_path: Path) -> None:
    # A record whose content differs from the evidence log's first binding
    # for this queue id must not verify.
    store, _entry, verifier, reference = _harness(tmp_path)
    signed = _signed_for(store)
    stale = replace(signed, record=replace(signed.record, body_sha256="f" * 64))
    result = store.drain_one(
        "queue-1",
        _replay_entry,
        now=FIXED_TIME,
        provenance_verifier=verifier,
        signed_admission_record=stale,
        evidence_object_reference=reference,
    )
    row = store.get("queue-1")
    assert result == "pending"
    assert row is not None and row.attempts == 0


def test_unavailable_verifier_fails_closed(tmp_path: Path) -> None:
    store, _entry, _verifier, reference = _harness(tmp_path, signer_available=False)
    result = store.drain_one(
        "queue-1",
        _replay_entry,
        now=FIXED_TIME,
        provenance_verifier=_verifier,
        signed_admission_record=_signed_for(store),
        evidence_object_reference=reference,
    )
    row = store.get("queue-1")
    assert result == "pending"
    assert row is not None and row.attempts == 0


def test_drain_reports_verifier_rejection_without_executing(
    tmp_path: Path,
) -> None:
    store, _entry, verifier, reference = _harness(tmp_path)
    signed = replace(_signed_for(store), signature="0" * 64)
    calls: list[str] = []
    report = store.drain(
        _counting_executor(calls),
        now=FIXED_TIME,
        provenance_verifier=verifier,
        signed_admission_record=signed,
        evidence_object_reference=reference,
    )
    assert report["blocked"] == ["queue-1"]
    assert calls == []
    row = store.get("queue-1")
    assert row is not None and row.state == "pending"


def test_no_verifier_default_grants_nothing_new(tmp_path: Path) -> None:
    # Without a verifier the existing containment behaviour is unchanged:
    # the row is classified replay-eligible by the scope/origin pair check
    # exactly as before this wiring (no new grant, no new bypass).
    store, _entry, _verifier, _reference = _harness(tmp_path)
    report = store.drain(_counting_executor([]), now=FIXED_TIME, dry_run=True)
    assert [row["queue_id"] for row in report["would_replay"]] == ["queue-1"]
    assert report["blocked"] == []
