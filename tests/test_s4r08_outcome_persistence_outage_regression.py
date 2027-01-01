"""S4R-08 checked-in regression: connection loss during outcome persistence.

Encodes the 2026-12-31 scoped outage drill (see the S4R-08 register entry):
a synthetic queue row bound to a real PostgreSQL authority replays through
the fake provider; the test-DB backends are terminated during
``PostgresIdempotencyStore.complete()`` so the outcome write fails after the
provider may have accepted. The queue must stay ``replaying`` with
``provider_outcome_unknown``, the authority must stay
``INVOCATION_MAY_HAVE_STARTED`` with no confirmed failure and no automatic
replay, and second-worker recovery must demand reconciliation with zero
provider calls. Opt-in: skips cleanly without a loopback test database.

Fake provider and controlled fault injection only — no live calls, no
production resources, and the system PostgreSQL server itself is never
stopped or reconfigured; only ``sabiroute_test_s4r08`` backends are
terminated.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest
from sqlalchemy import create_engine, delete, event, select, text, update

from sabiroute.idempotency import (
    PostgresIdempotencyStore,
    payload_fingerprint,
)
from sabiroute.queue.store import (
    REPLAYING,
    QueueStore,
    client_scope,
    new_queue_id,
)
from sabiroute.security.store import (
    _IDEMPOTENCY_OPERATIONS,
    ensure_schema,
)

PG_URL_ENV = "SABIROUTE_TEST_PG_URL"
EXPECTED_DATABASE = "sabiroute_test_s4r08"
BLIND_INDEX_KEY = bytes(range(32))


def _pg_url() -> str:
    url = os.environ.get(PG_URL_ENV)
    if not url:
        pytest.skip(f"{PG_URL_ENV} is not set")
    parsed = urlparse(url)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        pytest.skip(f"{PG_URL_ENV} must use loopback")
    database = (parsed.path or "").strip("/")
    if "test" not in database.lower():
        pytest.skip(f"{PG_URL_ENV} database name must contain 'test'")
    if database != EXPECTED_DATABASE:
        pytest.skip(f"{PG_URL_ENV} must target {EXPECTED_DATABASE} only")
    return url


def _psycopg_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url.removeprefix("postgres://")
    return url


def _store(url: str) -> PostgresIdempotencyStore:
    store = PostgresIdempotencyStore(url, blind_index_key=BLIND_INDEX_KEY)
    ensure_schema(store._engine, groups="full")
    assert store.activate()
    with store._engine.begin() as connection:
        connection.execute(delete(_IDEMPOTENCY_OPERATIONS))
    return store


def _authority_row(queue_id: str, fingerprint: str) -> dict[str, Any]:
    return {
        "queue_id": queue_id,
        "operation_id": f"operation-{queue_id}",
        "reservation_owner": f"owner-{queue_id}",
        "lease_id": f"lease-{queue_id}",
        "fencing_generation": 1,
        "organisation_id": "org-a",
        "workspace_id": "ws-a",
        "key_lineage_id": "lineage-a",
        "authenticated_key_id": "key-a",
        "fingerprint": fingerprint,
    }


def test_connection_loss_during_outcome_persistence_is_unknown_not_replayed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _pg_url()
    queue_id = new_queue_id()
    admin_engine = create_engine(_psycopg_url(url))
    store = _store(url)
    try:
        # commands._replay_entry builds its own store from DATABASE_URL when
        # no authority_store is passed; keep it on this test DB and give it
        # the same blind-index key so the claim fences identically.
        monkeypatch.setenv("DATABASE_URL", url)
        monkeypatch.setenv(
            "SABIROUTE_IDEMPOTENCY_BLIND_INDEX_KEY",
            "hex:" + BLIND_INDEX_KEY.hex(),
        )

        from sabiroute import commands
        from sabiroute.providers import protocol

        body = {"model": "primary", "messages": [{"role": "user", "content": "hi"}]}
        fingerprint = payload_fingerprint(body)
        client_key = "s4r08-connection-loss-key"
        bound, bound_row = store.bind_queue_authority(
            queue_id=queue_id,
            organisation_id="org-a",
            workspace_id="ws-a",
            key_lineage_id="lineage-a",
            authenticated_key_id="key-a",
            operation_class="chat_completion",
            client_key=client_key,
            fingerprint=fingerprint,
        )
        assert bound == "bound" and bound_row is not None
        stale_authority = _authority_row(queue_id, fingerprint)
        stale_authority["operation_id"] = bound_row["operation_id"]
        stale_authority["reservation_owner"] = bound_row["reservation_owner"]
        stale_authority["lease_id"] = bound_row["lease_id"]
        stale_authority["fencing_generation"] = bound_row["fencing_generation"]

        queue = QueueStore(tmp_path / "queue.db")
        queue.enqueue_ordinary_completion(
            idempotency_key=client_key,
            scope=client_scope("project-a"),
            body=body,
            ttl_hours=24,
            authority=stale_authority,
        )

        counters = {"invoked": 0, "accepted": 0}

        class _AcceptingEngine:
            async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
                counters["invoked"] += 1
                counters["accepted"] += 1
                return {"choices": [{"message": {"content": "ok"}}]}

        monkeypatch.setattr(protocol, "build_default_engine", lambda: _AcceptingEngine())

        # Fault injection: terminate only this test database's backends from
        # a control connection, fired on the first statement of the first
        # complete() call so the outcome write fails mid-transaction.
        real_complete = PostgresIdempotencyStore.complete
        fired = {"count": 0}

        def losing_complete(self: PostgresIdempotencyStore, *args: Any, **kwargs: Any) -> bool:
            if fired["count"]:
                return bool(real_complete(self, *args, **kwargs))

            def kill(connection: Any, *_rest: Any) -> None:
                if fired["count"]:
                    return
                fired["count"] += 1
                with admin_engine.connect() as control:
                    control.execute(
                        text(
                            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
                            " WHERE datname = current_database()"
                            " AND pid <> pg_backend_pid()"
                        )
                    )
                    control.commit()

            event.listen(self._engine, "before_cursor_execute", kill)
            try:
                return bool(real_complete(self, *args, **kwargs))
            finally:
                event.remove(self._engine, "before_cursor_execute", kill)

        monkeypatch.setattr(PostgresIdempotencyStore, "complete", losing_complete)

        # The queue drain path claims REPLAYING and records the outcome class.
        drain_state = queue.drain_one(queue_id, commands._replay_entry)
        assert drain_state == REPLAYING
        assert fired["count"] == 1
        assert counters == {"invoked": 1, "accepted": 1}

        entry = queue.get(queue_id)
        assert entry is not None
        assert entry.state == REPLAYING
        assert entry.last_error_class == "provider_outcome_unknown"

        with store._engine.connect() as connection:
            row = connection.execute(
                select(_IDEMPOTENCY_OPERATIONS).where(
                    _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
                )
            ).mappings().one()
        assert row["state"] == "INVOCATION_MAY_HAVE_STARTED"
        assert row["state"] != "CONFIRMED_FAILURE"

        # Expire only this synthetic row's lease, then recover as a second
        # worker with a fresh store instance.
        second = PostgresIdempotencyStore(url, blind_index_key=BLIND_INDEX_KEY)
        with second._engine.begin() as connection:
            connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(_IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id)
                .values(lease_expires_at=datetime(2026, 12, 30, tzinfo=UTC))
            )

        identity = {
            "queue_id": queue_id,
            "organisation_id": "org-a",
            "workspace_id": "ws-a",
            "key_lineage_id": "lineage-a",
            "authenticated_key_id": "key-a",
            "operation_class": "chat_completion",
            "fingerprint": fingerprint,
            "client_key": client_key,
        }
        decision = second.queue_recovery_decision(**identity)
        assert decision.status == "reconciliation_required"
        assert decision.action == "reconcile"
        assert decision.invocation_allowed is False
        assert decision.automatic_replay_allowed is False
        assert decision.owner_reconciliation_required is True

        claim_status, _claim = second.claim_queue_authority(**identity)
        assert claim_status == "in_progress"

        assert second.authorize_queue_invocation(
            queue_id=queue_id,
            operation_id=str(stale_authority["operation_id"]),
            owner=str(stale_authority["reservation_owner"]),
            lease_id=str(stale_authority["lease_id"]),
            generation=int(stale_authority["fencing_generation"]),
            organisation_id="org-a",
            workspace_id="ws-a",
            key_lineage_id="lineage-a",
            authenticated_key_id="key-a",
            operation_class="chat_completion",
            fingerprint=fingerprint,
        ) is False
        assert second.complete(
            str(stale_authority["operation_id"]),
            str(stale_authority["reservation_owner"]),
            str(stale_authority["lease_id"]),
            int(stale_authority["fencing_generation"]),
            body={"choices": []},
            deployment="primary",
        ) is False

        current = queue.get(queue_id)
        assert current is not None
        assert commands._replay_entry(
            current,
            queue_store=queue,
            authority_store=second,
        ) is False
        assert queue.drain_one(queue_id, commands._replay_entry) == REPLAYING
        assert counters == {"invoked": 1, "accepted": 1}
        second._engine.dispose()
    finally:
        with store._engine.begin() as connection:
            connection.execute(
                delete(_IDEMPOTENCY_OPERATIONS).where(
                    _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
                )
            )
        admin_engine.dispose()
        store._engine.dispose()