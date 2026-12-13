"""SC-T8-10: A2A handoff/fronting — delegate across the external boundary.

SC-T8-08 sealed the internal seat↔seat envelope. A2A crosses a
different trust boundary: the counterparty is an outside agent, not
a roster seat, so an envelope alone proves nothing about *who* sent
it. This core puts an allowlist gate in front of the same envelope
shape:

1. the peer must be allowlisted (``A2ASettings.peers``) — a
   non-allowlisted peer is refused by name before any task is
   recorded or any envelope sealed;
2. the allowlisted peer receives the task and returns an artifact;
3. the result is recorded with provenance (peer identity, artifact
   digest, receipt reference, timestamps) as a T8-08 envelope whose
   stored state is ``unaccepted`` — delegation never auto-accepts.
   Acceptance stays the existing ``seat handoff accept`` path,
   which re-verifies checksum + artifact bytes + receipt.

Peer URLs stay config-only (the ACP rule, D-15-E): a caller may name
a peer, never supply an address. Unknown/absent evidence is never
rendered as a result: a peer answer without artifact bytes records
no digest and refuses at seal time.

Pure decision core over plain data; persistence goes through the
mission store payload (no new tables), exactly like SC-T8-08.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from .handoff import (
    HandoffEnvelope,
    HandoffRefused,
    artifact_digest,
    plan_handoff,
    verify_envelope,
)


def _digest(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

class A2ARefused(Exception):
    """Typed refusal for A2A delegation (mission-ledger family)."""

    def __init__(self, code: str, reason: str, **extra: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.extra = extra

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, **self.extra}

@dataclass(frozen=True)
class PeerResult:
    """What an allowlisted peer returned, recorded verbatim."""

    peer: str
    artifact_sha256: str
    receipt_id: str
    evidence: dict[str, Any]
    returned_at: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "peer": self.peer,
            "artifact_sha256": self.artifact_sha256,
            "receipt_id": self.receipt_id,
            "evidence": dict(self.evidence),
            "returned_at": self.returned_at,
        }

@dataclass(frozen=True)
class DelegationRecord:
    """One delegation: provenance + sealed envelope, never auto-accepted."""

    peer: str
    mission_id: str
    task_id: str
    delegated_at: str
    result: PeerResult
    envelope: HandoffEnvelope
    state: str = "unaccepted"

    @property
    def delegation_id(self) -> str:
        return _digest({
            "peer": self.peer, "mission_id": self.mission_id,
            "task_id": self.task_id, "delegated_at": self.delegated_at,
            "artifact_sha256": self.result.artifact_sha256,
            "checksum": self.envelope.checksum,
        })

    def as_dict(self) -> dict[str, Any]:
        return {
            "delegation_id": self.delegation_id,
            "peer": self.peer,
            "mission_id": self.mission_id,
            "task_id": self.task_id,
            "delegated_at": self.delegated_at,
            "state": self.state,
            "result": self.result.as_dict(),
            "envelope": self.envelope.as_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DelegationRecord:
        result = data.get("result") or {}
        return cls(
            peer=str(data["peer"]),
            mission_id=str(data.get("mission_id") or ""),
            task_id=str(data.get("task_id") or ""),
            delegated_at=str(data.get("delegated_at") or ""),
            result=PeerResult(
                peer=str(result.get("peer") or data["peer"]),
                artifact_sha256=str(result.get("artifact_sha256") or ""),
                receipt_id=str(result.get("receipt_id") or ""),
                evidence=dict(result.get("evidence") or {}),
                returned_at=str(result.get("returned_at") or ""),
            ),
            envelope=HandoffEnvelope.from_dict(data.get("envelope") or {}),
            state=str(data.get("state") or "unaccepted"),
        )

def plan_delegation(
    *,
    peer: str,
    allowlisted_peers: Any,
    from_seat: str,
    mission_id: str,
    task_id: str,
    artifact_content: bytes | str | None,
    receipt_id: str,
    evidence: dict[str, Any] | None = None,
    delegated_at: datetime | str | None = None,
) -> DelegationRecord:
    """Gate-check a delegation and seal its provenance envelope.

    Refusals (typed): ``usage`` (no peer, no artifact bytes, no
    receipt — unproven work), ``peer_not_allowlisted`` (the gate:
    refused by name before anything is recorded),
    ``self_handoff`` surfaces from the envelope planner when the
    delegating seat names itself as the peer counterparty.
    The record is always ``unaccepted``.
    """
    if not peer:
        raise A2ARefused("usage", "delegation requires --peer <name>")
    allowed = {str(p) for p in (allowlisted_peers or ())}
    if peer not in allowed:
        raise A2ARefused(
            "peer_not_allowlisted",
            f"A2A peer {peer!r} is not allowlisted; refusing before "
            "recording anything (allowlisted peers are named in config)",
            peer=peer,
        )
    if artifact_content is None:
        raise A2ARefused(
            "usage",
            "delegation requires the peer's artifact bytes; a result "
            "without an artifact is not evidence")
    if not receipt_id:
        raise A2ARefused(
            "usage",
            "delegation requires the producer receipt (proven work only)")
    stamp = (
        delegated_at if isinstance(delegated_at, str)
        else (delegated_at or datetime.now(UTC)).isoformat()
    )
    digest = artifact_digest(artifact_content)
    try:
        envelope = plan_handoff(
            from_seat=from_seat, to_seat=peer,
            mission_id=mission_id, task_id=task_id,
            artifact_sha256=digest, receipt_id=receipt_id,
            evidence=dict(evidence or {}), sealed_at=stamp,
        )
    except HandoffRefused as exc:
        raise A2ARefused(exc.code, exc.reason) from exc
    verdict = verify_envelope(
        envelope, artifact_content=artifact_content,
        expected_receipt_id=receipt_id)
    if not verdict.accepted:  # defensive: plan just sealed these inputs
        raise A2ARefused("handoff_refused", verdict.reason)
    result = PeerResult(
        peer=peer, artifact_sha256=digest, receipt_id=receipt_id,
        evidence=dict(evidence or {}), returned_at=stamp,
    )
    return DelegationRecord(
        peer=peer, mission_id=mission_id, task_id=task_id,
        delegated_at=stamp, result=result, envelope=envelope,
        state="unaccepted",
    )

__all__ = [
    "A2ARefused",
    "DelegationRecord",
    "PeerResult",
    "plan_delegation",
]
