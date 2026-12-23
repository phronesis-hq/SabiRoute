"""G-WP-05B — migration 0017 (SQLite proof): upgrade twice, reverse, re-upgrade.

Behaviour under test: ``sabiroute.security.store`` revision
``0017-wp05b-dual-gateway-fx`` adds only nullable quote/provider columns to
``sabiroute_checkout_intents``, ``sabiroute_wallet_ledger`` and
``sabiroute_payment_events``; ``REVERSE_SQL_0017`` drops only those columns;
append-only triggers still block UPDATE/DELETE after the DDL. PostgreSQL proof
needs a live database and is an owner/enablement gate (spec §11.2).
Existing tests: ``tests/test_s4a_wallet_ledger.py`` covers the 0015/0016
round trip; it is left untouched.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.pool import StaticPool

from sabiroute.billing.ledger_store import WalletLedgerStore
from sabiroute.security.store import (
    _WP05B_EVENT_COLUMNS,
    _WP05B_INTENT_COLUMNS,
    _WP05B_LEDGER_COLUMNS,
    REVERSE_SQL_0016,
    REVERSE_SQL_0017,
    check_schema,
    ensure_schema,
)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)

INTENT_COLS = {name for name, _ in _WP05B_INTENT_COLUMNS}
LEDGER_COLS = {name for name, _ in _WP05B_LEDGER_COLUMNS}
EVENT_COLS = {name for name, _ in _WP05B_EVENT_COLUMNS}


def _columns(engine: Any, table: str) -> set[str]:
    return {c["name"] for c in inspect(engine).get_columns(table)}


def _expected_0017_columns() -> dict[str, set[str]]:
    return {
        "sabiroute_checkout_intents": INTENT_COLS,
        "sabiroute_wallet_ledger": LEDGER_COLS,
        "sabiroute_payment_events": EVENT_COLS,
    }


def test_0017_columns_match_the_spec() -> None:
    assert INTENT_COLS == {
        "provider",
        "pack_id",
        "provider_checkout_id",
        "presentment_currency",
        "presentment_minor_units",
        "presentment_amount_minor",
        "fx_rate",
        "fx_source",
        "fx_as_of",
        "fx_locked_at",
    }
    assert LEDGER_COLS == {
        "provider",
        "presentment_currency",
        "presentment_minor_units",
        "presentment_amount_minor",
        "fx_rate",
        "fx_source",
        "fx_as_of",
        "fx_locked_at",
    }
    assert EVENT_COLS == {"provider"}


def test_0017_reverse_sql_drops_only_added_columns_last_first() -> None:
    assert len(REVERSE_SQL_0017) == len(INTENT_COLS) + len(LEDGER_COLS) + len(EVENT_COLS)
    first_intent = REVERSE_SQL_0017[0]
    assert first_intent == "ALTER TABLE sabiroute_checkout_intents DROP COLUMN fx_locked_at"
    assert all("DROP TABLE" not in stmt for stmt in REVERSE_SQL_0017)
    assert REVERSE_SQL_0017[-1] == "ALTER TABLE sabiroute_payment_events DROP COLUMN provider"
    # 0017 reverses before 0016 drops the tables it altered.
    assert all(stmt not in REVERSE_SQL_0016 for stmt in REVERSE_SQL_0017)


def test_0017_upgrade_twice_reverse_and_reupgrade_on_sqlite() -> None:
    engine = create_engine("sqlite://", poolclass=StaticPool)
    ensure_schema(engine, groups="full")
    ensure_schema(engine, groups="full")  # idempotent: second run adds nothing
    check_schema(engine)
    for table, cols in _expected_0017_columns().items():
        assert cols <= _columns(engine, table), table

    with engine.begin() as c:
        for stmt in REVERSE_SQL_0017:
            c.execute(text(stmt))
    for table, cols in _expected_0017_columns().items():
        assert not (cols & _columns(engine, table)), table
    # Only the added columns are gone; the tables and pre-0017 columns remain.
    assert "reference" in _columns(engine, "sabiroute_checkout_intents")
    assert "amount_micro_usd" in _columns(engine, "sabiroute_wallet_ledger")
    assert "provider_event_id" in _columns(engine, "sabiroute_payment_events")

    ensure_schema(engine, groups="full")  # re-upgrade re-adds 0017
    check_schema(engine)
    for table, cols in _expected_0017_columns().items():
        assert cols <= _columns(engine, table), table
    engine.dispose()


def test_append_only_triggers_still_block_updates_after_0017_ddl() -> None:
    engine = create_engine("sqlite://", poolclass=StaticPool)
    ensure_schema(engine, groups="full")
    store = WalletLedgerStore("sqlite://", engine=engine, clock=lambda: NOW)
    from sabiroute.security.tenancy_store import SqlTenancyStore

    tenancy = SqlTenancyStore(engine)
    org, _ws = tenancy.create_organisation("Acme", "acme", now=NOW)
    entry = store.append_entry(
        org.id, kind="grant", amount_micro_usd=5_000_000, idempotency_key="g1", now=NOW
    )
    with engine.begin() as c:
        for stmt in REVERSE_SQL_0017:
            c.execute(text(stmt))
    ensure_schema(engine, groups="full")
    check_schema(engine)
    for sql in (
        "UPDATE sabiroute_wallet_ledger SET amount_micro_usd = 1 WHERE entry_id = :id",
        "DELETE FROM sabiroute_wallet_ledger WHERE entry_id = :id",
    ):
        try:
            with engine.begin() as c:
                c.execute(text(sql), {"id": entry["entry_id"]})
        except DatabaseError:
            pass
        else:
            raise AssertionError("append-only trigger did not block: " + sql)
    engine.dispose()


def test_legacy_null_rows_remain_readable_after_0017_upgrade() -> None:
    """A pre-0017 intent row (all 0017 columns NULL) reads as Paystack/USD."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    ensure_schema(engine, groups="full")
    store = WalletLedgerStore("sqlite://", engine=engine, clock=lambda: NOW)
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO sabiroute_checkout_intents (reference, organisation_id, "
                "amount_micro_usd, amount_cents, currency, status, idempotency_key, "
                "created_at, expires_at) VALUES ('sbr-legacy', 'org-legacy', 5000000, 500, "
                "'USD', 'pending', 'k-legacy', :now, :exp)"
            ),
            {"now": NOW, "exp": NOW + timedelta(minutes=30)},
        )
    intent = store.get_intent("org-legacy", "sbr-legacy")
    assert intent is not None
    assert intent["provider"] is None or intent["provider"] == "paystack"
    assert intent["presentment_currency"] is None
    # The store still treats legacy rows as Paystack/USD and can credit them.
    applied = store.apply_payment_event(
        provider_event_id="legacy-evt-1",
        event_type="charge.success",
        reference="sbr-legacy",
        payload_hash="h",
        amount_minor=500,
        currency="USD",
        now=NOW,
    )
    assert applied == "processed"
    assert store.balance("org-legacy") == 5_000_000
    engine.dispose()
