from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from sabiroute.commands import _replay_entry
from sabiroute.idempotency import payload_fingerprint
from sabiroute.provenance import (
    PHASE0_PROTOCOL_VERSION,
    AdmissionRecord,
    InMemoryEvidenceLog,
    InMemorySigner,
    InMemoryWormStore,
    OfflineAdmissionVerifier,
    ProvenanceUnavailableError,
    SignedAdmissionRecord,
)
from sabiroute.queue.store import QueueEntry

FIXED_TIME = datetime(2026, 12, 31, tzinfo=UTC)
FAKE_SECRET = b"phase0-offline-test-key"


def _entry(*, queue_id: str = "queue-1", body_sha256: str | None = None) -> QueueEntry:
    body = {"model": "default", "messages": [{"role": "user", "content": "ok"}]}
    stored = json.dumps(body, sort_keys=True, default=str)
    digest = body_sha256 or __import__("hashlib").sha256(stored.encode()).hexdigest()
    return QueueEntry(
        queue_id=queue_id,
        idempotency_key="idem-key",
        client_scope="scope-1",
        body_sha256=digest,
        body=stored,
        enqueued_at="2026-12-31T00:00:00+00:00",
        expires_at="2099-12-31T00:00:00+00:00",
        attempts=0,
        last_error_class=None,
        state="pending",
        execution_scope="ordinary",
        admission_origin="ordinary_completion_v1",
        authority_operation_id="operation-1",
        authority_owner="owner-1",
        authority_lease_id="lease-1",
        authority_generation=1,
        authority_organisation_id="organisation-1",
        authority_workspace_id="workspace-1",
        authority_key_lineage_id="lineage-1",
        authority_authenticated_key_id="key-1",
        authority_fingerprint=payload_fingerprint(body),
    )


def _signed(entry: QueueEntry, signer: InMemorySigner) -> SignedAdmissionRecord:
    record = AdmissionRecord.from_entry(
        entry,
        queue_protocol_version=PHASE0_PROTOCOL_VERSION,
        admitted_at=FIXED_TIME,
    )
    return signer.sign(record)


def _offline(
    entry: QueueEntry,
    *,
    signer_available: bool = True,
    log_available: bool = True,
    worm_available: bool = True,
) -> tuple[
    InMemorySigner,
    InMemoryEvidenceLog,
    InMemoryWormStore,
    SignedAdmissionRecord,
    OfflineAdmissionVerifier,
]:
    signer = InMemorySigner(secret=FAKE_SECRET, available=signer_available)
    log = InMemoryEvidenceLog(available=log_available)
    worm = InMemoryWormStore(available=worm_available)
    signed = _signed(entry, signer)
    if log_available:
        assert log.append(signed).status == "appended"
    verifier = OfflineAdmissionVerifier(
        signer=signer,
        evidence_log=log,
        worm_store=worm,
    )
    return signer, log, worm, signed, verifier


def _worm_reference(
    worm: InMemoryWormStore, signed: SignedAdmissionRecord
) -> str:
    write = worm.write_immutable(signed.record.canonical_json.encode())
    assert write.reference is not None
    return write.reference


def test_valid_signature_and_missing_invalid_signature() -> None:
    entry = _entry()
    _, _, worm, signed, verifier = _offline(entry)
    reference = _worm_reference(worm, signed)
    assert verifier.verify(entry, signed, reference).status == "verified"
    assert verifier.verify(entry, replace(signed, signature=""), reference).status == "invalid"
    assert verifier.verify(entry, replace(signed, signature="bad"), reference).status == "invalid"
    assert verifier.verify(entry, None, reference).status == "not_found"
    assert verifier.verify(entry, signed).status == "not_found"


def test_tampered_record_field_is_invalid() -> None:
    entry = _entry()
    _, _, worm, signed, verifier = _offline(entry)
    reference = _worm_reference(worm, signed)
    tampered = replace(signed, record=replace(signed.record, body_sha256="tampered"))
    assert verifier.verify(entry, tampered, reference).status == "invalid"


