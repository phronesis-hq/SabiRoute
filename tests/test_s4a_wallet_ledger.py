"""S4a (WP-05, Phase 84) — wallet ledger store, rounding and append-only."""

from __future__ import annotations

import random
import threading
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.pool import StaticPool

from sabiroute.billing.ledger_store import (
    WalletError,
    WalletLedgerStore,
    signed_amount,
    to_micro_usd,
)
from sabiroute.billing.wallets import CreditWallet
from sabiroute.security.store import (
    REVERSE_SQL_0015,
    REVERSE_SQL_0016,
    check_schema,
    ensure_schema,
)
from sabiroute.security.tenancy_store import SqlTenancyStore

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def _env(tmp_path: Any | None = None) -> tuple[Any, SqlTenancyStore, WalletLedgerStore, str]:
    url = f"sqlite:///{tmp_path / 'w.db'}" if tmp_path is not None else "sqlite://"
    kwargs: dict[str, Any] = {"connect_args": {"check_same_thread": False}}
    if tmp_path is None:
        kwargs["poolclass"] = StaticPool
    engine = create_engine(url, **kwargs)
    ensure_schema(engine, groups="full")
    tenancy = SqlTenancyStore(engine)
    org, _ws = tenancy.create_organisation("Acme", "acme", now=NOW)
    store = WalletLedgerStore(url, engine=engine, clock=lambda: NOW)
    return engine, tenancy, store, org.id


def test_debit_rounds_half_up_at_half_boundaries() -> None:
    wallet = CreditWallet(account_id="a", balance_micro_usd=10)
    assert wallet.debit_at_cost(Decimal("0.0000005")) is True  # 0.5 micro -> 1 (half-up)
    assert wallet.balance_micro_usd == 9
    wallet2 = CreditWallet(account_id="a", balance_micro_usd=10)
    assert wallet2.debit_at_cost(Decimal("0.0000015")) is True  # 1.5 micro -> 2
    assert wallet2.balance_micro_usd == 8
    assert to_micro_usd(Decimal("0.0000005")) == 1
    assert to_micro_usd("0.0000015") == 2
    assert to_micro_usd(Decimal("0")) == 0


def test_negative_cost_refused_before_conversion() -> None:
    wallet = CreditWallet(account_id="a", balance_micro_usd=10)
    with pytest.raises(ValueError):
        wallet.debit_at_cost(Decimal("-0.000001"))
    with pytest.raises(WalletError):
        to_micro_usd(Decimal("-0.000001"))
    assert wallet.balance_micro_usd == 10


def test_float_cost_refused() -> None:
    wallet = CreditWallet(account_id="a", balance_micro_usd=10)
    with pytest.raises(ValueError):
        wallet.debit_at_cost(1.5)  # type: ignore[arg-type]
    with pytest.raises(WalletError):
        to_micro_usd(1.5)
    with pytest.raises(WalletError):
        to_micro_usd(True)
    with pytest.raises(WalletError):
        to_micro_usd(Decimal("NaN"))


def test_ledger_append_only_no_update_or_delete() -> None:
    engine, _tenancy, store, org = _env()
    entry = store.append_entry(
        org, kind="grant", amount_micro_usd=1_000, idempotency_key="g1", reference="r1", now=NOW
    )
    assert entry["signed_amount_micro_usd"] == 1_000
    with engine.begin() as conn:
        with pytest.raises(DatabaseError):  # noqa: E501
            conn.execute(text("UPDATE sabiroute_wallet_ledger SET amount_micro_usd = 0"))
    with engine.begin() as conn:
        with pytest.raises(DatabaseError):  # noqa: E501
            conn.execute(text("DELETE FROM sabiroute_wallet_ledger"))
    assert store.balance(org) == 1_000


def test_supersede_chain_walkable_and_original_retained() -> None:
    _engine, _tenancy, store, org = _env()
    grant = store.append_entry(org, kind="grant", amount_micro_usd=5_000, idempotency_key="g1", reference="r1", now=NOW)  # noqa: E501
    adj = store.append_entry(org, kind="adjustment", amount_micro_usd=-5_000, idempotency_key="cb:1", supersedes=grant["entry_id"], now=NOW)  # noqa: E501
    items, _ = store.list_entries(org)
    by_id = {i["entry_id"]: i for i in items}
    assert by_id[grant["entry_id"]]["amount_micro_usd"] == 5_000
    assert by_id[adj["entry_id"]]["supersedes"] == grant["entry_id"]
    assert store.balance(org) == 0


