"""FS-003 reconciliation: per-currency grouping, no cross-currency total.

Behaviour under test: ``sabiroute.api.cost_admin.reconcile`` and the
``GET /admin/cost/reconciliation`` route.

The load-bearing assertions are the negative ones: the payload must contain no
key that could sum across currencies, and an unknown-currency row must never be
folded into a priced group. Those are the implied-unit bugs the feature exists
to prevent.

Existing coverage: ``tests/test_fs002_decisions_admin.py`` covers the sibling
read surface and its admin-auth pattern; nothing covered cost reporting.

User's verbatim instruction: "The reconciliation payload groups by currency and
never sums across two of them. A cross-currency total is exactly the implied-unit
bug the spec exists to prevent."
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.pool import StaticPool

from sabiroute.api.cost_admin import FORBIDDEN_AGGREGATE_KEYS, reconcile
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.store import _REQUEST_USAGE, ensure_schema

ADMIN_KEY = "test-admin-fs003-secret"
ADMIN_HEADERS = {"Authorization": f"Bearer {ADMIN_KEY}"}


def _engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ensure_schema(engine, groups="full")
    return engine


def _usage(
    engine,
    *,
    currency: str | None,
    cost_source: str,
    estimated: Decimal | None,
    actual: Decimal | None,
    created_at: datetime,
    request_id: str,
) -> None:
    with engine.begin() as connection:
        connection.execute(
            insert(_REQUEST_USAGE).values(
                request_id=request_id,
                key_id="k",
                project_id="p",
                created_at=created_at,
                currency=currency,
                cost_source=cost_source,
                estimated_cost_usd=estimated,
                actual_cost_usd=actual,
            )
        )


def test_two_currencies_are_reported_in_separate_groups() -> None:
    engine = _engine()
    now = datetime.now(UTC)
    _usage(engine, currency="USD", cost_source="actual_config_price",
           estimated=Decimal("0.5"), actual=Decimal("0.4"), created_at=now, request_id="r-usd")
    _usage(engine, currency="EUR", cost_source="actual_config_price",
           estimated=Decimal("0.7"), actual=Decimal("0.6"), created_at=now, request_id="r-eur")

    payload = reconcile(engine, now=now)

    currencies = [block["currency"] for block in payload["by_currency"]]
    assert currencies == ["EUR", "USD"]

    usd = next(b for b in payload["by_currency"] if b["currency"] == "USD")
    eur = next(b for b in payload["by_currency"] if b["currency"] == "EUR")
    # Each block keeps its own figures. Nothing adds 0.4 to 0.6.
    # Numeric(20, 10) round-trips with its scale, so compare as Decimal.
    assert Decimal(usd["by_source"]["actual_config_price"]["actual_cost_usd"]) == Decimal("0.4")
    assert Decimal(eur["by_source"]["actual_config_price"]["actual_cost_usd"]) == Decimal("0.6")


def test_payload_exposes_no_cross_currency_total() -> None:
    engine = _engine()
    now = datetime.now(UTC)
    _usage(engine, currency="USD", cost_source="actual_config_price",
           estimated=Decimal("0.5"), actual=Decimal("0.4"), created_at=now, request_id="r1")
    _usage(engine, currency="EUR", cost_source="actual_config_price",
           estimated=Decimal("0.7"), actual=Decimal("0.6"), created_at=now, request_id="r2")

    payload = reconcile(engine, now=now)

    assert not FORBIDDEN_AGGREGATE_KEYS & set(payload)
    text = repr(payload).lower()
    for banned in ("grand_total", "total_cost", "combined_cost"):
        assert banned not in text


def test_unknown_currency_forms_its_own_group() -> None:
    engine = _engine()
    now = datetime.now(UTC)
    _usage(engine, currency=None, cost_source="unknown",
           estimated=None, actual=None, created_at=now, request_id="r-null")
    _usage(engine, currency="USD", cost_source="actual_config_price",
           estimated=Decimal("0.5"), actual=Decimal("0.4"), created_at=now, request_id="r-usd")

    payload = reconcile(engine, now=now)

    unknown = next(b for b in payload["by_currency"] if b["currency"] is None)
    assert unknown["currency_known"] is False
    assert unknown["unknown_cost_requests"] == 1
    usd = next(b for b in payload["by_currency"] if b["currency"] == "USD")
    assert usd["unknown_cost_requests"] == 0


def test_unsettled_states_its_threshold_and_excluded_count() -> None:
    engine = _engine()
    now = datetime.now(UTC)
    payload = reconcile(engine, now=now)

    assert payload["unsettled"]["threshold_seconds"] == 900
    assert payload["unsettled"]["count"] == 0
    assert "excluded_recent_reservations" in payload["unsettled"]
    assert payload["unsettled"]["cutoff"]


def test_endpoint_requires_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    from conftest import StubLiteLLMClient, make_config, with_deferred_features

    from sabiroute.security.store import PostgresApiKeyStore

    # Same construction the sibling FS-002 admin test uses: a real Postgres-key
    # store bound to the sqlite engine, and an admin key in the environment.
    store = PostgresApiKeyStore("sqlite://", engine=_engine())
    state = build_gateway_state(
        config=with_deferred_features(make_config(), admin_extensions=True),
        client=StubLiteLLMClient(), key_store=store
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    app = create_app(state=state)

    with TestClient(app) as client:
        unauthorised = client.get("/admin/cost/reconciliation")
        authorised = client.get(
            "/admin/cost/reconciliation", headers=ADMIN_HEADERS
        )

    assert unauthorised.status_code in (401, 403)
    assert authorised.status_code == 200
    body = authorised.json()
    assert "by_currency" in body
    assert not FORBIDDEN_AGGREGATE_KEYS & set(body)
