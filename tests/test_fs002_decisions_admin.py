"""FS-002 acceptance: the admin read surface.

Covers the spec's API rows and its negative/security row: non-admin is
rejected, and no prompt text can appear in either representation.
"""

from __future__ import annotations

import tempfile
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import pytest
from conftest import StubLiteLLMClient, make_config, with_deferred_features
from fastapi.testclient import TestClient

from sabiroute.decisions import (
    DecisionEventRecord,
    DecisionRecord,
    write_decision,
)
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.store import PostgresApiKeyStore, _connect, ensure_schema

ADMIN_KEY = "test-admin-fs002-secret"


@pytest.fixture
def engine():
    directory = tempfile.mkdtemp()
    eng = _connect(f"sqlite:///{directory}/fs002.db", None)
    ensure_schema(eng, groups="core")
    yield eng
    eng.dispose()


def _make_app(monkeypatch, engine):
    """Isolated app whose key store carries a real engine, per project convention."""
    store = PostgresApiKeyStore("sqlite://", engine=engine)
    state = build_gateway_state(
        config=with_deferred_features(make_config(), admin_extensions=True),
        client=StubLiteLLMClient(), key_store=store
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    return create_app(state=state)


def _seed(engine, request_id="req-1", **overrides):
    values = {
        "logical_request_id": request_id,
        "request_type": "chat",
        "policy_id": "fast",
        "selected_deployment": "a",
        "selection_reason": "priority",
        "candidates": ({"deployment": "a", "eligible": True},),
        "events": (
            DecisionEventRecord(deployment_id="a", action="attempted", attempt=1),
            DecisionEventRecord(deployment_id="a", action="succeeded", attempt=1),
        ),
    }
    values.update(overrides)
    record = DecisionRecord(**values)
    assert write_decision(engine, record) is True
    return record


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


_UNSET = object()


def _get(app, path, headers=_UNSET):
    # A sentinel rather than ``headers or default``: an explicit empty dict is
    # the unauthenticated case the security tests need to exercise.
    resolved = _auth() if headers is _UNSET else headers
    with TestClient(app) as client:
        return client.get(path, headers=resolved)


# --- decisions read ----------------------------------------------------------


def test_decision_returns_ordered_events(monkeypatch, engine):
    _seed(engine)
    response = _get(_make_app(monkeypatch, engine), "/admin/decisions/req-1")
    assert response.status_code == 200
    body = response.json()
    assert body["logical_request_id"] == "req-1"
    assert [event["action"] for event in body["events"]] == ["attempted", "succeeded"]
    assert [event["ordinal"] for event in body["events"]] == [0, 1]


def test_unknown_decision_is_404_not_blank(monkeypatch, engine):
    assert _get(_make_app(monkeypatch, engine), "/admin/decisions/nope").status_code == 404


def test_listing_is_bounded_and_reports_total(monkeypatch, engine):
    for index in range(3):
        _seed(engine, request_id=f"req-{index}")
    body = _get(_make_app(monkeypatch, engine), "/admin/decisions?limit=2").json()
    assert len(body["items"]) == 2
    assert body["total"] == 3


def test_listing_rejects_out_of_range_limit(monkeypatch, engine):
    assert (
        _get(_make_app(monkeypatch, engine), "/admin/decisions?limit=500").status_code == 422
    )


def test_listing_rejects_bad_timestamp_rather_than_widening_the_window(monkeypatch, engine):
    assert (
        _get(_make_app(monkeypatch, engine), "/admin/decisions?since=yesterday").status_code
        == 422
    )


def test_listing_filters_by_deployment(monkeypatch, engine):
    _seed(engine, request_id="req-a")
    _seed(
        engine,
        request_id="req-b",
        events=(DecisionEventRecord(deployment_id="b", action="attempted", attempt=1),),
    )
    body = _get(_make_app(monkeypatch, engine), "/admin/decisions?deployment=b").json()
    assert body["total"] == 1
    assert body["items"][0]["logical_request_id"] == "req-b"


def test_listing_filters_by_reason_code(monkeypatch, engine):
    _seed(engine, request_id="req-a")
    _seed(
        engine,
        request_id="req-c",
        events=(
            DecisionEventRecord(
                deployment_id="a", action="excluded", reason_code="evidence_expired"
            ),
        ),
    )
    body = _get(
        _make_app(monkeypatch, engine), "/admin/decisions?reason_code=evidence_expired"
    ).json()
    assert body["total"] == 1
    assert body["items"][0]["logical_request_id"] == "req-c"


def test_listing_filters_by_time_window(monkeypatch, engine):
    _seed(engine, request_id="old", created_at=datetime.now(UTC) - timedelta(days=10))
    _seed(engine, request_id="new", created_at=datetime.now(UTC))
    # URL-encode: a literal "+00:00" offset would decode to a space and the
    # endpoint would (correctly) reject it as malformed.
    since = quote((datetime.now(UTC) - timedelta(days=1)).isoformat(), safe="")
    body = _get(_make_app(monkeypatch, engine), f"/admin/decisions?since={since}").json()
    assert body["total"] == 1
    assert body["items"][0]["logical_request_id"] == "new"


# --- capabilities read -------------------------------------------------------


def test_capabilities_reports_declared_values(monkeypatch, engine):
    response = _get(_make_app(monkeypatch, engine), "/admin/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert "capabilities" in body
    assert isinstance(body["capabilities"], list)
    assert body["evidence_configured"] is False


# --- negative / security -----------------------------------------------------


@pytest.mark.parametrize(
    "path", ["/admin/capabilities", "/admin/decisions", "/admin/decisions/req-1"]
)
def test_non_admin_is_rejected_on_every_endpoint(monkeypatch, engine, path):
    response = _get(_make_app(monkeypatch, engine), path, headers={})
    assert response.status_code in (401, 403)


def test_wrong_admin_key_is_rejected(monkeypatch, engine):
    _seed(engine)
    response = _get(
        _make_app(monkeypatch, engine),
        "/admin/decisions/req-1",
        headers={"Authorization": "Bearer wrong-key"},
    )
    assert response.status_code in (401, 403)


def test_no_prompt_text_can_appear_in_the_decision_representation(monkeypatch, engine):
    """The record is redacted at write time, so there is nothing to leak."""
    _seed(engine)
    payload = _get(_make_app(monkeypatch, engine), "/admin/decisions/req-1").text
    for forbidden in ("prompt", "completion_text", "user_content"):
        assert forbidden not in payload

