"""Focused regressions for IDEM-06R-02 activation overwrite and IDEM-06R-03 readiness."""

from __future__ import annotations

import os

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, provision_test_key
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.pool import StaticPool

from sabiroute.gateway import build_gateway_state
from sabiroute.idempotency import (
    IDEMPOTENCY_BLIND_INDEX_ENV,
    PostgresIdempotencyStore,
    blind_index_key_fingerprint,
)
from sabiroute.main import create_app
from sabiroute.security.store import _IDEMPOTENCY_ACTIVATION, ensure_schema


def _sqlite_store(key: bytes) -> PostgresIdempotencyStore:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ensure_schema(engine, groups="full")
    store = PostgresIdempotencyStore("sqlite://", blind_index_key=key)
    store._engine = engine
    return store


def test_activation_refuses_different_blind_index_key(monkeypatch: pytest.MonkeyPatch) -> None:
    key_a = bytes(range(32))
    key_b = bytes(reversed(key_a))
    store_a = _sqlite_store(key_a)
    assert store_a.activate()
    assert store_a.ready()

    store_b = PostgresIdempotencyStore("sqlite://", blind_index_key=key_b)
    store_b._engine = store_a._engine
    assert not store_b.activate()
    assert not store_b.ready()
    assert store_a.ready()

    with store_a._engine.connect() as connection:
        row = connection.execute(
            select(_IDEMPOTENCY_ACTIVATION).where(_IDEMPOTENCY_ACTIVATION.c.id == "batch-a")
        ).mappings().one()
    assert row["blind_index_key_fingerprint"] == blind_index_key_fingerprint(key_a)
    assert row["state"] == "ACTIVATED"
    monkeypatch.delenv(IDEMPOTENCY_BLIND_INDEX_ENV, raising=False)


def test_activation_refuses_incompatible_activated_row() -> None:
    key = bytes(range(32))
    store = _sqlite_store(key)
    assert store.activate()
    with store._engine.begin() as connection:
        connection.execute(
            update(_IDEMPOTENCY_ACTIVATION)
            .where(_IDEMPOTENCY_ACTIVATION.c.id == "batch-a")
            .values(schema_revision="incompatible")
        )
    assert not store.activate()
    assert not store.ready()


def test_activation_is_idempotent_with_same_key() -> None:
    store = _sqlite_store(bytes(range(32)))
    assert store.activate()
    assert store.activate()
    assert store.ready()


class _DurableStore:
    durable = True

    def __init__(self, ready: bool) -> None:
        self._ready = ready

    def ready(self) -> bool:
        return self._ready


@pytest.mark.parametrize(("durable_ready", "expected"), [(True, 200), (False, 503)])
def test_readiness_honours_durable_store_state(durable_ready: bool, expected: int) -> None:
    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    provision_test_key(state)
    state.idempotency = _DurableStore(durable_ready)
    app = create_app(state=state)

    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == expected
    assert response.json() == {"status": "ready" if expected == 200 else "not_ready"}


@pytest.mark.skipif(not os.environ.get("SABIROUTE_TEST_PG_URL"), reason="PG URL unset")
def test_pg_activation_refuses_key_overwrite() -> None:
    url = os.environ["SABIROUTE_TEST_PG_URL"]
    key_a = bytes(range(32))
    key_b = bytes(reversed(key_a))
    store_a = PostgresIdempotencyStore(url, blind_index_key=key_a)
    ensure_schema(store_a._engine, groups="full")
    assert store_a.activate()
    store_b = PostgresIdempotencyStore(url, blind_index_key=key_b)
    assert not store_b.activate()
    assert not store_b.ready()
    with store_a._engine.connect() as connection:
        row = connection.execute(
            select(_IDEMPOTENCY_ACTIVATION).where(_IDEMPOTENCY_ACTIVATION.c.id == "batch-a")
        ).mappings().one()
    assert row["blind_index_key_fingerprint"] == blind_index_key_fingerprint(key_a)
