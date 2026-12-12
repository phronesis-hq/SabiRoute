"""SC-T6-08: proof receipts per run — journal + ledger binding.

Proof bar: a receipt verifies against journal + gateway ledger; any
tampered field fails verification; unverified outcomes cannot feed
routing feedback (verified_for_feedback gate).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

from sabiroute.harness.receipts import (
    issue_receipt,
    verified_for_feedback,
    verify_receipt,
)
from sabiroute.harness.telemetry import UsageSample


def _journal() -> list[dict]:
    return [
        {"seq": 1, "kind": "write", "relative_path": "a.py",
         "before_sha256": None, "after_sha256": "aa" * 32,
         "ts": "2026-12-12T10:00:00+00:00", "content": "never bound"},
        {"seq": 2, "kind": "write", "relative_path": "b.py",
         "before_sha256": "aa" * 32, "after_sha256": "bb" * 32,
         "ts": "2026-12-12T10:01:00+00:00"},
    ]

def _samples() -> list[UsageSample]:
    return [
        UsageSample(seat_id="seat-1", request_id="r1",
                    at=datetime(2026, 12, 12, 10, 2, tzinfo=UTC),
                    prompt_tokens=10, completion_tokens=5,
                    cost_source="estimate", cost_usd=Decimal("0.01")),
        UsageSample(seat_id="seat-1", request_id="r2",
                    at=datetime(2026, 12, 12, 10, 3, tzinfo=UTC),
                    prompt_tokens=7, completion_tokens=3,
                    cost_source="estimate", cost_usd=Decimal("0.005")),
    ]

def _issue():
    return issue_receipt(
        seat_id="seat-1", run_id="run-1",
        journal_records=_journal(), samples=_samples(),
        issued_at=datetime(2026, 12, 12, 10, 5, tzinfo=UTC),
    )

def test_receipt_verifies_against_journal_and_ledger() -> None:
    receipt = _issue()
    assert receipt.receipt_id == receipt.digest
    assert len(receipt.receipt_id) == 64
    result = verify_receipt(receipt, journal_records=_journal(), samples=_samples())
    assert result.ok is True
    assert result.mismatches == ()
    assert verified_for_feedback(result) is True

def test_receipt_never_binds_freeform_content() -> None:
    receipt = _issue()
    assert "content" not in str(receipt.as_dict())

def test_tampered_journal_field_fails() -> None:
    receipt = _issue()
    tampered = _journal()
    tampered[0] = dict(tampered[0], after_sha256="ff" * 32)
    result = verify_receipt(receipt, journal_records=tampered, samples=_samples())
    assert result.ok is False
    assert "journal_drift" in result.mismatches
    assert verified_for_feedback(result) is False

def test_tampered_ledger_field_fails() -> None:
    receipt = _issue()
    samples = _samples() + [
        UsageSample(seat_id="seat-1", request_id="r3",
                    at=datetime(2026, 12, 12, 10, 4, tzinfo=UTC),
                    prompt_tokens=1, completion_tokens=1)
    ]
    result = verify_receipt(receipt, journal_records=_journal(), samples=samples)
    assert result.ok is False
    assert "ledger_drift" in result.mismatches

def test_tampered_digest_fails() -> None:
    receipt = _issue()
    forged = replace(receipt, digest="0" * 64, receipt_id="0" * 64)
    result = verify_receipt(forged, journal_records=_journal(), samples=_samples())
    assert result.ok is False
    assert "digest_tampered" in result.mismatches
    assert verified_for_feedback(result) is False

def test_appended_journal_record_fails() -> None:
    receipt = _issue()
    grown = _journal() + [{"seq": 3, "kind": "write", "relative_path": "c.py",
                           "before_sha256": None, "after_sha256": "cc" * 32,
                           "ts": "2026-12-12T10:06:00+00:00"}]
    result = verify_receipt(receipt, journal_records=grown, samples=_samples())
    assert result.ok is False and "journal_drift" in result.mismatches

def test_receipt_round_trips_through_dict() -> None:
    from sabiroute.harness.receipts import ProofReceipt

    receipt = _issue()
    restored = ProofReceipt.from_dict(receipt.as_dict())
    result = verify_receipt(restored, journal_records=_journal(), samples=_samples())
    assert result.ok is True
    assert restored.receipt_id == receipt.receipt_id

def test_unverified_never_feeds_feedback() -> None:
    receipt = _issue()
    result = verify_receipt(receipt, journal_records=[], samples=[])
    assert result.ok is False
    assert verified_for_feedback(result) is False
