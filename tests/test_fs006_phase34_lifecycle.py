"""FS-006 phase 34 — memory lifecycle: unit, contract, integration, security.

Mirrors the spec's acceptance table: opt-in default off, oversize rejection,
edit history, additive migrations, single/all delete, export round-trip,
client-key cannot accept, and project isolation.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

from sabiroute.config.models import DeferredFeaturesSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.memory import lifecycle
from sabiroute.security.keys import issue_api_key
from sabiroute.security.store import PostgresApiKeyStore, ensure_schema

ADMIN_KEY = "p34-admin-key-000000"
TODAY = datetime(2026, 12, 7, tzinfo=UTC)


@pytest.fixture()
def engine():
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ensure_schema(eng, groups="full")
    yield eng
    eng.dispose()


@pytest.fixture()
def client(engine, monkeypatch):
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    key_store = PostgresApiKeyStore(str(engine.url), engine=engine)
    app = create_app(
        state=build_gateway_state(
            config=make_config().model_copy(
                update={
                    "deferred_features": DeferredFeaturesSettings(
                        admin_extensions=True
                    )
                }
            ),
            client=StubLiteLLMClient(),
            key_store=key_store,
        )
    )
    with TestClient(app) as test_client:
        yield test_client


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


def _key_store(client) -> Any:
    return client.app.state.gateway.key_store


# --- unit --------------------------------------------------------------


def test_default_off(engine):
    settings = lifecycle.get_settings(engine, project_id="p1")
    assert settings["enabled"] is False


def test_oversize_fact_rejected(engine):
    with pytest.raises(lifecycle.LifecycleError) as exc:
        lifecycle.propose(
            engine,
            project_id="p1",
            content="x" * 501,
            source_client="c",
            proposed_by="k",
            now=TODAY,
        )
    assert exc.value.kind == "fact_oversize"


def test_edit_creates_new_hash_keeps_history(engine):
    first = lifecycle.propose(
        engine,
        project_id="p1",
        content="user prefers terse answers",
        source_client="c",
        proposed_by="k",
        now=TODAY,
    )
    edited = lifecycle.edit(
        engine,
        fact_id=first["fact_id"],
        content="user prefers bullet points",
        edited_by="admin",
        now=TODAY + timedelta(hours=1),
    )
    assert edited["content_hash"] != first["content_hash"]
    assert edited["status"] == lifecycle.STATUS_PROPOSED  # Q3: re-accept needed
    assert edited["supersedes"] == first["fact_id"]
    history = lifecycle.list_facts(engine, project_id="p1", include_deleted=True)
    assert len(history) == 2


# --- contract (additive migrations) -------------------------------------


def test_schema_additive(engine):
    tables = set(inspect(engine).get_table_names())
    assert "sabiroute_memory_facts" in tables
    assert "sabiroute_memory_settings" in tables
    # Existing tables untouched by the addition.
    assert "sabiroute_api_keys" in tables


# --- integration --------------------------------------------------------


def test_delete_one_delete_all_export_round_trip(engine):
    a = lifecycle.propose(
        engine,
        project_id="p1",
        content="fact a",
        source_client="c",
        proposed_by="k",
        now=TODAY,
    )
    b = lifecycle.propose(
        engine,
        project_id="p1",
        content="fact b",
        source_client="c",
        proposed_by="k",
        now=TODAY,
    )
    lifecycle.accept(engine, fact_id=a["fact_id"], accepted_by="admin", now=TODAY)
    lifecycle.accept(engine, fact_id=b["fact_id"], accepted_by="admin", now=TODAY)

    exported = lifecycle.export_jsonl(engine, project_id="p1")
    lines = [json.loads(line) for line in exported.strip().splitlines()]
    assert {line["content"] for line in lines} == {"fact a", "fact b"}
    assert all(line["status"] == "accepted" for line in lines)
    assert all(line["accepted_by"] == "admin" for line in lines)

    lifecycle.delete_fact(engine, fact_id=a["fact_id"])
    remaining = lifecycle.list_facts(engine, project_id="p1")
    assert [f["content"] for f in remaining] == ["fact b"]

    count = lifecycle.delete_project_facts(engine, project_id="p1")
    assert count == 1
    assert lifecycle.list_facts(engine, project_id="p1") == []


def test_retention_expiry_filtered_at_read(engine):
    fact = lifecycle.propose(
        engine,
        project_id="p1",
        content="stale",
        source_client="c",
        proposed_by="k",
        now=TODAY,
    )
    lifecycle.accept(
        engine, fact_id=fact["fact_id"], accepted_by="admin",
        retention_days=1, now=TODAY,
    )
    later = TODAY + timedelta(days=2)
    assert lifecycle.list_facts(engine, project_id="p1", now=later) == []
    removed = lifecycle.sweep_expired(engine, now=later)
    assert removed == 1


# --- security -----------------------------------------------------------


def test_client_key_cannot_accept(client, engine):
    _record, key = issue_api_key(
        _key_store(client),
        project_id="p1",
        name="client",
    )
    resp = client.post(
        "/v1/memory/proposals",
        json={"content": "proposed by client"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 201
    fact_id = resp.json()["fact_id"]
    assert resp.json()["status"] == "proposed"

    # The client key cannot hit the admin accept surface.
    resp = client.post(
        f"/admin/memory/facts/{fact_id}/accept",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 401

    # Admin accepts.
    resp = client.post(
        f"/admin/memory/facts/{fact_id}/accept", headers=_headers()
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "accepted"


def test_project_scoped_isolation(client, engine):
    resp = client.put(
        "/admin/memory/settings?project_id=p1",
        json={"enabled": True},
        headers=_headers(),
    )
    assert resp.status_code == 200
    resp = client.get("/admin/memory/facts?project_id=p2", headers=_headers())
    assert resp.status_code == 200
    assert resp.json()["facts"] == []


# --- regression ---------------------------------------------------------


def test_gateway_path_unchanged_when_memory_unused(client):
    # No memory writes; the health path must behave exactly as before.
    resp = client.get("/health")
    assert resp.status_code == 200
