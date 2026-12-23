"""PostgreSQL proof for migration 0017-wp05b-dual-gateway-fx (2026-12-23).

Mirrors tests/test_g_wp05b_migration.py against a live PostgreSQL database:
upgrade twice, check_schema, reverse SQL, re-upgrade, append-only triggers,
legacy NULL-row readability/crediting.
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta

sys.path.insert(0, "src")

from sqlalchemy import create_engine, inspect, text  # noqa: E402
from sqlalchemy.exc import DatabaseError  # noqa: E402

from sabiroute.billing.ledger_store import WalletLedgerStore  # noqa: E402
from sabiroute.security.store import (  # noqa: E402
    _WP05B_EVENT_COLUMNS,
    _WP05B_INTENT_COLUMNS,
    _WP05B_LEDGER_COLUMNS,
    REVERSE_SQL_0017,
    check_schema,
    ensure_schema,
)
from sabiroute.security.tenancy_store import SqlTenancyStore  # noqa: E402

URL = "postgresql+psycopg://postgres@127.0.0.1:55432/sabiroute_test"
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
INTENT_COLS = {name for name, _ in _WP05B_INTENT_COLUMNS}
LEDGER_COLS = {name for name, _ in _WP05B_LEDGER_COLUMNS}
EVENT_COLS = {name for name, _ in _WP05B_EVENT_COLUMNS}
EXPECTED = {
    "sabiroute_checkout_intents": INTENT_COLS,
    "sabiroute_wallet_ledger": LEDGER_COLS,
    "sabiroute_payment_events": EVENT_COLS,
}


def cols(engine, table):
    return {c["name"] for c in inspect(engine).get_columns(table)}


def ok(msg):
    print("PASS", msg, flush=True)


engine = create_engine(URL)
with engine.connect() as c:
    print("server:", c.execute(text("select version()")).scalar(), flush=True)
    print("dialect:", engine.dialect.name, flush=True)

# 1. upgrade twice
ensure_schema(engine, groups="full")
ensure_schema(engine, groups="full")
check_schema(engine)
for table, want in EXPECTED.items():
    assert want <= cols(engine, table), table
ok("upgrade twice + check_schema: all 0017 columns present on PostgreSQL")

# revision row
with engine.connect() as c:
    revs = [r[0] for r in c.execute(text("select revision from sabiroute_schema_versions order by revision"))]
assert "0017-wp05b-dual-gateway-fx" in revs, revs[-5:]
ok("revision 0017-wp05b-dual-gateway-fx recorded")

# 2. reverse SQL drops only added columns
with engine.begin() as c:
    for stmt in REVERSE_SQL_0017:
        c.execute(text(stmt))
for table, want in EXPECTED.items():
    assert not (want & cols(engine, table)), table
assert "reference" in cols(engine, "sabiroute_checkout_intents")
assert "amount_micro_usd" in cols(engine, "sabiroute_wallet_ledger")
assert "provider_event_id" in cols(engine, "sabiroute_payment_events")
with engine.connect() as c:
    revs2 = [r[0] for r in c.execute(text("select revision from sabiroute_schema_versions order by revision"))]
assert "0017-wp05b-dual-gateway-fx" in revs2
ok("reverse SQL drops only the 19 added columns; tables, pre-0017 columns and revision row remain")

# 3. re-upgrade
ensure_schema(engine, groups="full")
check_schema(engine)
for table, want in EXPECTED.items():
    assert want <= cols(engine, table), table
ok("re-upgrade after reverse restores 0017 and check_schema passes")

# 4. append-only triggers block UPDATE/DELETE after DDL
store = WalletLedgerStore(URL, engine=engine)
tenancy = SqlTenancyStore(engine)
org, _ws = tenancy.create_organisation("Acme PG Proof", "acme-pg-proof", now=NOW)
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
ok("append-only triggers block UPDATE and DELETE on sabiroute_wallet_ledger after 0017 DDL")

# 5. legacy NULL rows stay readable and creditable
with engine.begin() as c:
    c.execute(
        text(
            "INSERT INTO sabiroute_checkout_intents (reference, organisation_id, "
            "amount_micro_usd, amount_cents, currency, status, idempotency_key, "
            "created_at, expires_at) VALUES ('sbr-legacy-pg', :org, 5000000, 500, "
            "'USD', 'pending', 'k-legacy-pg', :now, :exp)"
        ),
        {"org": org.id, "now": NOW, "exp": NOW + timedelta(minutes=30)},
    )
intent = store.get_intent(org.id, "sbr-legacy-pg")
assert intent is not None
assert intent["provider"] is None or intent["provider"] == "paystack"
assert intent["presentment_currency"] is None
applied = store.apply_payment_event(
    provider_event_id="legacy-evt-1",
    event_type="charge.success",
    reference="sbr-legacy-pg",
    payload_hash="h",
    amount_minor=500,
    currency="USD",
    now=NOW,
)
assert applied == "processed"
assert store.balance(org.id) == 10_000_000  # 5_000_000 earlier grant + 5_000_000 legacy
ok("legacy pre-0017 NULL intent readable and creditable (Paystack/USD fallback)")

engine.dispose()
print("DONE", flush=True)
