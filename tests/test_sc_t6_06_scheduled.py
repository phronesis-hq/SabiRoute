"""SC-T6-06 (scheduled slice): due planning + run ledgering.

Proof bar: ``plan_scheduled_evaluations`` marks never-run
suites and interval-elapsed suites due (not-due named with
elapsed), invalid schedules listed never run, duplicates
refuse ``duplicate_schedule``; ``record_evaluation_run``
ledgers only ok results (unknown/failed refuse ``run_not_ok``,
empty suite ids refuse ``usage``) into the supervisor payload
under ``evaluation_runs``; ``list_evaluation_runs`` reads them
back sorted; ``payload=None`` renders ``state: unknown`` at
every seam. ``GET /dashboard/evaluations/schedule`` serves
due + runs read-only.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fs008_support import make_harness
from test_sc_t6_06_evaluation import HEADERS, _client, _seed

from sabiroute.harness.evaluation import (
    EvaluationRefused,
    list_evaluation_runs,
    plan_scheduled_evaluations,
    record_evaluation_run,
    run_benchmark,
)


def _now() -> datetime:
    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

def _stamp(moment: datetime) -> str:
    return moment.isoformat()

def test_due_planning_never_run_and_elapsed() -> None:
    now = _now()
    schedules = [
        {"suite_id": "nightly", "interval_s": 3600},
        {"suite_id": "hourly", "interval_s": 3600,
         "last_run_at": _stamp(now - timedelta(seconds=7200))},
        {"suite_id": "weekly", "interval_s": 604800,
         "last_run_at": _stamp(now - timedelta(seconds=60))},
        {"interval_s": 60},
        {"suite_id": "bad", "interval_s": -5},
    ]
    plan = plan_scheduled_evaluations({}, schedules, now=now)
    assert plan["state"] == "ok"
    assert {d["suite_id"] for d in plan["due"]} == {"nightly", "hourly"}
    assert [d["suite_id"] for d in plan["not_due"]] == ["weekly"]
    assert plan["not_due"][0]["elapsed_s"] == 60.0
    assert plan["invalid"] == [3, 4]

def test_duplicate_schedule_refused() -> None:
    with pytest.raises(EvaluationRefused) as refused:
        plan_scheduled_evaluations(
            {}, [{"suite_id": "s", "interval_s": 10},
                {"suite_id": "s", "interval_s": 20}], now=_now())
    assert refused.value.code == "duplicate_schedule"

def test_unknown_payload_is_unknown_everywhere() -> None:
    plan = plan_scheduled_evaluations(None, [], now=_now())
    assert plan["state"] == "unknown" and plan["due"] == []
    assert list_evaluation_runs(None)["state"] == "unknown"

def test_record_and_list_roundtrip(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    payload = _seed(tmp_path, {
        "dev": [("completed", "a" * 64)] * 5,
    })
    result = run_benchmark(
        payload,
        {"cases": [{"case_id": f"c{i}", "task_id": f"t{i}"}
                   for i in range(1, 6)]},
        verified_receipt_ids={"a" * 64})
    record = record_evaluation_run(
        store, "nightly", result, clock=lambda: _now())
    assert record["suite_id"] == "nightly"
    assert record["ranked"] == ["dev"]
    assert record["counts"]["verified"] == 5
    with store.transaction() as current:
        listed = list_evaluation_runs(current)
    assert [r["suite_id"] for r in listed["runs"]] == ["nightly"]

def test_record_refusals(tmp_path) -> None:
    store = make_harness(tmp_path).daemon.store
    with pytest.raises(EvaluationRefused) as refused:
        record_evaluation_run(
            store, "nightly", {"state": "unknown"}, clock=lambda: _now())
    assert refused.value.code == "run_not_ok"
    with pytest.raises(EvaluationRefused) as refused:
        record_evaluation_run(
            store, "", {"state": "ok"}, clock=lambda: _now())
    assert refused.value.code == "usage"

def test_api_schedule_serves_due_and_runs(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    store = make_harness(tmp_path).daemon.store
    payload = _seed(tmp_path, {
        "dev": [("completed", "a" * 64)] * 5,
    })
    result = run_benchmark(
        payload,
        {"cases": [{"case_id": f"c{i}", "task_id": f"t{i}"}
                   for i in range(1, 6)]},
        verified_receipt_ids={"a" * 64})
    record_evaluation_run(store, "nightly", result, clock=lambda: _now())
    payload["rows"] = {
        "dev": {"name": "dev", "seat_id": "seat-dev", "state": "up"},
    }
    payload["evaluation_schedules"] = [
        {"suite_id": "nightly", "interval_s": 3600,
         "last_run_at": _stamp(_now() - timedelta(seconds=7200))},
        {"suite_id": "fresh", "interval_s": 3600},
    ]
    with store.transaction() as current:
        runs = current.get("evaluation_runs") or {}
    payload["evaluation_runs"] = runs
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(
        _json.dumps(payload), encoding="utf-8")
    resp = client.get("/dashboard/evaluations/schedule", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "ok"
    assert {d["suite_id"] for d in body["due"]} == {"nightly", "fresh"}
    assert [r["suite_id"] for r in body["runs"]] == ["nightly"]
