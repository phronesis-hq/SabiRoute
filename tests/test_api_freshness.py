"""The freshness contract, asserted at the HTTP boundary.

Every admin read endpoint that feeds the console states when its snapshot was
produced and how long it stays current. These tests pin that contract, because
its whole purpose is that the client stops deciding staleness for itself: if
the headers disappear, the console silently reverts to a hardcoded threshold
and a poll-interval change quietly redefines "stale".

Fully synthetic: no live provider calls and no database.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.api.freshness import (
    AGGREGATE_MAX_AGE_SECONDS,
    CAPABILITIES_MAX_AGE_SECONDS,
    COUNTER_MAX_AGE_SECONDS,
    HEALTH_MAX_AGE_SECONDS,
    RECENT_MAX_AGE_SECONDS,
    SNAPSHOT_AT_HEADER,
    SNAPSHOT_MAX_AGE_HEADER,
    USAGE_MAX_AGE_SECONDS,
)
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "test-admin-secret-for-freshness"

TODAY = datetime.now(UTC).date()
YESTERDAY = TODAY - timedelta(days=1)

#: Every admin read the console fetches, and the max age it declares. The
#: console's own map is `ENDPOINTS` in web/dashboard/dashboard.js; the daily
#: ledger is fetched separately because its window is its own request.
CONSOLE_SOURCES = {
    "/admin/health": HEALTH_MAX_AGE_SECONDS,
    "/admin/metrics": COUNTER_MAX_AGE_SECONDS,
    "/admin/latency": AGGREGATE_MAX_AGE_SECONDS,
    "/admin/errors": COUNTER_MAX_AGE_SECONDS,
    "/admin/usage": AGGREGATE_MAX_AGE_SECONDS,
    "/admin/feature-flags": AGGREGATE_MAX_AGE_SECONDS,
    "/admin/usage/daily": USAGE_MAX_AGE_SECONDS,
    "/admin/usage/savings": USAGE_MAX_AGE_SECONDS,
    # SCIE-13 (phase 76): derived savings ledger.
    "/admin/requests/recent": RECENT_MAX_AGE_SECONDS,
    "/admin/gateway/capabilities": CAPABILITIES_MAX_AGE_SECONDS,
    # Tier A operator surfaces.
    "/admin/combos": HEALTH_MAX_AGE_SECONDS,
    "/admin/routing/health": HEALTH_MAX_AGE_SECONDS,
    "/admin/requests": RECENT_MAX_AGE_SECONDS,
    "/admin/pricing": CAPABILITIES_MAX_AGE_SECONDS,
    "/admin/costs": AGGREGATE_MAX_AGE_SECONDS,
    # FS-002: webhook delivery state.
    "/admin/webhooks": COUNTER_MAX_AGE_SECONDS,
    # FS-003: key inventory.
    "/admin/api-keys": COUNTER_MAX_AGE_SECONDS,
    # FS-007: per-protocol alias inventory. Config-derived, like capabilities.
    "/admin/api-endpoints": CAPABILITIES_MAX_AGE_SECONDS,
    "/admin/translate/scenarios": CAPABILITIES_MAX_AGE_SECONDS,
    "/admin/insights": CAPABILITIES_MAX_AGE_SECONDS,
    "/admin/transform/policy": CAPABILITIES_MAX_AGE_SECONDS,
    # FS-014 (phase 46.3): seat state read through the console.
}


@pytest.fixture
def client(monkeypatch):
    store = InMemoryApiKeyStore()
    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(),
        key_store=store,
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    with TestClient(create_app(state=state)) as c:
        yield c


def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


def assert_declares_freshness(response, expected_max_age: int) -> None:
    assert SNAPSHOT_AT_HEADER in response.headers
    assert SNAPSHOT_MAX_AGE_HEADER in response.headers
    assert response.headers[SNAPSHOT_MAX_AGE_HEADER] == str(expected_max_age)

    # The instant must be timezone-aware: a naive timestamp would be read in
    # the browser's zone and silently shift every "as of" on the page.
    produced = datetime.fromisoformat(response.headers[SNAPSHOT_AT_HEADER])
    assert produced.tzinfo is not None
    assert produced.utcoffset() is not None

    # A max age of zero would make every panel stale the instant it arrives.
    assert int(response.headers[SNAPSHOT_MAX_AGE_HEADER]) > 0


def test_health_states_when_its_snapshot_was_produced(client):
    response = client.get("/admin/health", headers=headers())
    assert response.status_code == 200
    assert_declares_freshness(response, HEALTH_MAX_AGE_SECONDS)


def test_daily_declares_its_own_max_age(client):
    response = client.get(
        "/admin/usage/daily",
        params={"from": YESTERDAY.isoformat(), "to": TODAY.isoformat()},
        headers=headers(),
    )
    assert response.status_code == 200
    assert_declares_freshness(response, USAGE_MAX_AGE_SECONDS)


def test_recent_requests_declare_a_shorter_max_age_than_the_ledger(client):
    response = client.get("/admin/requests/recent", headers=headers())
    assert response.status_code == 200
    assert_declares_freshness(response, RECENT_MAX_AGE_SECONDS)
    # The request ring ages faster than a daily aggregate; one shared max age
    # would have to be wrong for one of them, which is the defect this fixes.
    assert RECENT_MAX_AGE_SECONDS < USAGE_MAX_AGE_SECONDS


def test_freshness_metadata_is_not_in_the_payload(client):
    """``/admin/health`` is keyed by deployment name.

    A ``since`` field in the body would collide with a deployment that happens
    to be called ``since``, so freshness stays in headers.
    """
    response = client.get("/admin/health", headers=headers())
    body = response.json()
    assert isinstance(body, dict)
    assert SNAPSHOT_AT_HEADER not in body
    assert SNAPSHOT_MAX_AGE_HEADER not in body


@pytest.mark.parametrize(("path", "expected_max_age"), sorted(CONSOLE_SOURCES.items()))
def test_every_console_source_declares_freshness(client, path, expected_max_age):
    """No console source may fall back to the client's own guess.

    A source that omits these headers leaves the browser measuring freshness
    against a hardcoded threshold, which is the coupling this contract exists
    to remove. Each one is asserted separately so a regression names itself.
    """
    params = {}
    if path in ("/admin/usage/daily", "/admin/usage/savings"):
        params = {"from": YESTERDAY.isoformat(), "to": TODAY.isoformat()}
    response = client.get(path, params=params, headers=headers())
    assert response.status_code == 200, response.text
    assert_declares_freshness(response, expected_max_age)


def test_the_console_source_list_is_complete():
    """Keeps this file honest as the router grows.

    Without this, a new admin read endpoint could ship with no freshness
    declaration and nothing here would notice. Per-key credential routes are
    excluded: the console never fetches them, so they make no freshness claim
    to the operator.
    """
    from sabiroute.api.admin import router

    gets = {
        route.path
        for route in router.routes
        if "GET" in getattr(route, "methods", set())
    }
    per_key = {path for path in gets if "/api-keys/" in path}
    missing = (gets - per_key) - set(CONSOLE_SOURCES)
    assert not missing, (
        f"{sorted(missing)} are console-fed reads with no freshness "
        "declaration asserted here"
    )


def test_a_refused_window_claims_no_snapshot(client):
    """A 422 is not a snapshot, so it must not be dated like one.

    ``usage_daily`` declares freshness after its validation raises, on
    purpose: there is no reading to date when the window itself is invalid.
    If the headers leaked onto the error, the console would print an as-of
    line for a snapshot it never received.
    """
    response = client.get(
        "/admin/usage/daily",
        params={"from": TODAY.isoformat(), "to": TODAY.isoformat()},
        headers=headers(),
    )
    assert response.status_code == 422
    assert SNAPSHOT_AT_HEADER not in response.headers
    assert SNAPSHOT_MAX_AGE_HEADER not in response.headers
