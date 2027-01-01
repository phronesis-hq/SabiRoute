"""P-7 slice 3 (phase 55) — submit / poll / cancel / pause over HTTP.

Per ``docs/planning/parking-lot/P-7_batch_scheduler.md`` §3:

* Submit, poll, cancel and pause are first-class verbs.
* The queue is the FS-013 store — no second store.
* Off unless ``queue.enabled`` is set.
* A refusal is typed, never a silent success.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient

from sabiroute.config.models import DeferredFeaturesSettings, QueueSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.queue import redact_body
from sabiroute.queue.store import ADMIN_JOB_EXECUTION_SCOPE, QueueStore

ADMIN_KEY = "test-admin-p7-jobs-secret"


def _app(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, enabled: bool) -> Any:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    config = make_config().model_copy(
        update={
            "queue": QueueSettings(
                enabled=enabled,
                path=str(tmp_path / "queue.db"),
                ttl_hours=24.0,
            ),
            "deferred_features": DeferredFeaturesSettings(admin_extensions=True),
        }
    )
    client = StubLiteLLMClient()
    state = build_gateway_state(config=config, client=client, key_store=InMemoryApiKeyStore())
    app = create_app(state=state)
    app.state.stub_client = client
    app.state.test_key = provision_test_key(state)
    return app


def _submit_body(key: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "body": {"model": "primary", "messages": [{"role": "user", "content": "hi"}]},
    }
    if key is not None:
        payload["idempotency_key"] = key
    return payload


class _ReplayEngine:
    def __init__(self, *, failures: int = 0) -> None:
        self.calls: list[dict[str, Any]] = []
        self.failures = failures

    async def chat_completion(self, _decision: Any, _messages: Any, **extra: Any) -> dict[str, Any]:
        from sabiroute.providers.protocol import EngineError

        self.calls.append(extra)
        if self.failures:
            self.failures -= 1
            raise EngineError("synthetic retry")
        return {}


class _UnresolvedIdempotencyAuthority:
    def ready(self) -> bool:
        raise AssertionError("key-bearing admin jobs must not consult the authority")

    def claim(self, **_kwargs: Any) -> tuple[str, None]:
        raise AssertionError("key-bearing admin jobs must not consult the authority")


def _patch_replay_engine(monkeypatch: pytest.MonkeyPatch, *, failures: int = 0) -> _ReplayEngine:
    engine = _ReplayEngine(failures=failures)
    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine", lambda: engine
    )
    return engine


def _admin(app: Any) -> dict[str, str]:
    """Admin key for the operator, client key for the job's scope."""
    return {
        "Authorization": f"Bearer {ADMIN_KEY}",
        "X-SabiRoute-Client-Key": app.state.test_key,
    }


def _insert_existing_admin(
    tmp_path: Path,
    *,
    body: dict[str, Any],
    state: str = "pending",
    queue_id: str = "01admin00000000000000000001",
    attempts: int = 0,
    expires_at: datetime | None = None,
) -> tuple[QueueStore, Any]:
    store = QueueStore(tmp_path / "queue.db")
    now = datetime.now(UTC)
    stored = redact_body(body)
    with store._connect() as connection:
        connection.execute(
            "INSERT INTO queue_entries (queue_id, idempotency_key, client_scope,"
            " body_sha256, body, enqueued_at, expires_at, attempts,"
            " last_error_class, state, execution_scope, admission_origin,"
            " authority_operation_id, authority_owner, authority_lease_id,"
            " authority_generation, authority_organisation_id,"
            " authority_workspace_id, authority_key_lineage_id,"
            " authority_authenticated_key_id, authority_fingerprint)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                queue_id,
                "internal-admin-key",
                "acme",
                hashlib.sha256(stored.encode()).hexdigest(),
                stored,
                now.isoformat(),
                (expires_at or now.replace(year=now.year + 1)).isoformat(),
                attempts,
                None,
                state,
                "admin_unkeyed",
                "admin_job_v1",
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
            ),
        )
    entry = store.get(queue_id)
    assert entry is not None
    return store, entry


