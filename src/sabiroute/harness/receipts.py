"""SC-T6-08: proof receipts per run.

Every completed task carries a verifiable receipt. A receipt binds the
seat's journal evidence (seq + after_sha256 per write) to the gateway
ledger evidence (usage samples for the run window) under one digest:
``receipt_id = sha256(canonical_json(payload))``. Verification
recomputes the receipt from the *current* journal + ledger and compares
digests field by field — any tampered field fails verification, and a
receipt whose evidence no longer matches is refused, never silently
reconciled.

Consumers (SC-T3-04 completion receipts, SC-T8-07 routing feedback)
reference receipts by id and must treat unverified receipts as
non-evidence: they cannot feed routing feedback.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .telemetry import UsageSample, build_ledger


def _canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

def _digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(payload)).hexdigest()

@dataclass(frozen=True)
class ProofReceipt:
    """One verifiable receipt binding journal + ledger evidence."""

    seat_id: str
    run_id: str
    issued_at: str
    journal: tuple[dict[str, Any], ...]
    ledger: dict[str, Any]
    digest: str = ""
    receipt_id: str = ""

    def payload(self) -> dict[str, Any]:
        return {
            "seat_id": self.seat_id,
            "run_id": self.run_id,
            "issued_at": self.issued_at,
            "journal": list(self.journal),
            "ledger": dict(self.ledger),
        }

    def computed_digest(self) -> str:
        return _digest(self.payload())

    def as_dict(self) -> dict[str, Any]:
        return {**self.payload(), "digest": self.digest,
                "receipt_id": self.receipt_id or self.computed_digest()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProofReceipt:
        return cls(
            seat_id=str(data["seat_id"]), run_id=str(data["run_id"]),
            issued_at=str(data["issued_at"]),
            journal=tuple(dict(r) for r in data.get("journal") or ()),
            ledger=dict(data.get("ledger") or {}),
            digest=str(data.get("digest") or ""),
            receipt_id=str(data.get("receipt_id") or ""),
        )

def journal_evidence(records: Iterable[dict[str, Any]]) -> tuple[dict[str, Any], ...]:
    """Project journal records to the receipt's evidence rows.

    Only identity fields are bound (seq/kind/path/hashes/ts); free-form
    content is never copied into a receipt.
    """
    rows: list[dict[str, Any]] = []
    for record in records:
        rows.append({
            "seq": record.get("seq"),
            "kind": record.get("kind"),
            "relative_path": record.get("relative_path"),
            "before_sha256": record.get("before_sha256"),
            "after_sha256": record.get("after_sha256"),
            "ts": record.get("ts"),
        })
    return tuple(rows)

def ledger_evidence(seat_id: str, samples: Iterable[UsageSample]) -> dict[str, Any]:
    """Project the gateway ledger for one seat to receipt evidence."""
    entry = build_ledger(seat_id, samples)
    return {
        "seat_id": entry.seat_id,
        "request_count": entry.request_count,
        "prompt_tokens": entry.prompt_tokens,
        "completion_tokens": entry.completion_tokens,
        "estimated_cost_usd": str(entry.estimated_cost_usd),
        "provider_reported_cost_usd": str(entry.provider_reported_cost_usd),
        "unknown_cost_count": entry.unknown_cost_count,
        "unknown_token_count": entry.unknown_token_count,
    }

def issue_receipt(
    *,
    seat_id: str,
    run_id: str,
    journal_records: Iterable[dict[str, Any]],
    samples: Iterable[UsageSample],
    issued_at: datetime | str,
) -> ProofReceipt:
    """Issue a receipt binding current journal + ledger evidence."""
    issued = issued_at if isinstance(issued_at, str) else issued_at.isoformat()
    receipt = ProofReceipt(
        seat_id=seat_id, run_id=run_id, issued_at=issued,
        journal=journal_evidence(journal_records),
        ledger=ledger_evidence(seat_id, samples),
    )
    digest = receipt.computed_digest()
    return ProofReceipt(
        seat_id=seat_id, run_id=run_id, issued_at=issued,
        journal=receipt.journal, ledger=receipt.ledger,
        digest=digest, receipt_id=digest,
    )

@dataclass(frozen=True)
class VerificationResult:
    """Outcome of verifying one receipt against current evidence."""

    ok: bool
    receipt_id: str | None
    mismatches: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "receipt_id": self.receipt_id,
                "mismatches": list(self.mismatches)}

def verify_receipt(
    receipt: ProofReceipt,
    *,
    journal_records: Iterable[dict[str, Any]],
    samples: Iterable[UsageSample],
) -> VerificationResult:
    """Recompute from current evidence; any drift fails verification.

    Tamper evidence: the stored digest must match the payload digest,
    and the payload must equal a fresh issue over the current journal +
    ledger for the same seat/run. Divergent evidence short-circuits to
    a mismatch naming the drifted side, never a silent pass.
    """
    mismatches: list[str] = []
    if receipt.digest and receipt.digest != receipt.computed_digest():
        mismatches.append("digest_tampered")
    fresh = issue_receipt(
        seat_id=receipt.seat_id, run_id=receipt.run_id,
        journal_records=journal_records, samples=samples,
        issued_at=receipt.issued_at,
    )
    if fresh.journal != receipt.journal:
        mismatches.append("journal_drift")
    if fresh.ledger != receipt.ledger:
        mismatches.append("ledger_drift")
    return VerificationResult(
        ok=not mismatches,
        receipt_id=receipt.receipt_id or receipt.digest or None,
        mismatches=tuple(mismatches),
    )

def verified_for_feedback(result: VerificationResult) -> bool:
    """SC-T8-07 gate: only verified receipts may feed routing feedback."""
    return bool(result.ok and result.receipt_id)

__all__ = [
    "ProofReceipt",
    "VerificationResult",
    "issue_receipt",
    "journal_evidence",
    "ledger_evidence",
    "verify_receipt",
    "verified_for_feedback",
]