def test_record_type_and_protocol_version_are_enforced() -> None:
    entry = _entry()
    signer = InMemorySigner(secret=FAKE_SECRET)
    log = InMemoryEvidenceLog()
    worm = InMemoryWormStore()
    invalid_type = replace(
        AdmissionRecord.from_entry(entry, admitted_at=FIXED_TIME),
        record_type="other_record",
    )
    signed_invalid_type = signer.sign(invalid_type)
    assert log.append(signed_invalid_type).status == "appended"
    type_reference = _worm_reference(worm, signed_invalid_type)
    verifier = OfflineAdmissionVerifier(
        signer=signer,
        evidence_log=log,
        worm_store=worm,
    )
    assert verifier.verify(entry, signed_invalid_type, type_reference).status == "invalid"

    old_protocol = "legacy-protocol-v0"
    old_signer = InMemorySigner(secret=FAKE_SECRET, protocol_version=old_protocol)
    old_record = AdmissionRecord.from_entry(
        entry,
        queue_protocol_version=old_protocol,
        admitted_at=FIXED_TIME,
    )
    signed_old_protocol = old_signer.sign(old_record)
    old_log = InMemoryEvidenceLog()
    old_worm = InMemoryWormStore()
    assert old_log.append(signed_old_protocol).status == "appended"
    old_reference = _worm_reference(old_worm, signed_old_protocol)
    old_verifier = OfflineAdmissionVerifier(
        signer=old_signer,
        evidence_log=old_log,
        worm_store=old_worm,
    )
    assert (
        old_verifier.verify(entry, signed_old_protocol, old_reference).status
        == "conflict"
    )


def test_signed_record_must_match_current_origin_scope_body_and_authority() -> None:
    entry = _entry()
    _, _, worm, signed, verifier = _offline(entry)
    reference = _worm_reference(worm, signed)
    changed_entries = (
        ("admission_origin", replace(entry, admission_origin="different_origin")),
        ("execution_scope", replace(entry, execution_scope="admin_unkeyed")),
        ("body_sha256", replace(entry, body_sha256="f" * 64)),
        ("authority_owner", replace(entry, authority_owner="different_owner")),
        ("authority_generation", replace(entry, authority_generation=2)),
    )

    for field_name, changed_entry in changed_entries:
        result = verifier.verify(changed_entry, signed, reference)
        assert result.status == "conflict"
        assert result.reason == f"{field_name}_mismatch"


def test_substituted_queue_id_is_conflict() -> None:
    entry = _entry(queue_id="queue-1")
    signer = InMemorySigner(secret=FAKE_SECRET)
    log = InMemoryEvidenceLog()
    worm = InMemoryWormStore()
    signed_original = _signed(entry, signer)
    assert log.append(signed_original).status == "appended"
    reference = _worm_reference(worm, signed_original)
    substituted_entry = _entry(queue_id="queue-2")
    signed_substitute = _signed(substituted_entry, signer)
    verifier = OfflineAdmissionVerifier(
        signer=signer,
        evidence_log=log,
        worm_store=worm,
    )
    assert verifier.verify(entry, signed_substitute, reference).status == "conflict"


def test_stale_and_duplicate_binding_are_conflict_or_duplicate() -> None:
    entry = _entry()
    signer = InMemorySigner(secret=FAKE_SECRET)
    log = InMemoryEvidenceLog()
    worm = InMemoryWormStore()
    signed = _signed(entry, signer)
    assert log.append(signed).status == "appended"
    reference = _worm_reference(worm, signed)
    assert log.append(signed).status == "duplicate"

    stale_record = replace(
        signed.record,
        body_sha256="old-body-digest",
        admitted_at="2026-12-30T00:00:00+00:00",
    )
    stale_signed = signer.sign(stale_record)
    assert log.append(stale_signed).status == "conflict"
    different_queue = _signed(_entry(queue_id="queue-2"), signer)
    reused_digest = replace(
        different_queue,
        canonical_record_digest=signed.canonical_record_digest,
    )
    assert log.append(reused_digest).status == "conflict"

    stale_verifier = OfflineAdmissionVerifier(
        signer=signer,
        evidence_log=log,
        worm_store=worm,
    )
    assert stale_verifier.verify(entry, stale_signed, reference).status == "conflict"


