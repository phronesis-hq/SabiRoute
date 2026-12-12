"""SC-T8-01: per-seat routing + gateway-side budgets + ledger attribution.

Proof bar: seat key spend is attributed per seat in the P-8 ledger —
a seat's known + worst-priced-unknown cost lands as a SPEND row under
``tenant=seat:<id>``, and an exhausted seat is refused by check_budget
before routing. Pins resolve in declaration order with virtual-model
fallback (pre-T8-01 behaviour unchanged when unpinned).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from sabiroute.credits import CreditLedger
from sabiroute.harness.seat_routing import (
    aggregate_spend,
    attribute_spend,
    check_budget,
    parse_routing,
    resolve_route,
)
from sabiroute.harness.supervisor import SupervisorRefused  # noqa: F401  (import surface)
from sabiroute.harness.validator import validate_manifest


def test_parse_routing_defaults_and_pins() -> None:
    r = parse_routing(None, virtual_model="vm1")
    assert r.candidates() == () and r.budget_usd is None
    r2 = parse_routing(
        {"preferred_route": "fast", "fallback_routes": ["cheap", "fast"],
         "budget_usd": "2.50", "budget_tokens": 100_000},
        virtual_model="vm1",
    )
    assert r2.candidates() == ("fast", "cheap")  # deduped, order kept
    assert r2.budget_usd == Decimal("2.50")
    with pytest.raises(ValueError):
        parse_routing({"budget_usd": 0}, virtual_model="vm1")
    with pytest.raises(ValueError):
        parse_routing({"budget_tokens": -1}, virtual_model="vm1")


def test_resolve_route_pin_fallback_and_default() -> None:
    r = parse_routing({"preferred_route": "fast", "fallback_routes": ["cheap"]},
                      virtual_model="vm1")
    assert resolve_route(r, available_routes=["cheap", "vm1"]) == "cheap"
    assert resolve_route(r, available_routes=["fast", "cheap"]) == "fast"
    assert resolve_route(r, available_routes=["vm1"]) == "vm1"
    assert resolve_route(r, available_routes=["other"]) is None
    # Unpinned: gateway default resolution (the virtual model itself).
    bare = parse_routing(None, virtual_model="vm1")
    assert resolve_route(bare, available_routes=["vm1"]) == "vm1"


def test_aggregate_spend_known_and_unknown() -> None:
    spend = aggregate_spend("s1", [
        {"prompt_tokens": 100, "completion_tokens": 50,
         "cost_usd": "0.001", "cost_source": "estimate"},
        {"prompt_tokens": 200, "completion_tokens": None, "cost_usd": None},
    ])
    assert spend.request_count == 2
    assert spend.total_tokens == 350
    assert spend.cost_usd == Decimal("0.001")
    assert spend.unknown_cost_count == 1
    # 350 tokens unknown-priced at $0.05/1k = $0.0175 -> 17500 micro, +1000 known.
    assert spend.charged_micro_usd() == 1000 + 17_500


def test_budget_refuses_at_cap_and_unknown_never_free() -> None:
    routing = parse_routing({"budget_usd": "0.02"}, virtual_model="vm1")
    under = aggregate_spend("s1", [
        {"prompt_tokens": 10, "completion_tokens": 10,
         "cost_usd": "0.001", "cost_source": "estimate"}])
    assert check_budget(routing, under).allowed is True
    over = aggregate_spend("s1", [
        {"prompt_tokens": 10_000, "completion_tokens": 0,
         "cost_usd": None}])  # unknown cost, 10k tokens -> $0.50 charged
    dec = check_budget(routing, over)
    assert dec.allowed is False and "budget exhausted" in (dec.reason or "")


def test_token_budget() -> None:
    routing = parse_routing({"budget_tokens": 100}, virtual_model="vm1")
    spend = aggregate_spend("s1", [
        {"prompt_tokens": 90, "completion_tokens": 10,
         "cost_usd": "0.001", "cost_source": "estimate"}])
    assert check_budget(routing, spend).allowed is False


def test_no_caps_always_allowed() -> None:
    routing = parse_routing(None, virtual_model="vm1")
    spend = aggregate_spend("s1", [{"prompt_tokens": 10**9, "completion_tokens": 0}])
    assert check_budget(routing, spend).allowed is True


def test_attribution_writes_p8_spend_row_per_seat() -> None:
    ledger = CreditLedger()
    spend = aggregate_spend("seat-42", [
        {"prompt_tokens": 100, "completion_tokens": 50,
         "cost_usd": "0.002", "cost_source": "provider_reported"}])
    out = attribute_spend(ledger, spend, reference="req-1")
    assert out["appended"] is True and out["tenant_id"] == "seat:seat-42"
    assert out["charged_micro_usd"] == 2000
    balance = ledger.balance_micro_usd("seat:seat-42")
    assert balance == -2000  # SPEND subtracts: this is what the seat consumed
    entries = ledger.entries("seat:seat-42")
    assert len(entries) == 1 and entries[0].reference == "req-1"


def test_attribution_zero_spend_is_noop() -> None:
    ledger = CreditLedger()
    spend = aggregate_spend("seat-0", [])
    out = attribute_spend(ledger, spend)
    assert out["appended"] is False
    assert ledger.entries("seat:seat-0") == []


def test_validator_routing_block() -> None:
    good = {"routing": {"preferred_route": "fast", "budget_usd": 5, "budget_tokens": 1000}}
    assert not any("routing" in e for e in validate_manifest(good))
    bad = {"routing": {"budget_usd": -1}}
    assert any("routing" in e for e in validate_manifest(bad))
    bad2 = {"routing": {"fallback_routes": "cheap"}}
    assert any("routing" in e for e in validate_manifest(bad2))
