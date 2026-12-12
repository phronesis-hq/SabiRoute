"""SC-T8-02: credits/margin provenance per seat in the dashboard budget panel.

Proof bar: dashboard budget == ledger sum. The budget endpoint now
carries (1) the per-seat P-8 rows T8-01 wrote (entries, newest-first,
SPEND count, balance-derived spend), and (2) a provenance cross-check
between the telemetry estimate and the ledger sum — reported, never
silently reconciled. No injected ledger ⇒ honest ``unknown``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_phase46_seat_dashboard import _app, _headers, _seed_state

from sabiroute.credits import CreditLedger, EntryKind
from sabiroute.harness.seat_routing import aggregate_spend, attribute_spend


@pytest.fixture()
def admin_key(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-t802")
    return "test-admin-key-t802"


def _client_with_ledger(tmp_path: Path, ledger: CreditLedger | None):
    _seed_state(tmp_path)
    client = _app(tmp_path, enabled=True)
    if ledger is not None:
        client.app.state.seat_credit_ledger = ledger
    return client


def test_budget_panel_shows_per_seat_ledger_rows(tmp_path: Path, admin_key: str) -> None:
    ledger = CreditLedger()
    spend = aggregate_spend("seat-1", [
        {"prompt_tokens": 100, "completion_tokens": 50,
         "cost_usd": "0.002", "cost_source": "provider_reported"}])
    attribute_spend(ledger, spend, reference="req-1")
    attribute_spend(ledger, spend, reference="req-2")
    client = _client_with_ledger(tmp_path, ledger)
    resp = client.get("/dashboard/seats/dev/budget", headers=_headers(admin_key))
    assert resp.status_code == 200
    body = resp.json()
    panel = body["credit_ledger"]
    assert panel["state"] == "known"
    assert panel["tenant_id"] == "seat:seat-1"
    assert panel["entry_count"] == 2
    assert panel["spend_entry_count"] == 2
    # Dashboard budget == ledger sum: 2 x 2000 micro spend.
    assert panel["spend_micro_usd"] == 4000
    assert panel["balance_micro_usd"] == -4000
    refs = [e["reference"] for e in panel["entries"]]
    assert refs == ["req-2", "req-1"]  # newest first
    assert all(e["kind"] == "spend" for e in panel["entries"])


def test_budget_panel_unknown_without_injected_ledger(tmp_path: Path, admin_key: str) -> None:
    client = _client_with_ledger(tmp_path, None)
    resp = client.get("/dashboard/seats/dev/budget", headers=_headers(admin_key))
    assert resp.status_code == 200
    panel = resp.json()["credit_ledger"]
    assert panel["state"] == "unknown"
    assert panel["entries"] == []
    assert panel["spend_micro_usd"] is None


def test_budget_panel_empty_ledger_is_known_zero(tmp_path: Path, admin_key: str) -> None:
    client = _client_with_ledger(tmp_path, CreditLedger())
    body = client.get("/dashboard/seats/dev/budget", headers=_headers(admin_key)).json()
    panel = body["credit_ledger"]
    assert panel["state"] == "known"
    assert panel["entry_count"] == 0
    assert panel["spend_micro_usd"] == 0
    # Zero telemetry spend + zero ledger spend cross-check consistently:
    # both sides known, both zero — stated, not blanked.
    assert body["provenance"] is not None
    assert body["provenance"]["status"] == "consistent"


def test_provenance_crosscheck_consistent_and_mismatch(tmp_path: Path, admin_key: str) -> None:
    # Seed a telemetry sample so _ledger_view reports a known estimate.
    tele = tmp_path / "telemetry"
    tele.mkdir(parents=True, exist_ok=True)
    (tele / "telemetry-samples.jsonl").write_text(
        '{"seat_id": "seat-1", "prompt_tokens": 100, "completion_tokens": 50,'
        ' "cost_usd": "0.002", "cost_source": "estimate", "final_status": 200}\n',
        encoding="utf-8",
    )
    ledger = CreditLedger()
    spend = aggregate_spend("seat-1", [
        {"prompt_tokens": 100, "completion_tokens": 50,
         "cost_usd": "0.002", "cost_source": "provider_reported"}])
    attribute_spend(ledger, spend, reference="req-1")
    client = _client_with_ledger(tmp_path, ledger)
    body = client.get("/dashboard/seats/dev/budget", headers=_headers(admin_key)).json()
    prov = body["provenance"]
    assert prov is not None
    assert prov["status"] == "consistent"
    assert prov["ledger_spent_usd"] == "0.002"

    # A second, larger ledger row pushes the ledger sum away from telemetry.
    attribute_spend(ledger, aggregate_spend("seat-1", [
        {"prompt_tokens": 1000, "completion_tokens": 500,
         "cost_usd": "0.05", "cost_source": "provider_reported"}]),
        reference="req-2")
    body2 = client.get("/dashboard/seats/dev/budget", headers=_headers(admin_key)).json()
    assert body2["provenance"]["status"] == "mismatch"
    assert body2["credit_ledger"]["spend_micro_usd"] == 2000 + 50_000


def test_grant_rows_do_not_count_as_spend(tmp_path: Path, admin_key: str) -> None:
    ledger = CreditLedger()
    ledger.append(tenant_id="seat:seat-1", kind=EntryKind.GRANT,
                  amount_micro_usd=100_000, reference="topup")
    client = _client_with_ledger(tmp_path, ledger)
    body = client.get("/dashboard/seats/dev/budget", headers=_headers(admin_key)).json()
    panel = body["credit_ledger"]
    assert panel["entry_count"] == 1
    assert panel["spend_entry_count"] == 0
    assert panel["spend_micro_usd"] == 0
    assert panel["balance_micro_usd"] == 100_000