def test_unavailable_signer_log_and_worm_fail_closed() -> None:
    entry = _entry()
    signer, log, worm, signed, verifier = _offline(entry)
    reference = _worm_reference(worm, signed)
    signer.available = False
    assert verifier.verify(entry, signed, reference).status == "unavailable"

    signer.available = True
    log.available = False
    assert verifier.verify(entry, signed, reference).status == "unavailable"

    log.available = True
    worm.available = False
    write = worm.write_immutable(signed.record.canonical_json.encode())
    assert write.status == "unavailable"
    assert verifier.verify(entry, signed, reference).status == "unavailable"


def test_unavailable_signer_raises_typed_unavailable_error() -> None:
    entry = _entry()
    signer = InMemorySigner(secret=FAKE_SECRET, available=False)
    record = AdmissionRecord.from_entry(entry, admitted_at=FIXED_TIME)

    with pytest.raises(ProvenanceUnavailableError) as exc_info:
        signer.sign(record)
    assert exc_info.value.status == "unavailable"
    assert exc_info.value.component == "signer"


def test_historical_row_without_external_record_is_quarantined() -> None:
    entry = _entry()
    _, _, _, _, verifier = _offline(entry)
    from sabiroute.queue.eligibility import is_replay_eligible

    assert not is_replay_eligible(
        entry,
        provenance_verifier=verifier,
        signed_admission_record=None,
    )


def test_postgresql_authority_absence_interaction_fails_closed(
    monkeypatch: Any,
) -> None:
    entry = _entry()
    _, _, worm, signed, verifier = _offline(entry)
    reference = _worm_reference(worm, signed)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    calls = 0

    class Client:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: Client(),
    )
    assert not _replay_entry(
        entry,
        authority_store=None,
        provenance_verifier=verifier,
        signed_admission_record=signed,
        evidence_object_reference=reference,
    )
    assert calls == 0


def test_direct_replay_with_invalid_signature_is_refused(monkeypatch: Any) -> None:
    entry = _entry()
    _, _, worm, signed, verifier = _offline(entry)
    reference = _worm_reference(worm, signed)
    bad = replace(signed, signature="bad")
    calls = 0

    class Client:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: Client(),
    )
    assert not _replay_entry(
        entry,
        authority_store=object(),
        provenance_verifier=verifier,
        signed_admission_record=bad,
        evidence_object_reference=reference,
    )
    assert calls == 0


def test_direct_replay_with_unavailable_worm_is_refused(monkeypatch: Any) -> None:
    entry = _entry()
    _, _, worm, signed, verifier = _offline(entry)
    reference = _worm_reference(worm, signed)
    worm.available = False
    calls = 0

    class Client:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: Client(),
    )
    assert not _replay_entry(
        entry,
        authority_store=object(),
        provenance_verifier=verifier,
        signed_admission_record=signed,
        evidence_object_reference=reference,
    )
    assert calls == 0


def test_valid_verifier_and_fake_authority_preserve_ordinary_replay(
    monkeypatch: Any,
) -> None:
    entry = _entry()
    _, _, worm, signed, verifier = _offline(entry)
    write = worm.write_immutable(signed.record.canonical_json.encode())
    assert write.status == "written"
    calls = 0

    class Authority:
        durable = True

        def ready(self) -> bool:
            return True

        def claim_queue_authority(self, **_kwargs: Any) -> tuple[str, dict[str, Any]]:
            return "claimed", {
                "operation_id": "operation-1",
                "reservation_owner": "owner-1",
                "lease_id": "lease-1",
                "fencing_generation": 1,
            }

        def authorize_queue_invocation(self, **_kwargs: Any) -> bool:
            return True

        def complete(self, *_args: Any, **_kwargs: Any) -> bool:
            return True

    class Client:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: Client(),
    )
    assert _replay_entry(
        entry,
        authority_store=Authority(),
        provenance_verifier=verifier,
        signed_admission_record=signed,
        evidence_object_reference=write.reference,
    )
    assert calls == 1


def test_worm_write_read_and_hash_verify() -> None:
    entry = _entry()
    _, _, worm, signed, _ = _offline(entry)
    snapshot = signed.record.canonical_json.encode()
    write = worm.write_immutable(snapshot)
    assert write.status == "written"
    assert write.reference is not None
    assert worm.read(write.reference).status == "verified"
    assert worm.verify_object_hash(
        write.reference,
        signed.canonical_record_digest,
    ).status == "verified"
