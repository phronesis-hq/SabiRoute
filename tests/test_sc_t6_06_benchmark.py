"""SC-T6-06 (benchmark slice): declared suites over measured outcomes.

Proof bar: ``run_benchmark`` scores each declared case by its
task's measured status — completed+verified receipt →
``verified``, completed without → ``unverified`` naming the
receipt, failed/cancelled by status, live → ``live``,
absent → ``missing`` (probed work that never ran, named).
Empty suites refuse ``empty_suite``, duplicates
``duplicate_case``, malformed ``malformed_case`` — all typed
before scoring. Per-seat aggregates follow the sheet rules
and rank only at/above ``min_samples`` scored cases;
``payload=None`` renders ``state: unknown``.
"""

from __future__ import annotations

import pytest
from test_sc_t6_06_evaluation import _seed

from sabiroute.harness.evaluation import EvaluationRefused, run_benchmark


def _suite(cases):
    return {"cases": [{"case_id": cid, "task_id": tid}
                      for cid, tid in cases]}

def test_scoring_outcomes(tmp_path) -> None:
    payload = _seed(tmp_path, {
        "dev": [("completed", "a" * 64), ("completed", "b" * 64),
                ("failed", None), ("running", None), ("cancelled", None)],
    })
    result = run_benchmark(
        payload,
        _suite([("c1", "t1"), ("c2", "t2"), ("c3", "t3"),
                ("c4", "t4"), ("c5", "t5"), ("c6", "ghost-task")]),
        verified_receipt_ids={"a" * 64})
    outcomes = {c["case_id"]: c["outcome"] for c in result["cases"]}
    assert outcomes == {
        "c1": "verified", "c2": "unverified", "c3": "failed",
        "c4": "live", "c5": "cancelled", "c6": "missing"}
    unverified = [c for c in result["cases"]
                  if c["outcome"] == "unverified"][0]
    assert unverified["receipt_id"] == "b" * 64
    seats = {s["seat"]: s for s in result["seats"]}
    assert seats["dev"]["verified"] == 1
    assert seats["dev"]["completed"] == 2
    assert seats["dev"]["verified_rate"] == 0.5
    assert seats["dev"]["failure_rate"] == 0.25
    assert result["counts"]["missing"] == 1
    assert result["counts"]["live"] == 1

def test_ranking_gated_by_min_samples(tmp_path) -> None:
    payload = _seed(tmp_path, {
        "dev": [("completed", "a" * 64)] * 5,
        "qa": [("completed", "c" * 64)],
    })
    result = run_benchmark(
        payload,
        _suite([("d1", "t1"), ("d2", "t2"), ("d3", "t3"),
                ("d4", "t4"), ("d5", "t5"), ("q1", "t6")]),
        verified_receipt_ids={"a" * 64, "c" * 64})
    assert result["ranked"] == ["dev"]
    seats = {s["seat"]: s for s in result["seats"]}
    assert seats["dev"]["state"] == "ok"
    assert seats["qa"]["state"] == "insufficient"

def test_empty_and_duplicate_suites_refused(tmp_path) -> None:
    payload = _seed(tmp_path, {"dev": [("completed", "a" * 64)]})
    with pytest.raises(EvaluationRefused) as refused:
        run_benchmark(payload, {"cases": []})
    assert refused.value.code == "empty_suite"
    with pytest.raises(EvaluationRefused) as refused:
        run_benchmark(payload, {})
    assert refused.value.code == "empty_suite"
    with pytest.raises(EvaluationRefused) as refused:
        run_benchmark(payload, _suite([("c1", "t1"), ("c1", "t2")]))
    assert refused.value.code == "duplicate_case"
    with pytest.raises(EvaluationRefused) as refused:
        run_benchmark(payload, {"cases": [{"task_id": "t1"}]})
    assert refused.value.code == "malformed_case"

def test_unknown_payload_is_unknown() -> None:
    result = run_benchmark(None, _suite([("c1", "t1")]))
    assert result["state"] == "unknown"
    assert result["cases"] == []