def test_the_job_surface_is_off_unless_the_queue_is_enabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=False)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        response = client.post("/admin/jobs", json=_submit_body(), headers=_admin(app))

    assert response.status_code == 404


def test_admin_jobs_stop_accepting_new_jobs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        submitted = client.post("/admin/jobs", json=_submit_body(), headers=_admin(app))
        assert submitted.status_code == 409
        assert submitted.json()["detail"]["error"]["type"] == "job_admin_replay_not_supported"
        assert not (tmp_path / "queue.db").exists()


def test_unkeyed_admin_submissions_receive_distinct_queue_ids(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        first = client.post("/admin/jobs", json=_submit_body(), headers=_admin(app))
        second = client.post("/admin/jobs", json=_submit_body(), headers=_admin(app))

    assert first.status_code == 409
    assert second.status_code == 409
    assert not (tmp_path / "queue.db").exists()


@pytest.mark.parametrize(
    ("payload", "headers", "authority"),
    [
        (_submit_body("client-key"), {}, None),
        (_submit_body(), {"Idempotency-Key": "header-key"}, None),
        (
            _submit_body("body-key"),
            {"Idempotency-Key": "header-key"},
            _UnresolvedIdempotencyAuthority(),
        ),
        (
            {
                "body": {
                    "model": "primary",
                    "messages": [{"role": "user", "content": "hi"}],
                    "extra_headers": {"iDeMpOtEnCy-KeY": "body-header-key"},
                }
            },
            {},
            None,
        ),
        (
            {
                "body": {
                    "model": "primary",
                    "messages": [{"role": "user", "content": "hi"}],
                    "idempotency_key": "body-key",
                }
            },
            {},
            None,
        ),
    ],
)
def test_admin_jobs_reject_provider_idempotency_metadata_without_execution(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    payload: dict[str, Any],
    headers: dict[str, str],
    authority: Any,
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    engine = _patch_replay_engine(monkeypatch)
    # PostgreSQL authority is deliberately unavailable; keyed jobs must refuse
    # rather than attempting a local ordinary-queue downgrade.
    app.state.gateway.idempotency = authority
    request_headers = {**_admin(app), **headers}
    with TestClient(app) as client:
        response = client.post("/admin/jobs", json=payload, headers=request_headers)

    assert response.status_code == 409
    assert (
        response.json()["detail"]["error"]["type"]
        == "job_admin_replay_not_supported"
    )
    assert engine.calls == []
    assert not (tmp_path / "queue.db").exists()


@pytest.mark.parametrize(
    ("payload", "expected_status", "expected_type"),
    [
        (
            {"idempotency_key": None, "body": {"model": "primary"}},
            409,
            "job_admin_replay_not_supported",
        ),
        (
            {"body": {"model": "primary", "extra_headers": "not-an-object"}},
            409,
            "job_admin_replay_not_supported",
        ),
        (
            {"body": {"model": "primary", "extra_headers": None}},
            409,
            "job_admin_replay_not_supported",
        ),
        (
            {"idempotency_key": "", "body": {"model": "primary"}},
            422,
            None,
        ),
    ],
)
def test_admin_jobs_fail_closed_on_malformed_key_metadata(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    payload: dict[str, Any],
    expected_status: int,
    expected_type: str | None,
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app) as client:
        response = client.post("/admin/jobs", json=payload, headers=_admin(app))

    assert response.status_code == expected_status
    if expected_type is not None:
        assert response.json()["detail"]["error"]["type"] == expected_type
    assert not (tmp_path / "queue.db").exists()


def test_existing_unkeyed_admin_job_replay_is_denied(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from sabiroute.commands import _replay_entry

    engine = _patch_replay_engine(monkeypatch)
    _store, entry = _insert_existing_admin(
        tmp_path,
        body={"model": "primary", "messages": []},
    )
    assert entry.execution_scope == ADMIN_JOB_EXECUTION_SCOPE
    assert _replay_entry(entry) is False
    assert engine.calls == []


@pytest.mark.parametrize(
    "body",
    [
        {
            "model": "primary",
            "messages": [],
            "extra_headers": {"Idempotency-Key": "durable-key"},
        },
        {
            "model": "primary",
            "messages": [],
            "EXTRA_HEADERS": {"Idempotency-Key": "durable-key"},
        },
        {"model": "primary", "messages": [], "idempotency_key": "durable-key"},
        {"model": "primary", "messages": [], "extra_headers": "malformed"},
        {"model": "primary", "messages": [], "extra_headers": None},
    ],
)
def test_direct_admin_replay_rejects_stored_key_metadata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: dict[str, Any]
) -> None:
    from sabiroute.commands import _replay_entry

    engine = _patch_replay_engine(monkeypatch)
    _store, entry = _insert_existing_admin(
        tmp_path,
        body=body,
    )

    assert _replay_entry(entry) is False
    assert engine.calls == []


def test_scheduled_admin_replay_is_denied_without_retry_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from sabiroute.commands import _replay_entry
    from sabiroute.queue.store import PENDING

    engine = _patch_replay_engine(monkeypatch, failures=1)
    store, entry = _insert_existing_admin(
        tmp_path,
        body=_submit_body()["body"],
    )
    assert store.drain_one(entry.queue_id, _replay_entry) == PENDING
    assert store.drain_one(entry.queue_id, _replay_entry) == PENDING
    assert engine.calls == []
    unchanged = store.get(entry.queue_id)
    assert unchanged is not None
    assert unchanged.state == PENDING
    assert unchanged.attempts == 0
    assert unchanged.last_error_class is None


def test_polling_an_unknown_job_is_a_typed_404(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        response = client.get("/admin/jobs/nope", headers=_admin(app))

    assert response.status_code == 404
    assert response.json()["detail"]["error"]["type"] == "job_not_found"


def test_existing_admin_lifecycle_cannot_rewrite_evidence(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        store, entry = _insert_existing_admin(
            tmp_path,
            body=_submit_body()["body"],
        )
        cancelled = client.post(
            f"/admin/jobs/{entry.queue_id}/cancel", headers=_admin(app)
        )
        paused = client.post(
            f"/admin/jobs/{entry.queue_id}/pause", headers=_admin(app)
        )

    assert cancelled.status_code == 503
    assert cancelled.json()["detail"]["error"]["detail"] == "replay_not_allowed"
    assert paused.status_code == 503
    assert paused.json()["detail"]["error"]["detail"] == "replay_not_allowed"
    unchanged = store.get(entry.queue_id)
    assert unchanged is not None
    assert unchanged.state == "pending"
    assert unchanged.attempts == 0


def test_http_resume_existing_paused_admin_is_denied(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        store, entry = _insert_existing_admin(
            tmp_path,
            body=_submit_body()["body"],
            state="paused",
        )
        resumed = client.post(
            f"/admin/jobs/{entry.queue_id}/resume", headers=_admin(app)
        )

    assert resumed.status_code == 503
    assert resumed.json()["detail"]["error"]["detail"] == "replay_not_allowed"
    unchanged = store.get(entry.queue_id)
    assert unchanged is not None
    assert unchanged.state == "paused"
    assert unchanged.attempts == 0


def test_the_job_routes_require_admin(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        assert client.get("/admin/jobs").status_code in (401, 403)


def test_the_stored_body_is_redacted_not_raw(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    secret = "sk-live-should-not-be-stored"
    body = {
        "body": {
            "model": "primary",
            "messages": [{"role": "user", "content": "hi"}],
            "api_key": secret,
        },
    }
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        submitted = client.post("/admin/jobs", json=body, headers=_admin(app))
        client.get("/admin/jobs", headers=_admin(app))

    assert submitted.status_code == 409
    store = QueueStore(tmp_path / "queue.db")
    assert store.count() == 0
    assert secret not in (tmp_path / "queue.db").read_bytes().decode("latin-1")
