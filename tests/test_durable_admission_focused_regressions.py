"""Focused regressions closing the Part-2 matrix rows for the durable path.

Modules under test: ``src/sabiroute/api/completions.py`` (durable HTTP
completion error classification), ``src/sabiroute/api/jobs_admin.py`` (admin
job admission containment), ``src/sabiroute/queue/store.py`` (guarded atomic
resume UPDATE).

IDEM-06R-04: a status-bearing ``EngineError`` on the durable HTTP completion
path must be classified UNKNOWN, never a confirmed failure — an HTTP status
alone cannot prove the provider did not execute (the response may have been
lost after acceptance).

IDEM-06R-01: admin job admission stays contained — even an idempotency key
that matches an existing durable operation is refused at the HTTP boundary
with a typed 409, never enqueued, and never consults the durable authority.

S4R-06: the guarded atomic resume UPDATE must reject a concurrent origin
mutation between the read and the write (two-connection resume race).

Existing test files touching these areas: ``tests/test_fs013_queue_http.py``
(durable exhaustion refusals), ``tests/test_p7_jobs_api.py`` (admin jobs HTTP
verbs), ``tests/test_idem06r02_index_and_readiness.py`` (durable store
activation). None of them assert the three behaviours above; this file adds
the focused regressions the matrix rows require.

User instruction (lane handoff, verbatim): "Immediate next action: apply the
IDEM-06R-04 fix in completions.py (mark_unknown for all EngineErrors on
durable path), add the focused test, then add the S4R-06 race test and the
IDEM-06R-01 HTTP admission test, then run ruff + diff-check + matrix, update
handoff with per-row verdicts, and report counts/exit codes."
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, provision_test_key
from fastapi.testclient import TestClient
from starlette.requests import Request

from sabiroute.config.models import DeferredFeaturesSettings, QueueSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.queue.eligibility import ORDINARY_COMPLETION_ORIGIN
from sabiroute.queue.store import PAUSED, QueueError, QueueStore
from sabiroute.security.auth import require_client_key
from sabiroute.security.keys import ApiKeyIdentity

# --- IDEM-06R-04: durable HTTP completion with a status-bearing EngineError ---

class _RecordingDurableStore:
    """Minimal durable idempotency double that records the classification."""

    durable = True

    def __init__(self) -> None:
        self.unknown_calls: list[tuple[Any, ...]] = []
        self.confirmed_failure_calls: list[tuple[Any, ...]] = []

    def ready(self) -> bool:
        return True

    def claim(self, **_kwargs: Any) -> tuple[str, dict[str, Any]]:
        return "claimed", {
            "operation_id": "operation-1",
            "reservation_owner": "owner-1",
            "lease_id": "lease-1",
            "fencing_generation": 1,
        }

    def authorize(self, *_args: Any) -> bool:
        return True

    def mark_invocation_started(self, *_args: Any) -> bool:
        return True

    def mark_unknown(self, *args: Any) -> bool:
        self.unknown_calls.append(args)
        return True

    def mark_confirmed_failure(self, *args: Any) -> bool:
        self.confirmed_failure_calls.append(args)
        return True


def _tenant_identity() -> ApiKeyIdentity:
    return ApiKeyIdentity(
        key_id="key-1",
        project_id="project-test",
        lineage_id="lineage-1",
        workspace_id="project-test",
        organisation_id="org-1",
    )


@pytest.mark.parametrize("status_code", [500, 502, 429])
def test_durable_http_status_error_is_unknown_never_confirmed(
    status_code: int,
) -> None:
    """A provider failure carrying an HTTP status is ambiguous, not proven."""
    store = _RecordingDurableStore()
    client = StubLiteLLMClient(
        failures={"primary": 1}, failure_status=status_code
    )
    state = build_gateway_state(
        config=make_config(), client=client, key_store=InMemoryApiKeyStore()
    )
    key = provision_test_key(state)
    state.idempotency = store

    async def _identity(request: Request) -> None:
        request.state.api_identity = _tenant_identity()

    app = create_app(state=state)
    app.dependency_overrides[require_client_key] = _identity

    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as http:
        response = http.post(
            "/v1/chat/completions",
            json={"model": "primary", "messages": [{"role": "user", "content": "hi"}]},
            headers={"Idempotency-Key": "durable-key-1"},
        )

    assert response.status_code == 502
    assert store.confirmed_failure_calls == []
    assert len(store.unknown_calls) == 1
    assert store.unknown_calls[0][:4] == ("operation-1", "owner-1", "lease-1", 1)


# --- IDEM-06R-01: admin admission with a durable-bound key stays contained ---

ADMIN_KEY = "test-admin-durable-admission-secret"


class _UntouchedAuthority:
    """Any consult of the durable authority by admin admission is a failure."""

    durable = True

    def ready(self) -> bool:
        raise AssertionError("admin admission must not consult the authority")

    def claim(self, **_kwargs: Any) -> tuple[str, None]:
        raise AssertionError("admin admission must not consult the authority")


def _admin_app(tmp_path: Path) -> tuple[Any, QueueStore]:
    config = make_config().model_copy(
        update={
            "queue": QueueSettings(
                enabled=True,
                path=str(tmp_path / "queue.db"),
                ttl_hours=24.0,
            ),
            "deferred_features": DeferredFeaturesSettings(admin_extensions=True),
        }
    )
    state = build_gateway_state(
        config=config, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    provision_test_key(state)
    state.idempotency = _UntouchedAuthority()
    app = create_app(state=state)
    return app, QueueStore(str(tmp_path / "queue.db"))


def test_admin_submit_with_durable_bound_key_is_refused_and_never_enqueued(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    app, queue = _admin_app(tmp_path)

    with TestClient(app) as http:
        response = http.post(
            "/admin/jobs",
            json={
                "body": {"model": "primary", "messages": [{"role": "user", "content": "hi"}]},
                "idempotency_key": "durable-key-1",
            },
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        )

    assert response.status_code == 409
    assert response.json()["detail"]["error"]["type"] == "job_admin_replay_not_supported"
    assert queue.count() == 0
    assert queue.entries() == []


# --- S4R-06: guarded atomic resume rejects a concurrent origin mutation ------

class _RacingStore(QueueStore):
    """Mutates the row's origin through a second connection after the read."""

    def __init__(self, path: str) -> None:
        super().__init__(path)
        self._raced = False
        self._armed = False

    def arm_race(self) -> None:
        self._armed = True

    def get(self, queue_id: str):
        entry = super().get(queue_id)
        if (
            self._armed
            and not self._raced
            and entry is not None
            and entry.state == PAUSED
        ):
            self._raced = True
            # Second connection: simulate a concurrent origin mutation landing
            # between resume()'s read and its guarded UPDATE.
            with self._connect() as connection:
                connection.execute(
                    "UPDATE queue_entries SET admission_origin = ? WHERE queue_id = ?",
                    ("tampered-origin", queue_id),
                )
        return entry


