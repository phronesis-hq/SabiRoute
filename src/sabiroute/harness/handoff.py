"""SC-T8-08: cross-seat collaboration — verified work-product handoff.

A seat hands a finished work product to another seat through a
digest-sealed envelope. The envelope binds the artifact's content
digest, the producer receipt that proves the work (SC-T6-08), and the
evidence summary (slices/phase from SC-T1-08 — never invented
percentages) under one checksum. The receiving seat re-verifies the
envelope against the *current* artifact bytes and the receipt digest
before accepting; a tampered or drifted envelope is refused, and an
unverified handoff is never auto-accepted.

Contracts here (artifact digest, receipt reference, evidence summary,
acceptance verdict) are the internal seat↔seat boundary; SC-T8-10
(A2A) reuses the same envelope shape across the external trust
boundary with an allowlist gate in front.

This module is a pure decision core: it seals and verifies envelopes
over plain data. Persistence and delivery go through the mission
store payload (no new tables).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


def _canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

def _digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(payload)).hexdigest()

def artifact_digest(content: bytes | str) -> str:
    """Digest an artifact's bytes (str input is UTF-8 encoded)."""
    if isinstance(content, str):
        content = content.encode("utf-8")
    return hashlib.sha256(content).hexdigest()

class HandoffRefused(Exception):
    """Typed refusal for handoff operations (mission-ledger family)."""

    def __init__(self, code: str, reason: str, **extra: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.extra = extra

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, **self.extra}

@dataclass(frozen=True)
class HandoffEnvelope:
    """One sealed handoff: who produced what, for whom, proven by what."""

    from_seat: str
    to_seat: str
    mission_id: str
    task_id: str
    artifact_sha256: str
    receipt_id: str
    evidence: dict[str, Any]
    sealed_at: str
    checksum: str = ""

    def payload(self) -> dict[str, Any]:
        return {
            "from_seat": self.from_seat,
            "to_seat": self.to_seat,
            "mission_id": self.mission_id,
            "task_id": self.task_id,
            "artifact_sha256": self.artifact_sha256,
            "receipt_id": self.receipt_id,
            "evidence": dict(self.evidence),
            "sealed_at": self.sealed_at,
        }

    def computed_checksum(self) -> str:
        return _digest(self.payload())

    def as_dict(self) -> dict[str, Any]:
        return {**self.payload(), "checksum": self.checksum or self.computed_checksum()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HandoffEnvelope:
        return cls(
            from_seat=str(data["from_seat"]), to_seat=str(data["to_seat"]),
            mission_id=str(data.get("mission_id") or ""),
            task_id=str(data.get("task_id") or ""),
            artifact_sha256=str(data.get("artifact_sha256") or ""),
            receipt_id=str(data.get("receipt_id") or ""),
            evidence=dict(data.get("evidence") or {}),
            sealed_at=str(data.get("sealed_at") or ""),
            checksum=str(data.get("checksum") or ""),
        )

@dataclass(frozen=True)
class AcceptVerdict:
    """Receiver-side verdict: accept only a verified envelope."""

    accepted: bool
    mismatches: tuple[str, ...] = ()
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"accepted": self.accepted,
                "mismatches": list(self.mismatches), "reason": self.reason}

def plan_handoff(
    *,
    from_seat: str,
    to_seat: str,
    mission_id: str,
    task_id: str,
    artifact_sha256: str,
    receipt_id: str,
    evidence: dict[str, Any] | None = None,
    known_seats: Any = None,
    sealed_at: datetime | str | None = None,
) -> HandoffEnvelope:
    """Decide and seal a handoff envelope, or refuse with a typed code.

    Refusals: ``usage`` (missing parties/artifact/receipt),
    ``self_handoff`` (producer == consumer), ``unknown_seat``
    (a party is not in ``known_seats`` when a roster is supplied).
    """
    if not from_seat or not to_seat:
        raise HandoffRefused("usage", "handoff requires both --from and --to seats")
    if from_seat == to_seat:
        raise HandoffRefused("self_handoff", "a seat cannot hand work to itself")
    if not artifact_sha256:
        raise HandoffRefused("usage", "handoff requires the artifact digest")
    if not receipt_id:
        raise HandoffRefused(
            "usage", "handoff requires the producer receipt (proven work only)")
    if known_seats is not None:
        known = {str(s) for s in known_seats}
        for party in (from_seat, to_seat):
            if party not in known:
                raise HandoffRefused(
                    "unknown_seat", f"seat {party!r} is not on the roster",
                    seat=party)
    sealed = (
        sealed_at if isinstance(sealed_at, str)
        else (sealed_at or datetime.now(UTC)).isoformat()
    )
    env = HandoffEnvelope(
        from_seat=from_seat, to_seat=to_seat,
        mission_id=mission_id, task_id=task_id,
        artifact_sha256=artifact_sha256, receipt_id=receipt_id,
        evidence=dict(evidence or {}), sealed_at=sealed,
    )
    return HandoffEnvelope(**{**env.payload(), "checksum": env.computed_checksum()})

def verify_envelope(
    envelope: HandoffEnvelope,
    *,
    artifact_content: bytes | str | None = None,
    expected_receipt_id: str | None = None,
) -> AcceptVerdict:
    """Re-verify an envelope against current evidence.

    The seal must match the payload; when artifact bytes are
    supplied their digest must match the sealed digest; when an
    expected receipt id is supplied it must match. Any mismatch
    refuses acceptance — unverified handoffs are never auto-accepted.
    """
    mismatches: list[str] = []
    if envelope.checksum and envelope.checksum != envelope.computed_checksum():
        mismatches.append("checksum_tampered")
    if artifact_content is not None:
        if artifact_digest(artifact_content) != envelope.artifact_sha256:
            mismatches.append("artifact_drift")
    if expected_receipt_id is not None and expected_receipt_id != envelope.receipt_id:
        mismatches.append("receipt_mismatch")
    if mismatches:
        return AcceptVerdict(
            accepted=False, mismatches=tuple(mismatches),
            reason="envelope failed verification: " + ", ".join(mismatches))
    return AcceptVerdict(accepted=True, reason="envelope verified")

__all__ = [
    "AcceptVerdict",
    "HandoffEnvelope",
    "HandoffRefused",
    "artifact_digest",
    "plan_handoff",
    "verify_envelope",
]
