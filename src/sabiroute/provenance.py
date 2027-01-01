"""Offline Phase 0 contracts for long-term queue admission provenance."""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

PHASE0_PROTOCOL_VERSION = "wp-idem-07a-s4-phase0-v1"
PHASE0_RECORD_TYPE = "queue_admission_v1"


@dataclass(frozen=True, slots=True)
class VerificationResult:
    status: str
    reason: str | None = None


class ProvenanceUnavailableError(RuntimeError):
    def __init__(self, component: str) -> None:
        self.status = "unavailable"
        self.component = component
        super().__init__(f"{component}_unavailable")


@dataclass(frozen=True, slots=True)
class AppendResult:
    status: str
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class WormWriteResult:
    status: str
    reference: str | None = None
    digest: str | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class WormReadResult:
    status: str
    data: bytes | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class AdmissionRecord:
    record_type: str
    queue_id: str
    admission_origin: str
    execution_scope: str
    client_scope: str
    body_sha256: str
    authority_operation_id: str
    authority_owner: str
    authority_lease_id: str
    authority_generation: int
    authority_organisation_id: str
    authority_workspace_id: str
    authority_key_lineage_id: str
    authority_authenticated_key_id: str
    authority_fingerprint: str
    queue_protocol_version: str
    admitted_at: str

    @classmethod
    def from_entry(
        cls,
        entry: Any,
        *,
        queue_protocol_version: str = PHASE0_PROTOCOL_VERSION,
        admitted_at: datetime | None = None,
    ) -> AdmissionRecord:
        moment = admitted_at or datetime.now(UTC)
        return cls(
            record_type=PHASE0_RECORD_TYPE,
            queue_id=str(getattr(entry, "queue_id", "")),
            admission_origin=str(getattr(entry, "admission_origin", "")),
            execution_scope=str(getattr(entry, "execution_scope", "")),
            client_scope=str(getattr(entry, "client_scope", "")),
            body_sha256=str(getattr(entry, "body_sha256", "")),
            authority_operation_id=str(
                getattr(entry, "authority_operation_id", "") or ""
            ),
            authority_owner=str(getattr(entry, "authority_owner", "") or ""),
            authority_lease_id=str(getattr(entry, "authority_lease_id", "") or ""),
            authority_generation=int(
                getattr(entry, "authority_generation", 0) or 0
            ),
            authority_organisation_id=str(
                getattr(entry, "authority_organisation_id", "") or ""
            ),
            authority_workspace_id=str(
                getattr(entry, "authority_workspace_id", "") or ""
            ),
            authority_key_lineage_id=str(
                getattr(entry, "authority_key_lineage_id", "") or ""
            ),
            authority_authenticated_key_id=str(
                getattr(entry, "authority_authenticated_key_id", "") or ""
            ),
            authority_fingerprint=str(
                getattr(entry, "authority_fingerprint", "") or ""
            ),
            queue_protocol_version=queue_protocol_version,
            admitted_at=moment.astimezone(UTC).isoformat(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_type": self.record_type,
            "queue_id": self.queue_id,
            "admission_origin": self.admission_origin,
            "execution_scope": self.execution_scope,
            "client_scope": self.client_scope,
            "body_sha256": self.body_sha256,
            "authority_operation_id": self.authority_operation_id,
            "authority_owner": self.authority_owner,
            "authority_lease_id": self.authority_lease_id,
            "authority_generation": self.authority_generation,
            "authority_organisation_id": self.authority_organisation_id,
            "authority_workspace_id": self.authority_workspace_id,
            "authority_key_lineage_id": self.authority_key_lineage_id,
            "authority_authenticated_key_id": self.authority_authenticated_key_id,
            "authority_fingerprint": self.authority_fingerprint,
            "queue_protocol_version": self.queue_protocol_version,
            "admitted_at": self.admitted_at,
        }

    @property
    def canonical_json(self) -> str:
        return json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":"), default=str
        )

    @property
    def canonical_record_digest(self) -> str:
        return hashlib.sha256(self.canonical_json.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class SignedAdmissionRecord:
    record: AdmissionRecord
    signature: str
    signer_key_id: str
    protocol_version: str
    canonical_record_digest: str

    def to_dict(self) -> dict[str, Any]:
        payload = self.record.to_dict()
        payload.update(
            {
                "signature": self.signature,
                "signer_key_id": self.signer_key_id,
                "protocol_version": self.protocol_version,
                "canonical_record_digest": self.canonical_record_digest,
            }
        )
        return payload


@dataclass(frozen=True, slots=True)
class EvidenceReadResult:
    status: str
    record: SignedAdmissionRecord | None = None
    reason: str | None = None


class Signer(Protocol):
    def sign(self, record: AdmissionRecord) -> SignedAdmissionRecord: ...

    def verify(self, record: SignedAdmissionRecord) -> VerificationResult: ...

    def get_key_id(self) -> str: ...

    def get_protocol_version(self) -> str: ...


class EvidenceLog(Protocol):
    def append(self, record: SignedAdmissionRecord) -> AppendResult: ...

    def verify(self, queue_id: str, evidence_digest: str) -> VerificationResult: ...

    def read(
        self, queue_id: str, evidence_digest: str
    ) -> EvidenceReadResult: ...


class WormStore(Protocol):
    def write_immutable(self, snapshot: bytes) -> WormWriteResult: ...

    def read(self, reference: str) -> WormReadResult: ...

    def verify_object_hash(
        self, reference: str, expected_hash: str
    ) -> VerificationResult: ...


class ProvenanceVerifier(Protocol):
    def verify(
        self,
        entry: Any,
        signed_record: SignedAdmissionRecord | None,
        evidence_object_reference: str | None = None,
    ) -> VerificationResult: ...


class InMemorySigner:
    def __init__(
        self,
        *,
        secret: bytes,
        key_id: str = "phase0-offline-key-v1",
        protocol_version: str = PHASE0_PROTOCOL_VERSION,
        available: bool = True,
    ) -> None:
        self._secret = secret
        self._key_id = key_id
        self._protocol_version = protocol_version
        self.available = available

    def sign(self, record: AdmissionRecord) -> SignedAdmissionRecord:
        if not self.available:
            raise ProvenanceUnavailableError("signer")
        canonical = record.canonical_json
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        signature = hmac.new(
            self._secret, canonical.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return SignedAdmissionRecord(
            record=record,
            signature=signature,
            signer_key_id=self._key_id,
            protocol_version=self._protocol_version,
            canonical_record_digest=digest,
        )

    def verify(self, record: SignedAdmissionRecord) -> VerificationResult:
        if not self.available:
            return VerificationResult("unavailable", "signer_unavailable")
        if not record.signature:
            return VerificationResult("invalid", "missing_signature")
        canonical = record.record.canonical_json
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        if record.canonical_record_digest != digest:
            return VerificationResult("invalid", "canonical_digest_mismatch")
        if record.protocol_version != record.record.queue_protocol_version:
            return VerificationResult("invalid", "protocol_mismatch")
        if record.signer_key_id != self._key_id:
            return VerificationResult("invalid", "signer_key_mismatch")
        expected = hmac.new(
            self._secret, canonical.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(record.signature, expected):
            return VerificationResult("invalid", "signature_mismatch")
        return VerificationResult("verified")

    def get_key_id(self) -> str:
        return self._key_id

    def get_protocol_version(self) -> str:
        return self._protocol_version


class InMemoryEvidenceLog:
    def __init__(self, *, available: bool = True) -> None:
        self.available = available
        self._by_queue: dict[str, SignedAdmissionRecord] = {}
        self._by_digest: dict[str, str] = {}

    def append(self, record: SignedAdmissionRecord) -> AppendResult:
        if not self.available:
            return AppendResult("unavailable", "evidence_log_unavailable")
        queue_id = record.record.queue_id
        digest = record.canonical_record_digest
        existing_queue = self._by_queue.get(queue_id)
        existing_digest = self._by_digest.get(digest)
        if existing_queue is not None and existing_queue.canonical_record_digest != digest:
            return AppendResult("conflict", "queue_id_bound_to_different_record")
        if existing_digest is not None and existing_digest != queue_id:
            return AppendResult("conflict", "digest_bound_to_different_queue_id")
        if existing_queue is not None:
            return AppendResult("duplicate")
        self._by_queue[queue_id] = record
        self._by_digest[digest] = queue_id
        return AppendResult("appended")

    def verify(self, queue_id: str, evidence_digest: str) -> VerificationResult:
        if not self.available:
            return VerificationResult("unavailable", "evidence_log_unavailable")
        record = self._by_queue.get(queue_id)
        if record is None:
            return VerificationResult("not_found")
        if record.canonical_record_digest != evidence_digest:
            return VerificationResult("conflict", "digest_mismatch")
        return VerificationResult("verified")

    def read(
        self, queue_id: str, evidence_digest: str
    ) -> EvidenceReadResult:
        if not self.available:
            return EvidenceReadResult("unavailable", reason="evidence_log_unavailable")
        record = self._by_queue.get(queue_id)
        if record is None:
            return EvidenceReadResult("not_found")
        if record.canonical_record_digest != evidence_digest:
            return EvidenceReadResult("conflict", reason="digest_mismatch")
        return EvidenceReadResult("verified", record=record)


class InMemoryWormStore:
    def __init__(self, *, available: bool = True) -> None:
        self.available = available
        self._objects: dict[str, bytes] = {}

    def write_immutable(self, snapshot: bytes) -> WormWriteResult:
        if not self.available:
            return WormWriteResult("unavailable", reason="worm_store_unavailable")
        digest = hashlib.sha256(snapshot).hexdigest()
        reference = f"worm:{digest}"
        if reference in self._objects:
            return WormWriteResult("duplicate", reference=reference, digest=digest)
        self._objects[reference] = snapshot
        return WormWriteResult("written", reference=reference, digest=digest)

    def read(self, reference: str) -> WormReadResult:
        if not self.available:
            return WormReadResult("unavailable", reason="worm_store_unavailable")
        data = self._objects.get(reference)
        if data is None:
            return WormReadResult("not_found")
        return WormReadResult("verified", data=data)

    def verify_object_hash(
        self, reference: str, expected_hash: str
    ) -> VerificationResult:
        if not self.available:
            return VerificationResult("unavailable", "worm_store_unavailable")
        data = self._objects.get(reference)
        if data is None:
            return VerificationResult("not_found")
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected_hash:
            return VerificationResult("conflict", "object_hash_mismatch")
        return VerificationResult("verified")


class OfflineAdmissionVerifier:
    def __init__(
        self,
        *,
        signer: Signer,
        evidence_log: EvidenceLog,
        worm_store: WormStore,
    ) -> None:
        self._signer = signer
        self._evidence_log = evidence_log
        self._worm_store = worm_store

    def verify(
        self,
        entry: Any,
        signed_record: SignedAdmissionRecord | None,
        evidence_object_reference: str | None = None,
    ) -> VerificationResult:
        if signed_record is None:
            return VerificationResult("not_found", "signed_admission_record_missing")
        try:
            signature_result = self._signer.verify(signed_record)
            if signature_result.status != "verified":
                return signature_result
            signer_protocol_version = self._signer.get_protocol_version()
        except ProvenanceUnavailableError as exc:
            return VerificationResult("unavailable", str(exc))
        record = signed_record.record
        if record.record_type != PHASE0_RECORD_TYPE:
            return VerificationResult("invalid", "record_type_mismatch")
        if record.queue_protocol_version != PHASE0_PROTOCOL_VERSION:
            return VerificationResult("conflict", "protocol_mismatch")
        if signed_record.protocol_version != signer_protocol_version:
            return VerificationResult("conflict", "signer_protocol_mismatch")
        exact_fields = (
            ("queue_id", str(getattr(entry, "queue_id", ""))),
            ("admission_origin", str(getattr(entry, "admission_origin", ""))),
            ("execution_scope", str(getattr(entry, "execution_scope", ""))),
            ("client_scope", str(getattr(entry, "client_scope", ""))),
            ("body_sha256", str(getattr(entry, "body_sha256", ""))),
            (
                "authority_operation_id",
                str(getattr(entry, "authority_operation_id", "") or ""),
            ),
            ("authority_owner", str(getattr(entry, "authority_owner", "") or "")),
            (
                "authority_lease_id",
                str(getattr(entry, "authority_lease_id", "") or ""),
            ),
            (
                "authority_generation",
                int(getattr(entry, "authority_generation", 0) or 0),
            ),
            (
                "authority_organisation_id",
                str(getattr(entry, "authority_organisation_id", "") or ""),
            ),
            (
                "authority_workspace_id",
                str(getattr(entry, "authority_workspace_id", "") or ""),
            ),
            (
                "authority_key_lineage_id",
                str(getattr(entry, "authority_key_lineage_id", "") or ""),
            ),
            (
                "authority_authenticated_key_id",
                str(getattr(entry, "authority_authenticated_key_id", "") or ""),
            ),
            (
                "authority_fingerprint",
                str(getattr(entry, "authority_fingerprint", "") or ""),
            ),
        )
        record_values = record.to_dict()
        for field_name, entry_value in exact_fields:
            if record_values[field_name] != entry_value:
                return VerificationResult("conflict", f"{field_name}_mismatch")
        if record.queue_protocol_version != signed_record.protocol_version:
            return VerificationResult("conflict", "protocol_mismatch")
        try:
            evidence_result = self._evidence_log.verify(
                record.queue_id, signed_record.canonical_record_digest
            )
        except ProvenanceUnavailableError as exc:
            return VerificationResult("unavailable", str(exc))
        if evidence_result.status != "verified":
            return evidence_result
        try:
            read_result = self._evidence_log.read(
                record.queue_id, signed_record.canonical_record_digest
            )
        except ProvenanceUnavailableError as exc:
            return VerificationResult("unavailable", str(exc))
        if read_result.status != "verified" or read_result.record is None:
            return VerificationResult(read_result.status, read_result.reason)
        if read_result.record.to_dict() != signed_record.to_dict():
            return VerificationResult("conflict", "evidence_record_mismatch")
        if evidence_object_reference is None:
            return VerificationResult("not_found", "worm_object_reference_missing")
        try:
            object_result = self._worm_store.verify_object_hash(
                evidence_object_reference,
                signed_record.canonical_record_digest,
            )
        except ProvenanceUnavailableError as exc:
            return VerificationResult("unavailable", str(exc))
        if object_result.status != "verified":
            return object_result
        return VerificationResult("verified")
