"""SC-T6-06 (evaluations slice): flat per-seat evaluation list.

Proof bar: ``list_evaluations`` returns one honest record per
seat in input order — the full outcome sheet (verified rates
count only proven completions, unverified named) plus trend
``direction``/``trend_buckets``; small samples stay labelled
``insufficient`` with sizes; ``payload=None`` renders
``state: unknown`` with an empty list (never an empty ok
board). ``GET /dashboard/evaluations`` serves the list
read-only through the same receipt-verification seam as
``/evaluation``; no receipts on disk → completions unproven.
"""

from __future__ import annotations

from test_sc_t6_06_evaluation import HEADERS, _client, _seed

from sabiroute.harness.evaluation import list_evaluations


def test_list_one_record_per_seat_in_order(tmp_path) -> None:
    payload = _seed(tmp_path, {
        "dev": [("completed", "a" * 64)] * 5,
        "qa": [("failed", None)],
    })
    board = list_evaluations(
        payload, ["dev", "qa"],
        verified_receipt_ids={"a" * 64})
    assert board["state"] == "ok"
    assert [r["seat"] for r in board["evaluations"]] == ["dev", "qa"]
    dev, qa = board["evaluations"]
    assert dev["state"] == "ok" and dev["proven_completions"] == 5
    assert dev["verified_rate"] == 1.0
    assert dev["direction"] == "insufficient"  # one seeded day
    assert qa["state"] == "insufficient" and qa["samples"] == 1
    assert board["counts"] == {"seats": 2, "ok": 1, "insufficient": 1}

def test_list_unverified_completions_named(tmp_path) -> None:
    payload = _seed(tmp_path, {
        "dev": [("completed", "a" * 64), ("completed", "b" * 64)] * 3,
    })
    board = list_evaluations(
        payload, ["dev"], verified_receipt_ids={"a" * 64})
    record = board["evaluations"][0]
    assert record["proven_completions"] == 3
    assert len(record["unverified_completions"]) == 3
    assert {u["receipt_id"] for u in record["unverified_completions"]} \
        == {"b" * 64}

def test_list_unknown_payload_is_unknown() -> None:
    board = list_evaluations(None, ["dev"])
    assert board["state"] == "unknown"
    assert board["evaluations"] == []

def test_api_evaluations_serves_list(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    payload = _seed(tmp_path, {
        "dev": [("completed", "a" * 64)] * 5,
        "qa": [("failed", None)],
    })
    payload["rows"] = {
        "dev": {"name": "dev", "seat_id": "seat-dev", "state": "up"},
        "qa": {"name": "qa", "seat_id": "seat-qa", "state": "up"},
    }
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(
        _json.dumps(payload), encoding="utf-8")
    resp = client.get("/dashboard/evaluations", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "ok"
    records = {r["seat"]: r for r in body["evaluations"]}
    assert records["dev"]["samples"] == 5
    assert records["qa"]["state"] == "insufficient"
    # No receipts dir on disk -> completions unproven, named.
    assert records["dev"]["proven_completions"] == 0
    assert len(records["dev"]["unverified_completions"]) == 5
