"""FS-011 (phase 42) -- outcome capture.

Mirrors the spec's acceptance table: a valid write, an idempotent retry, a
correction that supersedes without overwriting, every refusal in section 2.3,
``unknown`` as the default for a request nobody reported, a read-time
aggregate that keeps ``unknown`` out of the success numerator, retention,
store-down, flag-off, and a metadata-only export.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from sabiroute import outcomes
from sabiroute.config.models import OutcomeSettings
from sabiroute.decisions import DecisionRecord, write_decision
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.auth import require_client_key
from sabiroute.security.keys import issue_api_key, revoke_api_key, rotate_api_key
from sabiroute.security.store import (
    _API_KEYS,
    _REQUEST_USAGE,
    _ROUTE_DECISION,
    PostgresApiKeyStore,
    ensure_schema,
)

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)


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


def _enabled_config() -> Any:
    base = make_config()
    return base.model_copy(
        update={"outcomes": OutcomeSettings(enabled=True, retention_days=90)}
    )


def _app(engine, *, enabled: bool = True) -> TestClient:
    config = _enabled_config() if enabled else make_config()
    key_store = PostgresApiKeyStore(str(engine.url), engine=engine)
    app = create_app(
        state=build_gateway_state(
            config=config, client=StubLiteLLMClient(), key_store=key_store
        )
    )
    return TestClient(app)


@pytest.fixture()
def client(engine):
    with _app(engine) as test_client:
        yield test_client


@pytest.fixture()
def key(engine):
    store = PostgresApiKeyStore(str(engine.url), engine=engine)
    _record, token = issue_api_key(store, project_id="p42", name="outcome-writer")
    return token


def _headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def _seed_decision(engine, logical_request_id: str) -> None:
    write_decision(engine, DecisionRecord(logical_request_id=logical_request_id))
    with engine.begin() as connection:
        key = connection.execute(
            select(_API_KEYS.c.key_id, _API_KEYS.c.project_id).where(
                _API_KEYS.c.project_id == "p42"
            )
        ).first()
        if key is not None:
            connection.execute(
                _REQUEST_USAGE.insert().values(
                    request_id=logical_request_id,
                    key_id=key.key_id,
                    project_id=key.project_id,
                    created_at=NOW,
                    routing_decisions=[],
                    pre_routing_features=[],
                    cost_source="unknown",
                )
            )


def _seed_usage(
    engine,
    *,
    logical_request_id: str,
    key_id: str,
    project_id: str,
) -> None:
    write_decision(engine, DecisionRecord(logical_request_id=logical_request_id))
    with engine.begin() as connection:
        connection.execute(
            _REQUEST_USAGE.insert().values(
                request_id=logical_request_id,
                key_id=key_id,
                project_id=project_id,
                created_at=NOW,
                routing_decisions=[],
                pre_routing_features=[],
                cost_source="unknown",
            )
        )


def _body(logical_request_id: str, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "format": 1,
        "logical_request_id": logical_request_id,
        "source": "gateway",
        "outcome": "success",
        "error_class": None,
        "latency_ms": 1840,
        "attempts": 2,
        "tokens": {"prompt": 1204, "completion": 380},
        "cost_usd": 0.0042,
        "cost_basis": "provider",
        "fallback_used": False,
        "user_signal": None,
    }
    body.update(overrides)
    return body


def test_write_returns_201_and_is_readable(client, engine, key):
    """Acceptance 1: a valid outcome is stored and read back."""
    _seed_decision(engine, "lr_write")
    response = client.post(
        "/v1/outcomes", json=_body("lr_write"), headers=_headers(key)
    )
    assert response.status_code == 201
    stored = response.json()
    assert stored["outcome"] == "success"
    assert stored["supersedes"] is None

    read = client.get("/v1/outcomes/lr_write", headers=_headers(key))
    assert read.status_code == 200
    payload = read.json()
    assert payload["outcome"] == "success"
    assert len(payload["records"]) == 1
    assert payload["records"][0]["cost_usd"] == pytest.approx(0.0042)


def test_cross_key_outcome_access_is_denied(client, engine, key):
    """S1: outcome records and queries stay bound to the authenticated key."""
    _seed_decision(engine, "lr_owned")
    write = client.post(
        "/v1/outcomes",
        json=_body("lr_owned"),
        headers=_headers(key),
    )
    assert write.status_code == 201

    store = PostgresApiKeyStore(str(engine.url), engine=engine)
    _record_b, token_b = issue_api_key(
        store,
        project_id="p43",
        name="other-key",
    )

    read = client.get("/v1/outcomes/lr_owned", headers=_headers(token_b))
    assert read.status_code == 200
    assert read.json()["records"] == []
    assert read.json()["outcome"] == "unknown"

    listed = client.get("/v1/outcomes", headers=_headers(token_b))
    assert listed.status_code == 200
    assert listed.json()["records"] == []
    assert listed.json()["aggregates"]["records"] == 0

    supersede = client.post(
        "/v1/outcomes",
        json=_body("lr_owned", outcome="partial"),
        headers=_headers(token_b),
    )
    assert supersede.status_code == 404
    assert supersede.json()["detail"]["error"]["type"] == "unknown_request"


def test_same_project_different_keys_are_isolated(client, engine):
    store = PostgresApiKeyStore(str(engine.url), engine=engine)
    record_a, token_a = issue_api_key(store, project_id="p42", name="key-a")
    record_b, token_b = issue_api_key(store, project_id="p42", name="key-b")
    _seed_usage(
        engine,
        logical_request_id="lr_same_project",
        key_id=record_a.key_id,
        project_id="p42",
    )

    written = client.post(
        "/v1/outcomes",
        json=_body("lr_same_project"),
        headers=_headers(token_a),
    )
    assert written.status_code == 201

    read = client.get(
        "/v1/outcomes/lr_same_project",
        headers=_headers(token_b),
    )
    assert read.status_code == 200
    assert read.json()["records"] == []
    assert read.json()["outcome"] == "unknown"

    listed = client.get("/v1/outcomes", headers=_headers(token_b))
    assert listed.status_code == 200
    assert listed.json()["records"] == []


def test_rotated_key_lineage_retains_outcome_access(client, engine):
    store = PostgresApiKeyStore(str(engine.url), engine=engine)
    old_record, old_token = issue_api_key(store, project_id="p42", name="rotating")
    _seed_usage(
        engine,
        logical_request_id="lr_rotated",
        key_id=old_record.key_id,
        project_id="p42",
    )

    written = client.post(
        "/v1/outcomes",
        json=_body("lr_rotated"),
        headers=_headers(old_token),
    )
    assert written.status_code == 201

    rotated = rotate_api_key(store, old_record.key_id)
    assert rotated is not None
    new_record, new_token = rotated
    assert new_record.lineage_id == old_record.lineage_id

    read = client.get(
        "/v1/outcomes/lr_rotated",
        headers=_headers(new_token),
    )
    assert read.status_code == 200
    assert read.json()["outcome"] == "success"
    assert len(read.json()["records"]) == 1


def test_revoked_key_cannot_read_or_write_outcomes(client, engine):
    store = PostgresApiKeyStore(str(engine.url), engine=engine)
    record, token = issue_api_key(store, project_id="p42", name="revocable")
    _seed_usage(
        engine,
        logical_request_id="lr_revoked",
        key_id=record.key_id,
        project_id="p42",
    )

    assert revoke_api_key(store, record.key_id) is True

    written = client.post(
        "/v1/outcomes",
        json=_body("lr_revoked"),
        headers=_headers(token),
    )
    read = client.get(
        "/v1/outcomes/lr_revoked",
        headers=_headers(token),
    )
    listed = client.get("/v1/outcomes", headers=_headers(token))

    assert written.status_code == 401
    assert read.status_code == 401
    assert listed.status_code == 401


def test_identical_write_is_idempotent(client, engine, key):
    """Acceptance 2: the same body twice stores one row and answers 200."""
    _seed_decision(engine, "lr_idem")
    first = client.post("/v1/outcomes", json=_body("lr_idem"), headers=_headers(key))
    second = client.post("/v1/outcomes", json=_body("lr_idem"), headers=_headers(key))
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["outcome_id"] == first.json()["outcome_id"]
    read = client.get("/v1/outcomes/lr_idem", headers=_headers(key))
    assert len(read.json()["records"]) == 1


def test_correction_supersedes_and_retains_history(client, engine, key):
    """Acceptance 3: a correction is appended, never overwritten."""
    _seed_decision(engine, "lr_fix")
    first = client.post("/v1/outcomes", json=_body("lr_fix"), headers=_headers(key))
    correction = client.post(
        "/v1/outcomes",
        json=_body("lr_fix", outcome="partial"),
        headers=_headers(key),
    )
    assert correction.status_code == 201
    assert correction.json()["supersedes"] == first.json()["outcome_id"]

    read = client.get("/v1/outcomes/lr_fix", headers=_headers(key))
    records = read.json()["records"]
    assert len(records) == 2
    assert read.json()["outcome"] == "partial"


def test_content_field_is_refused_not_stripped(client, engine, key):
    """Acceptance 4: content is a hard 400 naming the offending field."""
    _seed_decision(engine, "lr_content")
    response = client.post(
        "/v1/outcomes",
        json=_body("lr_content", prompt="tell me a secret"),
        headers=_headers(key),
    )
    assert response.status_code == 400
    error = response.json()["detail"]["error"]
    assert error["type"] == "content_not_permitted"
    assert error["field"] == "prompt"
    read = client.get("/v1/outcomes/lr_content", headers=_headers(key))
    assert read.json()["records"] == []


@pytest.mark.parametrize("field", ["messages", "completion", "content", "tool_args"])
def test_every_content_field_is_refused(client, engine, key, field):
    _seed_decision(engine, f"lr_{field}")
    response = client.post(
        "/v1/outcomes",
        json=_body(f"lr_{field}", **{field: "payload"}),
        headers=_headers(key),
    )
    assert response.status_code == 400
    assert response.json()["detail"]["error"]["field"] == field


def test_unknown_logical_request_is_404(client, key):
    """Acceptance 5: an outcome with no decision record is an orphan (D-4)."""
    response = client.post(
        "/v1/outcomes", json=_body("lr_orphan"), headers=_headers(key)
    )
    assert response.status_code == 404
    assert response.json()["detail"]["error"]["type"] == "unknown_request"


def test_invalid_outcome_is_refused(client, engine, key):
    """Acceptance 6: ``outcome`` is a closed set."""
    _seed_decision(engine, "lr_bad")
    response = client.post(
        "/v1/outcomes",
        json=_body("lr_bad", outcome="great"),
        headers=_headers(key),
    )
    assert response.status_code == 400
    assert response.json()["detail"]["error"]["type"] == "invalid_outcome"


def test_invalid_error_class_is_refused(client, engine, key):
    _seed_decision(engine, "lr_bad_err")
    response = client.post(
        "/v1/outcomes",
        json=_body("lr_bad_err", outcome="failure", error_class="boom: trace"),
        headers=_headers(key),
    )
    assert response.status_code == 400
    assert response.json()["detail"]["error"]["type"] == "invalid_error_class"


def test_invalid_cost_basis_is_refused(client, engine, key):
    """F42-1: ``cost_basis`` is bounded by its column, so it is validated."""
    _seed_decision(engine, "lr_cost")
    for bad in ("x" * 17, 42, ""):
        response = client.post(
            "/v1/outcomes",
            json=_body("lr_cost", cost_basis=bad),
            headers=_headers(key),
        )
        assert response.status_code == 400, bad
        assert response.json()["detail"]["error"]["type"] == "invalid_field"
        assert response.json()["detail"]["error"]["field"] == "cost_basis"


def test_no_record_reads_as_unknown(client, engine, key):
    """Acceptance 7: absence is ``unknown``, never ``success``."""
    _seed_decision(engine, "lr_silent")
    read = client.get("/v1/outcomes/lr_silent", headers=_headers(key))
    assert read.status_code == 200
    assert read.json()["outcome"] == "unknown"
    assert read.json()["records"] == []


def test_aggregate_keeps_unknown_out_of_the_numerator(client, engine, key):
    """Acceptance 8: ``unknown`` is separate and the denominator is stated."""
    _seed_decision(engine, "lr_a")
    _seed_decision(engine, "lr_b")
    _seed_decision(engine, "lr_c")
    client.post("/v1/outcomes", json=_body("lr_a"), headers=_headers(key))
    client.post(
        "/v1/outcomes",
        json=_body("lr_b", outcome="failure", error_class="timeout"),
        headers=_headers(key),
    )
    client.post(
        "/v1/outcomes", json=_body("lr_c", outcome="unknown"), headers=_headers(key)
    )

    summary = outcomes.aggregate(engine)
    assert summary["counts"]["success"] == 1
    assert summary["counts"]["failure"] == 1
    assert summary["counts"]["unknown"] == 1
    assert summary["success_numerator"] == 1
    assert summary["denominator"] == 3
    assert summary["success_rate"] == pytest.approx(1 / 3)


def test_aggregate_counts_unreported_decisions_as_unknown(engine):
    """Section 1.1: a decision with no outcome stays in the denominator."""
    _seed_decision(engine, "lr_reported")
    _seed_decision(engine, "lr_nothing")
    outcomes.record(engine, payload=_body("lr_reported"), now=NOW)

    summary = outcomes.aggregate(engine)
    assert summary["denominator"] == 2
    assert summary["counts"]["success"] == 1
    assert summary["counts"]["unknown"] == 1
    assert summary["success_rate"] == pytest.approx(0.5)


def test_retention_sweep_deletes_outcome_but_keeps_decision(engine):
    """Acceptance 9: expiry removes the outcome; the decision stays."""
    _seed_decision(engine, "lr_old")
    outcomes.record(engine, payload=_body("lr_old"), now=NOW)

    removed = outcomes.sweep_expired(engine, now=NOW + timedelta(days=91))
    assert removed == 1
    assert outcomes.records_for(engine, "lr_old") == []
    with engine.connect() as connection:
        rows = connection.execute(
            select(_ROUTE_DECISION.c.logical_request_id).where(
                _ROUTE_DECISION.c.logical_request_id == "lr_old"
            )
        ).all()
    assert len(rows) == 1
    assert outcomes.current_outcome(outcomes.records_for(engine, "lr_old")) == "unknown"


def test_record_outside_retention_window_is_410(client, engine, key):
    _seed_decision(engine, "lr_stale")
    stale = (NOW - timedelta(days=200)).isoformat()
    response = client.post(
        "/v1/outcomes",
        json=_body("lr_stale", recorded_at=stale),
        headers=_headers(key),
    )
    assert response.status_code == 410
    assert response.json()["detail"]["error"]["type"] == "expired"


def test_store_down_on_read_is_503_not_an_empty_list(engine):
    """Acceptance 10: an unavailable store never answers ``no outcomes``."""
    app = create_app(
        state=build_gateway_state(
            config=_enabled_config(),
            client=StubLiteLLMClient(),
            key_store=None,
        )
    )
    app.dependency_overrides[require_client_key] = lambda: object()
    with TestClient(app) as test_client:
        response = test_client.get("/v1/outcomes/anything")
    assert response.status_code == 503
    assert response.json()["detail"]["error"]["type"] == "outcome_store_unavailable"


def test_flag_off_returns_404_and_stores_nothing(engine):
    """Acceptance 11: with the flag off the surface is absent, not idle."""
    key_store = PostgresApiKeyStore(str(engine.url), engine=engine)
    app = create_app(
        state=build_gateway_state(
            config=make_config(), client=StubLiteLLMClient(), key_store=key_store
        )
    )
    app.dependency_overrides[require_client_key] = lambda: object()
    with TestClient(app) as test_client:
        response = test_client.post("/v1/outcomes", json=_body("lr_off"))
        # Check inside the client's lifetime: the in-memory engine is pooled
        # through a single connection, so it is only the same database while
        # the app is running.
        assert outcomes.records_for(engine, "lr_off") == []
    assert response.status_code == 404


def test_export_is_metadata_only(engine):
    """Acceptance 12: the export carries no content field."""
    _seed_decision(engine, "lr_export")
    outcomes.record(engine, payload=_body("lr_export"), now=NOW)
    lines = outcomes.export_jsonl(engine)
    assert lines.strip()
    row = json.loads(lines.splitlines()[0])
    for field in outcomes.CONTENT_FIELDS:
        assert field not in row
    assert row["logical_request_id"] == "lr_export"
    assert row["outcome"] == "success"


def test_corrections_beyond_the_cap_are_refused(engine):
    """Section 6: ``max_records_per_request`` bounds corrections."""
    _seed_decision(engine, "lr_cap")
    for index in range(2):
        outcomes.record(
            engine,
            payload=_body("lr_cap", latency_ms=index + 1),
            max_records_per_request=2,
            now=NOW,
        )
    with pytest.raises(outcomes.OutcomeError) as caught:
        outcomes.record(
            engine,
            payload=_body("lr_cap", latency_ms=99),
            max_records_per_request=2,
            now=NOW,
        )
    assert caught.value.kind == "too_many_records"


def test_closed_sets_match_the_spec():
    """The vocabularies are the spec's, exactly."""
    assert outcomes.OUTCOMES == {
        "success",
        "failure",
        "partial",
        "abandoned",
        "unknown",
    }
    assert outcomes.ERROR_CLASSES == {
        "provider_error",
        "timeout",
        "rate_limited",
        "auth",
        "invalid_request",
        "capability_mismatch",
        "budget_exceeded",
        "cancelled",
        "internal",
    }
    assert outcomes.USER_SIGNALS == {"accepted", "rejected", "edited"}
