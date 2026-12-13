"""SC-T8-07: evidence-driven routing feedback.

Proof bar: verified receipts feed routing outcomes (one outcome row,
idempotent); unverified receipts and divergent-model runs never
record; recorded outcomes trace back to their receipt id.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from sabiroute import outcomes
from sabiroute.decisions import DecisionRecord, write_decision
from sabiroute.harness.feedback import feedback_from_receipt
from sabiroute.harness.receipts import issue_receipt, verify_receipt
from sabiroute.harness.telemetry import UsageSample
from sabiroute.security.store import ensure_schema


@pytest.fixture()
def engine():
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ensure_schema(eng, groups="full")
    yield eng
    eng.dispose()

def _journal() -> list[dict]:
    return [{"seq": 1, "kind": "write", "relative_path": "a.py",
             "before_sha256": None, "after_sha256": "aa" * 32,
             "ts": "2026-12-12T10:00:00+00:00"}]

def _samples() -> list[UsageSample]:
    return [UsageSample(seat_id="seat-1", request_id="r1",
                        at=datetime(2026, 12, 12, 10, 2, tzinfo=UTC),
                        prompt_tokens=10, completion_tokens=5)]

def _verified():
    receipt = issue_receipt(
        seat_id="seat-1", run_id="run-1", journal_records=_journal(),
        samples=_samples(), issued_at=datetime(2026, 12, 12, 10, 5, tzinfo=UTC),
    )
    verification = verify_receipt(
        receipt, journal_records=_journal(), samples=_samples()
    )
    return receipt, verification

MATCHING = {"state": "matching", "claimed_model": "m-x",
            "observed_models": ["m-x"], "divergent": False}
DIVERGENT = {"state": "divergent", "claimed_model": "m-x",
             "observed_models": ["other"], "divergent": True}
UNKNOWN = {"state": "unknown", "claimed_model": "m-x",
           "observed_models": [], "divergent": None}

def test_verified_matching_receipt_records_feedback(engine) -> None:
    write_decision(engine, DecisionRecord(logical_request_id="lr-1"))
    receipt, verification = _verified()
    result = feedback_from_receipt(
        engine, logical_request_id="lr-1", receipt=receipt,
        verification=verification, divergence=MATCHING,
    )
    assert result.recorded is True
    assert result.outcome_id
    assert result.receipt_id == receipt.receipt_id
    rows = outcomes.records_for(engine, "lr-1")
    assert len(rows) == 1
    assert rows[0]["outcome"] == "success"
    assert rows[0]["source"] == "sabicrew"

def test_second_record_is_idempotent(engine) -> None:
    write_decision(engine, DecisionRecord(logical_request_id="lr-2"))
    receipt, verification = _verified()
    first = feedback_from_receipt(
        engine, logical_request_id="lr-2", receipt=receipt,
        verification=verification, divergence=MATCHING,
    )
    second = feedback_from_receipt(
        engine, logical_request_id="lr-2", receipt=receipt,
        verification=verification, divergence=MATCHING,
    )
    assert first.recorded and second.recorded
    assert len(outcomes.records_for(engine, "lr-2")) == 1

def test_unverified_receipt_refused_no_rows(engine) -> None:
    write_decision(engine, DecisionRecord(logical_request_id="lr-3"))
    receipt, _ = _verified()
    bad = verify_receipt(receipt, journal_records=[], samples=[])
    result = feedback_from_receipt(
        engine, logical_request_id="lr-3", receipt=receipt,
        verification=bad, divergence=MATCHING,
    )
    assert result.recorded is False
    assert result.refusal is not None
    assert result.refusal.code == "not_verified"
    assert outcomes.records_for(engine, "lr-3") == []

def test_divergent_run_excluded_from_feedback(engine) -> None:
    write_decision(engine, DecisionRecord(logical_request_id="lr-4"))
    receipt, verification = _verified()
    result = feedback_from_receipt(
        engine, logical_request_id="lr-4", receipt=receipt,
        verification=verification, divergence=DIVERGENT,
    )
    assert result.recorded is False
    assert result.refusal is not None
    assert result.refusal.code == "divergent_model"
    assert "m-x" in result.refusal.reason and "other" in result.refusal.reason
    assert outcomes.records_for(engine, "lr-4") == []

def test_unknown_divergence_refused(engine) -> None:
    write_decision(engine, DecisionRecord(logical_request_id="lr-5"))
    receipt, verification = _verified()
    result = feedback_from_receipt(
        engine, logical_request_id="lr-5", receipt=receipt,
        verification=verification, divergence=UNKNOWN,
    )
    assert result.recorded is False
    assert result.refusal is not None
    assert result.refusal.code == "divergence_unknown"
    assert outcomes.records_for(engine, "lr-5") == []

def test_missing_decision_refused_by_outcome_plane(engine) -> None:
    receipt, verification = _verified()
    result = feedback_from_receipt(
        engine, logical_request_id="no-decision-here", receipt=receipt,
        verification=verification, divergence=MATCHING,
    )
    assert result.recorded is False
    assert result.refusal is not None
    assert result.refusal.code != ""
