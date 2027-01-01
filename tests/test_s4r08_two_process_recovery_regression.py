"""S4R-08 two-process recovery regression after PostgreSQL outcome-write loss.

Extends tests/test_s4r08_outcome_persistence_outage_regression.py (in-process
second worker) with real two-process recovery: worker A (a spawned OS process)
binds a synthetic queue authority and replays through a fake provider whose
outcome write fails via a scoped ``pg_terminate_backend`` on the test database;
the parent then expires the lease and worker B (a separate spawned OS process)
performs recovery. Worker B must return ``reconciliation_required``, make zero
provider calls, refuse stale authorization and stale-generation completion,
leave the drain ``replaying``, and direct replay must return false.

Opt-in: skips cleanly without a loopback test database. Fake providers and
controlled fault injection only — the system PostgreSQL server is never
stopped or reconfigured; only ``sabiroute_test_s4r08`` backends are terminated.
"""

from __future__ import annotations

import multiprocessing
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest
from sqlalchemy import delete, event, select, text, update
from sqlalchemy.engine import Engine

from sabiroute.idempotency import (
    PostgresIdempotencyStore,
    payload_fingerprint,
)
from sabiroute.queue.store import REPLAYING, client_scope, new_queue_id
from sabiroute.security.store import _IDEMPOTENCY_OPERATIONS, ensure_schema

PG_URL_ENV = "SABIROUTE_TEST_PG_URL"
EXPECTED_DATABASE = "sabiroute_test_s4r08"
BLIND_INDEX_KEY = bytes(range(32))
CLIENT_KEY = "s4r08-two-process-key"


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


def _authority_row(queue_id: str, fingerprint: str, bound: dict[str, Any]) -> dict[str, Any]:
    return {
        "queue_id": queue_id,
        "operation_id": bound["operation_id"],
        "reservation_owner": bound["reservation_owner"],
        "lease_id": bound["lease_id"],
        "fencing_generation": bound["fencing_generation"],
        "organisation_id": "org-a",
        "workspace_id": "ws-a",
        "key_lineage_id": "lineage-a",
        "authenticated_key_id": "key-a",
        "fingerprint": fingerprint,
    }


def _worker_a(
    url: str,
    queue_db: str,
    queue_id: str,
    body: dict[str, Any],
    fingerprint: str,
    result_queue: Any,
) -> None:
    """Spawned worker A: bind authority, replay, fail the outcome write, exit."""
    os.environ["DATABASE_URL"] = url
    os.environ["SABIROUTE_IDEMPOTENCY_BLIND_INDEX_KEY"] = "hex:" + BLIND_INDEX_KEY.hex()

    import sabiroute.idempotency as idempotency_module
    from sabiroute import commands
    from sabiroute.providers import protocol
    from sabiroute.queue.store import QueueStore

    store = PostgresIdempotencyStore(url, blind_index_key=BLIND_INDEX_KEY)
    assert store.activate()
    # commands._replay_entry builds its store from DATABASE_URL; give it this
    # configured store so the blind-index fence matches.
    idempotency_module.PostgresIdempotencyStore = lambda _url: store

    provider = {"calls": 0, "accepted": False}
    termination = {"attempted": False, "succeeded": False}

    class _AcceptedEngine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            provider["calls"] += 1
            provider["accepted"] = True
            return {"choices": [{"message": {"content": "accepted"}}]}

    protocol.build_default_engine = lambda: _AcceptedEngine()

    def terminate_outcome_write(
        connection: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        normalized = statement.casefold()
        if (
            not provider["accepted"]
            or termination["attempted"]
            or "update sabiroute_idempotency_operations" not in normalized
            or "response_fingerprint" not in normalized
        ):
            return
        termination["attempted"] = True
        backend_pid = connection.exec_driver_sql("SELECT pg_backend_pid()").scalar_one()
        with store._engine.connect() as terminator:
            termination["succeeded"] = bool(
                terminator.execute(
                    text("SELECT pg_terminate_backend(:backend_pid)"),
                    {"backend_pid": backend_pid},
                ).scalar_one()
            )

    bound, bound_row = store.bind_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key=CLIENT_KEY,
        fingerprint=fingerprint,
    )
    if bound != "bound" or bound_row is None:
        result_queue.put({"error": f"bind_failed:{bound}"})
        return

    queue = QueueStore(queue_db)
    queue.enqueue_ordinary_completion(
        idempotency_key=CLIENT_KEY,
        scope=client_scope("project-a"),
        body=body,
        ttl_hours=24,
        authority=_authority_row(queue_id, fingerprint, bound_row),
    )

    event.listen(Engine, "before_cursor_execute", terminate_outcome_write)
    try:
        drain_state = queue.drain_one(queue_id, commands._replay_entry)
    finally:
        event.remove(Engine, "before_cursor_execute", terminate_outcome_write)

    entry = queue.get(queue_id)
    result_queue.put(
        {
            "drain_state": drain_state,
            "queue_state": entry.state if entry else None,
            "error_class": entry.last_error_class if entry else None,
            "attempts": entry.attempts if entry else None,
            "provider": provider,
            "termination": termination,
            "stale_authority": _authority_row(queue_id, fingerprint, bound_row),
        }
    )