def _authority_dict() -> dict[str, Any]:
    return {
        "queue_id": "01queue0000000000000000000rs4",
        "operation_id": "operation-rs4",
        "reservation_owner": "owner-rs4",
        "lease_id": "lease-rs4",
        "fencing_generation": 1,
        "organisation_id": "org-rs4",
        "workspace_id": "project-test",
        "key_lineage_id": "lineage-rs4",
        "authenticated_key_id": "key-rs4",
        "fingerprint": "fingerprint-rs4",
    }


def test_resume_guard_rejects_origin_mutation_between_read_and_update(
    tmp_path: Path,
) -> None:
    store = _RacingStore(str(tmp_path / "queue.db"))
    entry = store.enqueue_ordinary_completion(
        idempotency_key="race-key",
        scope="project-test",
        body={"model": "primary", "messages": []},
        ttl_hours=24.0,
        authority=_authority_dict(),
    )
    assert entry.admission_origin == ORDINARY_COMPLETION_ORIGIN
    store.pause(entry.queue_id)
    # Arm only for resume()'s read: the mutation must land between the
    # guarded read and the guarded atomic UPDATE, not before either.
    store.arm_race()

    with pytest.raises(QueueError) as excinfo:
        store.resume(entry.queue_id)

    assert excinfo.value.kind == "replay_not_allowed"
    assert excinfo.value.detail == "origin_changed_during_resume"
    current = QueueStore(str(tmp_path / "queue.db")).get(entry.queue_id)
    assert current is not None
    assert current.state == PAUSED  # the row was never resumed
    assert current.admission_origin == "tampered-origin"