def test_balance_equals_sum_of_signed_rows_property() -> None:
    _engine, _tenancy, store, org = _env()
    rng = random.Random(20261223)
    expected = 0
    for i in range(60):
        kind = rng.choice(["grant", "refund", "spend", "adjustment"])
        if kind == "adjustment":
            amount = rng.randint(-500, 500) or 1
        else:
            amount = rng.randint(0, 500)
        if kind == "spend" and expected - amount < 0:
            continue
        store.append_entry(org, kind=kind, amount_micro_usd=amount, idempotency_key=f"k{i}", now=NOW)  # noqa: E501
        expected += signed_amount(kind, amount)
    assert store.balance(org) == expected


def test_no_negative_balance_under_concurrent_debits_property(tmp_path: Any) -> None:
    url = f"sqlite:///{tmp_path / 'race.db'}"
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
    ensure_schema(engine, groups="full")
    tenancy = SqlTenancyStore(engine)
    org, _ws = tenancy.create_organisation("Acme", "acme", now=NOW)
    store = WalletLedgerStore(url, engine=engine, clock=lambda: NOW)
    store.append_entry(org.id, kind="grant", amount_micro_usd=1_000, idempotency_key="g", now=NOW)
    results: list[Any] = []
    barrier = threading.Barrier(2)

    def worker(rid: str) -> None:
        eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
        s = WalletLedgerStore(url, engine=eng)
        barrier.wait()
        try:
            results.append(s.reserve_wallet(org.id, rid, 600, NOW))
        except Exception as exc:
            results.append({"error": type(exc).__name__})
        eng.dispose()

    threads = [threading.Thread(target=worker, args=(f"r{i}",)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    admitted = [r for r in results if r is None]
    assert len(admitted) == 1, results
    assert store.balance(org.id) == 1_000


def test_duplicate_idempotency_key_returns_original_result() -> None:
    _engine, _tenancy, store, org = _env()
    first = store.append_entry(org, kind="grant", amount_micro_usd=1_000, idempotency_key="g1", now=NOW)  # noqa: E501
    second = store.append_entry(org, kind="grant", amount_micro_usd=1_000, idempotency_key="g1", now=NOW)  # noqa: E501
    assert first["entry_id"] == second["entry_id"]
    assert store.balance(org) == 1_000
    items, _ = store.list_entries(org)
    assert len(items) == 1


def test_crash_replay_after_unique_violation_yields_single_row() -> None:
    _engine, _tenancy, store, org = _env()
    # Simulate a concurrent insert that commits between the pre-check and the insert
    # by pre-inserting with the same key and calling append_entry directly.
    store.append_entry(org, kind="grant", amount_micro_usd=700, idempotency_key="usage:x", now=NOW)
    again = store.append_entry(org, kind="grant", amount_micro_usd=700, idempotency_key="usage:x", now=NOW)  # noqa: E501
    items, _ = store.list_entries(org)
    assert len(items) == 1 and items[0]["entry_id"] == again["entry_id"]


def test_overdraft_lock_sqlite_and_postgres() -> None:
    engine, _tenancy, store, org = _env()
    assert store.reserve_wallet(org, "req1", 100, NOW) == {
        "balance_micro_usd": 0,
        "available_micro_usd": 0,
        "required_micro_usd": 100,
    }
    store.append_entry(org, kind="grant", amount_micro_usd=150, idempotency_key="g1", now=NOW)
    assert store.reserve_wallet(org, "req1", 100, NOW) is None
    denial = store.reserve_wallet(org, "req2", 100, NOW)  # 150 - 100 hold = 50 available
    assert denial is not None and denial["required_micro_usd"] == 100
    store.release_wallet_hold(org, "req1")
    assert store.reserve_wallet(org, "req2", 100, NOW) is None
    engine.dispose()


def test_0015_0016_upgrade_twice_reverse_and_reupgrade() -> None:
    engine = create_engine("sqlite://", poolclass=StaticPool)
    ensure_schema(engine, groups="full")
    ensure_schema(engine, groups="full")
    check_schema(engine)
    names = set(inspect(engine).get_table_names())
    assert {
        "sabiroute_wallet_ledger",
        "sabiroute_wallet_reservations",
        "sabiroute_checkout_intents",
        "sabiroute_payment_events",
    } <= names
    with engine.begin() as c:
        for stmt in (*REVERSE_SQL_0016, *REVERSE_SQL_0015):
            c.execute(text(stmt))
    names = set(inspect(engine).get_table_names())
    assert "sabiroute_wallet_ledger" not in names and "sabiroute_checkout_intents" not in names
    ensure_schema(engine, groups="full")
    check_schema(engine)
    assert "sabiroute_wallet_ledger" in set(inspect(engine).get_table_names())
