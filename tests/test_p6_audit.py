"""P-6 slice 3 (phase 54) — append-only audit of admin writes.

Per ``docs/planning/parking-lot/P-6_tenant_rbac_sso.md`` §3-§4:

* Every admin write records actor, action, target, before/after digest and
  timestamp.
* The trail is append-only; a correction supersedes, never overwrites.
* No body and no credential is ever stored.
* Off by default: an unconfigured deployment records nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient

from sabiroute.api.audit_admin import AUDIT_ENV, audit_enabled
from sabiroute.config.models import DeferredFeaturesSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.audit import (
    AuditTrail,
    credential_digest,
    digest_bytes,
    is_audited,
    record_admin_write,
    summarise,
)

ADMIN_KEY = "test-admin-p6-audit-secret"


# --- what is audited -------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/admin/keys"), ("DELETE", "/admin/cache"), ("PUT", "/admin/config")],
)
def test_admin_writes_are_audited(method: str, path: str) -> None:
    assert is_audited(method, path) is True


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/admin/keys"),
        ("HEAD", "/admin/cache"),
        ("POST", "/v1/chat/completions"),
    ],
)
def test_reads_and_client_traffic_are_not_audited(method: str, path: str) -> None:
    assert is_audited(method, path) is False


def test_the_flag_is_off_by_default() -> None:
    assert audit_enabled({}) is False
    assert audit_enabled({AUDIT_ENV: "1"}) is True
    assert audit_enabled({AUDIT_ENV: "no"}) is False


# --- digests ---------------------------------------------------------------


def test_digests_are_sha256_and_never_the_body() -> None:
    digest, truncated = digest_bytes(b"secret-payload")
    assert len(digest) == 64
    assert truncated is False
    assert "secret-payload" not in digest


def test_an_oversized_body_is_digested_by_prefix_and_marked() -> None:
    digest, truncated = digest_bytes(b"x" * 1_000_001)
    assert truncated is True
    assert len(digest) == 64


def test_a_credential_digest_is_short_and_not_the_secret() -> None:
    digest = credential_digest("sk-super-secret")
    assert digest is not None
    assert len(digest) == 12
    assert "sk-super-secret" not in digest
    assert credential_digest(None) is None


# --- append-only -----------------------------------------------------------


def test_an_entry_records_actor_action_target_and_digests() -> None:
    trail = AuditTrail()
    entry = record_admin_write(
        trail,
        method="post",
        path="/admin/keys",
        status=201,
        actor_role="operator",
        actor_digest="abc123",
        request_body=b'{"name": "k"}',
        response_body=b'{"key_id": "k1"}',
        now=datetime(2026, 12, 11, 12, 0, tzinfo=UTC),
    )

    assert entry.action == "POST"
    assert entry.target == "/admin/keys"
    assert entry.status == 201
    assert entry.actor_role == "operator"
    assert entry.recorded_at.startswith("2026-12-11T12:00")
    assert entry.before_digest != entry.after_digest
    assert "k1" not in repr(entry.as_dict())


def test_the_trail_is_append_only_and_corrections_supersede() -> None:
    trail = AuditTrail()
    first = trail.append(
        actor_role="admin",
        actor_digest=None,
        action="POST",
        target="/admin/keys",
        status=201,
        before_digest="a" * 64,
        after_digest="b" * 64,
    )
    correction = trail.append(
        actor_role="admin",
        actor_digest=None,
        action="POST",
        target="/admin/keys",
        status=201,
        before_digest="a" * 64,
        after_digest="c" * 64,
        supersedes=first.entry_id,
    )

    # Both rows survive; the original is marked superseded, never edited.
    assert [entry.entry_id for entry in trail.entries()] == [
        first.entry_id,
        correction.entry_id,
    ]
    assert trail.is_superseded(first.entry_id) is True
    assert [entry.entry_id for entry in trail.current()] == [correction.entry_id]
    assert trail.status() == {"entries": 2, "superseded": 1, "max_entries": 10_000}


def test_the_trail_is_bounded() -> None:
    trail = AuditTrail(max_entries=2)
    for _ in range(3):
        trail.append(
            actor_role="admin",
            actor_digest=None,
            action="POST",
            target="/admin/keys",
            status=201,
            before_digest="a" * 64,
            after_digest="b" * 64,
        )

    assert len(trail.entries()) == 2


def test_a_zero_bound_is_refused() -> None:
    with pytest.raises(ValueError, match="max_entries"):
        AuditTrail(max_entries=0)


def test_summary_counts_by_action_and_status() -> None:
    trail = AuditTrail()
    for status in (201, 201, 403):
        trail.append(
            actor_role="admin",
            actor_digest=None,
            action="POST",
            target="/admin/keys",
            status=status,
            before_digest="a" * 64,
            after_digest="b" * 64,
        )

    assert summarise(trail.entries()) == {
        "by_action": {"POST": 3},
        "by_status": {"201": 2, "403": 1},
    }


# --- gateway path ----------------------------------------------------------


def _app(monkeypatch: pytest.MonkeyPatch, *, audit: bool) -> Any:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    if audit:
        monkeypatch.setenv(AUDIT_ENV, "1")
    else:
        monkeypatch.delenv(AUDIT_ENV, raising=False)
    client = StubLiteLLMClient()
    state = build_gateway_state(
        config=make_config().model_copy(
            update={
                "deferred_features": DeferredFeaturesSettings(
                    admin_extensions=True
                )
            }
        ),
        client=client,
        key_store=InMemoryApiKeyStore(),
    )
    app = create_app(state=state)
    app.state.stub_client = client
    app.state.test_key = provision_test_key(state)
    return app


def test_an_admin_write_is_recorded_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch, audit=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        written = client.delete("/admin/cache", headers={"Authorization": f"Bearer {ADMIN_KEY}"})
        assert written.status_code in (200, 503)
        listed = client.get("/admin/audit", headers={"Authorization": f"Bearer {ADMIN_KEY}"})

    assert listed.status_code == 200
    document = listed.json()
    assert document["enabled"] is True
    assert document["status"]["entries"] >= 1
    row = document["entries"][-1]
    assert row["action"] == "DELETE"
    assert row["target"] == "/admin/cache"
    assert row["status"] == written.status_code
    # The credential is never stored, only a short digest of it.
    assert ADMIN_KEY not in repr(document)


def test_nothing_is_recorded_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch, audit=False)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        client.delete("/admin/cache", headers={"Authorization": f"Bearer {ADMIN_KEY}"})
        listed = client.get("/admin/audit", headers={"Authorization": f"Bearer {ADMIN_KEY}"})

    assert listed.status_code == 200
    assert listed.json()["enabled"] is False


def test_the_audit_route_requires_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch, audit=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        assert client.get("/admin/audit").status_code in (401, 403)
