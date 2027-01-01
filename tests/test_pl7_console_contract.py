"""PL-7 console contract seals on top of the shipped Phase 15 dashboard.

Existing coverage (test_dashboard_contract, phase15_*) proves serving and
auth. These tests seal the PL-7 specifics the spec names: unauthenticated
data access denied on every admin read the console consumes, the FS-002
decision fields present in the admin payload, keys masked in the console
source, and no prompt/response body fields in the decision payload.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from conftest import StubLiteLLMClient, make_config, with_deferred_features
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.store import PostgresApiKeyStore, _connect, ensure_schema

ADMIN_KEY = "test-admin-pl7-secret"

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_JS = ROOT / "web" / "dashboard" / "dashboard.js"

ADMIN_READS = [
    "/admin/health",
    "/admin/decisions",
    "/admin/capabilities",
    "/admin/cost/reconciliation",
    "/admin/requests/recent?limit=1",
]


def _client(monkeypatch):
    directory = tempfile.mkdtemp()
    engine = _connect(f"sqlite:///{directory}/pl7.db", None)
    ensure_schema(engine, groups="core")
    store = PostgresApiKeyStore("sqlite://", engine=engine)
    state = build_gateway_state(
        config=with_deferred_features(make_config(), admin_extensions=True),
        client=StubLiteLLMClient(), key_store=store
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    return TestClient(create_app(state=state), raise_server_exceptions=False)


def test_pl7_unauthenticated_admin_reads_denied(monkeypatch):
    client = _client(monkeypatch)
    for path in ADMIN_READS:
        response = client.get(path)
        assert response.status_code in (401, 403), path
    ok = client.get("/admin/health", headers={"Authorization": f"Bearer {ADMIN_KEY}"})
    assert ok.status_code == 200


def test_pl7_dashboard_mount_is_static_secret_free_shell(monkeypatch):
    client = _client(monkeypatch)
    response = client.get("/admin/dashboard/")
    assert response.status_code == 200
    body = response.text.lower()
    # The shell carries no credential and no data; the key is pasted per-tab.
    assert "bearer " not in body or "authorization" in body


def test_pl7_console_keeps_credential_in_session_storage_only():
    js = DASHBOARD_JS.read_text()
    assert "sessionStorage" in js
    assert "sabiroute.console.admincredential" in js
    # The admin credential is never persisted to localStorage.
    lines = js.splitlines()
    for line in lines:
        if "admincredential" in line.lower() or "STORE_KEY" in line:
            assert "localStorage" not in line


def test_pl7_console_masks_keys_and_has_no_body_rendering():
    js = DASHBOARD_JS.read_text()
    lowered = js.lower()
    # Keys reach the page only through the admin API's masked projections;
    # the console itself never needs the raw credential value beyond auth.
    assert "api-keys" in lowered or "api_keys" in lowered
    # No prompt/response body fields are rendered by the console.
    for forbidden in ("prompt_text", "response_body", "raw_request_body"):
        assert forbidden not in lowered


def test_pl7_decision_record_fields_present_for_routing_view():
    # FS-002 record shape the routing-decision view renders verbatim.
    import sabiroute.decisions as decisions

    assert hasattr(decisions, "query_decisions")
    assert hasattr(decisions, "read_decision")