def _worker_b(
    url: str,
    queue_db: str,
    queue_id: str,
    fingerprint: str,
    stale_authority: dict[str, Any],
    result_queue: Any,
) -> None:
    """Spawned worker B: second-worker recovery after the unknown outcome."""
    from sabiroute import commands
    from sabiroute.providers import protocol
    from sabiroute.queue.store import QueueStore

    authority = PostgresIdempotencyStore(url, blind_index_key=BLIND_INDEX_KEY)
    provider_calls = {"count": 0}

    class _FakeEngine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            provider_calls["count"] += 1
            return {"choices": []}

    protocol.build_default_engine = lambda: _FakeEngine()
    queue = QueueStore(queue_db)
    identity = {
        "queue_id": queue_id,
        "organisation_id": "org-a",
        "workspace_id": "ws-a",
        "key_lineage_id": "lineage-a",
        "authenticated_key_id": "key-a",
        "operation_class": "chat_completion",
        "fingerprint": fingerprint,
        "client_key": CLIENT_KEY,
    }
    decision = authority.queue_recovery_decision(**identity)
    claim_status, _claim = authority.claim_queue_authority(**identity)
    stale_authorized = authority.authorize_queue_invocation(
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
    )
    stale_completed = authority.complete(
        str(stale_authority["operation_id"]),
        str(stale_authority["reservation_owner"]),
        str(stale_authority["lease_id"]),
        int(stale_authority["fencing_generation"]),
        body={"choices": []},
        deployment="primary",
    )
    entry = queue.get(queue_id)
    if entry is None:
        raise AssertionError("synthetic queue row disappeared")
    direct_replay = commands._replay_entry(
        entry,
        queue_store=queue,
        authority_store=authority,
    )
    drain_state = queue.drain_one(queue_id, commands._replay_entry)
    result_queue.put(
        {
            "recovery_status": decision.status,
            "recovery_action": decision.action,
            "invocation_allowed": decision.invocation_allowed,
            "automatic_replay_allowed": decision.automatic_replay_allowed,
            "owner_reconciliation_required": decision.owner_reconciliation_required,
            "claim_status": claim_status,
            "stale_authorized": stale_authorized,
            "stale_completed": stale_completed,
            "direct_replay": direct_replay,
            "drain_state": drain_state,
            "provider_calls": provider_calls["count"],
        }
    )
    authority._engine.dispose()


def test_two_process_recovery_after_outcome_write_loss(
    tmp_path: Path,
) -> None:
    url = _pg_url()
    store = PostgresIdempotencyStore(url, blind_index_key=BLIND_INDEX_KEY)
    ensure_schema(store._engine, groups="full")
    assert store.activate()
    with store._engine.begin() as connection:
        connection.execute(delete(_IDEMPOTENCY_OPERATIONS))

    queue_db = tmp_path / "two-process.db"
    queue_id = new_queue_id()
    body = {"model": "primary", "messages": [{"role": "user", "content": "accepted"}]}
    fingerprint = payload_fingerprint(body)

    worker_a: multiprocessing.Process | None = None
    worker_b: multiprocessing.Process | None = None
    a_queue: Any = multiprocessing.Queue()
    b_queue: Any = multiprocessing.Queue()
    try:
        # Worker A: bind, replay through the fake provider, fail the outcome
        # write via scoped backend termination, then exit as its own process.
        worker_a = multiprocessing.Process(
            target=_worker_a,
            args=(url, str(queue_db), queue_id, body, fingerprint, a_queue),
        )
        worker_a.start()
        worker_a.join(timeout=30)
        if worker_a.is_alive():
            worker_a.terminate()
            worker_a.join(timeout=5)
        assert worker_a.exitcode == 0
        result_a = a_queue.get(timeout=5)
        assert "error" not in result_a, result_a
        assert result_a["termination"] == {"attempted": True, "succeeded": True}
        assert result_a["provider"] == {"calls": 1, "accepted": True}
        assert result_a["drain_state"] == REPLAYING
        assert result_a["queue_state"] == REPLAYING
        assert result_a["error_class"] == "provider_outcome_unknown"
        assert result_a["attempts"] == 1

        with store._engine.connect() as connection:
            row = connection.execute(
                select(_IDEMPOTENCY_OPERATIONS).where(
                    _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
                )
            ).mappings().one()
        assert row["state"] == "INVOCATION_MAY_HAVE_STARTED"
        assert row["state"] != "CONFIRMED_FAILURE"

        # Expire only this synthetic row's lease, then recover in a second
        # OS process.
        expired = datetime.now(UTC) - timedelta(seconds=1)
        with store._engine.begin() as connection:
            connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(_IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id)
                .values(lease_expires_at=expired)
            )

        worker_b = multiprocessing.Process(
            target=_worker_b,
            args=(url, str(queue_db), queue_id, fingerprint, result_a["stale_authority"], b_queue),
        )
        worker_b.start()
        worker_b.join(timeout=30)
        if worker_b.is_alive():
            worker_b.terminate()
            worker_b.join(timeout=5)
        assert worker_b.exitcode == 0
        assert b_queue.get(timeout=5) == {
            "recovery_status": "reconciliation_required",
            "recovery_action": "reconcile",
            "invocation_allowed": False,
            "automatic_replay_allowed": False,
            "owner_reconciliation_required": True,
            "claim_status": "in_progress",
            "stale_authorized": False,
            "stale_completed": False,
            "direct_replay": False,
            "drain_state": REPLAYING,
            "provider_calls": 0,
        }
    finally:
        for process in (worker_a, worker_b):
            if process is not None and process.is_alive():
                process.terminate()
                process.join(timeout=5)
        with store._engine.begin() as connection:
            connection.execute(
                delete(_IDEMPOTENCY_OPERATIONS).where(
                    _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
                )
            )
        store._engine.dispose()