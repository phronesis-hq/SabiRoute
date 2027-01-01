"""Phase 2 offline provenance call-site wiring (S4-D2-04 / S4R-01 /
IDEM-07AR-01).

This module builds the production call sites that supply the accepted
Phase 0 provenance verifier to the queue drain/replay decision points,
using an offline signer / evidence log / WORM triple. No external
service is involved: real signer key custody (HSM/KMS), a durable
signed-record store and durable evidence/WORM backends are separately
authorized Phase 2b/Phase 3 owner decisions and are NOT implemented or
emulated here.

Fail-closed contract:

* No wiring installed (the default) -> the call sites pass ``None`` and
  behaviour is exactly the pre-Phase-2 behaviour. No new default grants
  authority.
* Wiring installed -> the admission site (``maybe_queue``) signs every
  enqueued ordinary row and binds it to the evidence log and the WORM
  store; the drain site (``commands._queue``) supplies a per-row
  resolving verifier to ``store.drain``/``store.drain_one``/
  ``_replay_entry``. Any absent, invalid, tampered, stale, substituted
  or unavailable record blocks the claim; a blocked row is never
  executed and never falls through to the static origin/scope pair check.

Historical rows have no signed record and are never backfilled: under a
supplied verifier they classify as ``blocked`` (not found), which is the
existing quarantine behaviour extended, not replaced.
"""

from __future__ import annotations

from typing import Any

from ..provenance import (
    AdmissionRecord,
    InMemoryEvidenceLog,
    InMemorySigner,
    InMemoryWormStore,
    OfflineAdmissionVerifier,
    ProvenanceUnavailableError,
    SignedAdmissionRecord,
    VerificationResult,
)

#: Statuses of the evidence-log append that still count as "this record
#: is bound to this queue id". A conflicting append is a refusal.
_ADMITTABLE_APPEND_STATUSES = frozenset({"appended", "duplicate"})
#: Statuses of the WORM write that still count as "the snapshot is
#: immutably held under this reference".
_ADMITTABLE_WRITE_STATUSES = frozenset({"written", "duplicate"})


class _CallSiteVerifier:
    """The verifier object the production drain call site supplies.

    Resolves the signed admission record and WORM object reference per
    queue row from the wiring's in-process registry, then delegates to
    the Phase 0 :class:`OfflineAdmissionVerifier`. A row with no
    registry binding resolves to ``not_found`` and blocks: the verifier
    never falls through to a weaker check.
    """

    def __init__(self, wiring: AdmissionProvenanceWiring) -> None:
        self._wiring = wiring

    def verify(
        self,
        entry: Any,
        signed_record: SignedAdmissionRecord | None = None,
        evidence_object_reference: str | None = None,
    ) -> VerificationResult:
        return self._wiring.verify_entry(entry)


class AdmissionProvenanceWiring:
    """Offline signer + evidence log + WORM store + per-row registry.

    The registry is deliberately in-process only. It is the same
    custody class as the Phase 0 in-memory doubles; making it durable
    requires the schema/migration authorization recorded as a pending
    owner decision (Phase 2b). After a process restart every row
    resolves to ``not_found`` and is blocked until such persistence
    exists — fail closed, never inferred.
    """

    def __init__(
        self,
        *,
        secret: bytes,
        key_id: str = "phase2-offline-key-v1",
        signer_available: bool = True,
        evidence_available: bool = True,
        worm_available: bool = True,
    ) -> None:
        self._signer = InMemorySigner(secret=secret, key_id=key_id, available=signer_available)
        self._evidence_log = InMemoryEvidenceLog(available=evidence_available)
        self._worm_store = InMemoryWormStore(available=worm_available)
        self._verifier = OfflineAdmissionVerifier(
            signer=self._signer,
            evidence_log=self._evidence_log,
            worm_store=self._worm_store,
        )
        self._registry: dict[str, tuple[SignedAdmissionRecord, str]] = {}
        self._call_site_verifier = _CallSiteVerifier(self)

    @property
    def call_site_verifier(self) -> _CallSiteVerifier:
        """The object the drain call site passes as ``provenance_verifier``."""
        return self._call_site_verifier

    def admit(self, entry: Any) -> str | None:
        """Bind one enqueued row: sign, append to the evidence log, write
        the immutable WORM snapshot, register the binding.

        Returns the WORM reference on success. Returns ``None`` on any
        refusal (unavailable component, conflicting binding, write
        failure): the row keeps no registry entry, so a supplied
        verifier blocks it at drain time. Never raises.
        """
        try:
            record = AdmissionRecord.from_entry(entry)
            signed = self._signer.sign(record)
        except ProvenanceUnavailableError:
            return None
        appended = self._evidence_log.append(signed)
        if appended.status not in _ADMITTABLE_APPEND_STATUSES:
            return None
        write = self._worm_store.write_immutable(record.canonical_json.encode("utf-8"))
        if write.status not in _ADMITTABLE_WRITE_STATUSES or write.reference is None:
            return None
        self._registry[record.queue_id] = (signed, write.reference)
        return write.reference

    def verify_entry(self, entry: Any) -> VerificationResult:
        queue_id = str(getattr(entry, "queue_id", ""))
        bound = self._registry.get(queue_id)
        if bound is None:
            return VerificationResult("not_found", "signed_admission_record_missing")
        signed, reference = bound
        return self._verifier.verify(entry, signed, reference)

    def registry_binding(self, queue_id: str) -> tuple[SignedAdmissionRecord, str] | None:
        """The current binding for a queue id (test/inspection hook)."""
        return self._registry.get(queue_id)


_INSTALLED: AdmissionProvenanceWiring | None = None


def install_offline_provenance_wiring(**kwargs: Any) -> AdmissionProvenanceWiring:
    """Construct the offline wiring and make it the installed one.

    The installation is explicit code, not configuration and not a
    default: with nothing installed the call sites behave exactly as
    before Phase 2. Real key custody remains a Phase 2b/Phase 3 owner
    decision; this factory accepts only the offline secret.
    """
    global _INSTALLED
    wiring = AdmissionProvenanceWiring(**kwargs)
    _INSTALLED = wiring
    return wiring


def current_provenance_wiring() -> AdmissionProvenanceWiring | None:
    """The installed wiring, or ``None`` (the default: nothing supplied)."""
    return _INSTALLED
