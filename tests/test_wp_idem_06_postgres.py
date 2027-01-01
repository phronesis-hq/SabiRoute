"""WP-IDEM-06 disposable-PostgreSQL idempotency regressions."""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest
from sqlalchemy import delete, event, inspect, select, text, update
from sqlalchemy.engine import Engine

from sabiroute.idempotency import PostgresIdempotencyStore, payload_fingerprint
from sabiroute.security.store import (
    _IDEMPOTENCY_OPERATIONS,
    ensure_schema,
)

PG_URL_ENV = "SABIROUTE_TEST_PG_URL"


def _pg_url() -> str:
    url = os.environ.get(PG_URL_ENV)
    if not url:
        pytest.skip(f"{PG_URL_ENV} is not set")
    parsed = urlparse(url)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        pytest.skip("SABIROUTE_TEST_PG_URL must use loopback")
    database = (parsed.path or "").strip("/")
    if "test" not in database.lower():
        pytest.skip("SABIROUTE_TEST_PG_URL database name must contain 'test'")
    return url


def _store() -> PostgresIdempotencyStore:
    url = _pg_url()
    store = PostgresIdempotencyStore(url, blind_index_key=bytes(range(32)))
    ensure_schema(store._engine, groups="full")
    assert store.activate()
    with store._engine.begin() as connection:
        connection.execute(delete(_IDEMPOTENCY_OPERATIONS))
    return store


def _pg_claim_worker(
    url: str,
    queue_id: str,
    barrier: Any,
    result_queue: Any,
) -> None:
    store = PostgresIdempotencyStore(url, blind_index_key=bytes(range(32)))
    barrier.wait(timeout=10)
    outcome, claim = store.claim_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="queue-fingerprint-process",
        client_key="queue-key-a",
    )
    authorized = False
    if outcome == "claimed" and claim is not None:
        authorized = store.authorize_queue_invocation(
            queue_id=queue_id,
            operation_id=claim["operation_id"],
            owner=claim["reservation_owner"],
            lease_id=claim["lease_id"],
            generation=int(claim["fencing_generation"]),
            organisation_id="org-a",
            workspace_id="ws-a",
            key_lineage_id="lineage-a",
            authenticated_key_id="key-a",
            operation_class="chat_completion",
            fingerprint="queue-fingerprint-process",
        )
    result_queue.put(
        {
            "outcome": outcome,
            "authorized": authorized,
            "generation": claim["fencing_generation"] if claim else None,
        }
    )


def _pg_exit_after_authorization_worker(
    url: str,
    queue_id: str,
) -> None:
    store = PostgresIdempotencyStore(url, blind_index_key=bytes(range(32)))
    outcome, claim = store.claim_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="queue-fingerprint-process",
        client_key="queue-key-a",
    )
    if outcome != "claimed" or claim is None:
        os._exit(2)
    authorized = store.authorize_queue_invocation(
        queue_id=queue_id,
        operation_id=claim["operation_id"],
        owner=claim["reservation_owner"],
        lease_id=claim["lease_id"],
        generation=int(claim["fencing_generation"]),
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="queue-fingerprint-process",
    )
    os._exit(0 if authorized else 3)


def _provider_exit_worker(
    url: str,
    queue_db: str,
    queue_id: str,
    marker_path: str,
) -> None:
    from sabiroute import commands
    from sabiroute.providers import protocol
    from sabiroute.queue.store import QueueStore

    class _AcceptThenExitEngine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            Path(marker_path).write_text(
                json.dumps({
                    "invoked": True,
                    "accepted": True,
                    "response_delivered": False,
                }),
                encoding="utf-8",
            )
            os._exit(0)

    protocol.build_default_engine = lambda: _AcceptThenExitEngine()
    store = QueueStore(queue_db)
    entry = store.get(queue_id)
    authority = PostgresIdempotencyStore(url, blind_index_key=bytes(range(32)))
    commands._replay_entry(entry, queue_store=store, authority_store=authority)


def _execution_authorized_exit_worker(url: str, queue_id: str) -> None:
    store = PostgresIdempotencyStore(url, blind_index_key=bytes(range(32)))
    with store._engine.connect() as connection:
        row = connection.execute(
            select(_IDEMPOTENCY_OPERATIONS).where(
                _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
            )
        ).mappings().one()
    authorized = store.authorize(
        row["operation_id"],
        row["reservation_owner"],
        row["lease_id"],
        int(row["fencing_generation"]),
    )
    os._exit(0 if authorized else 2)


def _pg_unknown_outcome_recovery_worker(
    url: str,
    queue_db: str,
    queue_id: str,
    fingerprint: str,
    stale_authority: dict[str, Any],
    result_queue: Any,
) -> None:
    from sabiroute import commands
    from sabiroute.providers import protocol
    from sabiroute.queue.store import QueueStore

    authority = PostgresIdempotencyStore(url, blind_index_key=bytes(range(32)))
    provider_calls = {"count": 0}

    class _FakeEngine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            provider_calls["count"] += 1
            return {"choices": []}

    protocol.build_default_engine = lambda: _FakeEngine()
    queue = QueueStore(queue_db)
    identity = {
        "organisation_id": "org-a",
        "workspace_id": "ws-a",
        "key_lineage_id": "lineage-a",
        "authenticated_key_id": "key-a",
        "operation_class": "chat_completion",
        "fingerprint": fingerprint,
        "client_key": "connection-loss-key",
    }
    decision = authority.queue_recovery_decision(
        queue_id=queue_id,
        **identity,
    )
    claim_status, _claim = authority.claim_queue_authority(
        queue_id=queue_id,
        **identity,
    )
    stale_authorized = authority.authorize_queue_invocation(
        queue_id=queue_id,
        operation_id=str(stale_authority["operation_id"]),
        owner=str(stale_authority["reservation_owner"]),
        lease_id=str(stale_authority["lease_id"]),
        generation=int(stale_authority["fencing_generation"]),
        **{key: value for key, value in identity.items() if key != "client_key"},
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
            "claim_status": claim_status,
            "stale_authorized": stale_authorized,
            "stale_completed": stale_completed,
            "direct_replay": direct_replay,
            "drain_state": drain_state,
            "provider_calls": provider_calls["count"],
        }
    )
    authority._engine.dispose()


def test_disposable_postgres_concurrent_claim_and_stale_worker() -> None:
    store = _store()

    def claim() -> tuple[str, dict | None]:
        return store.claim(
            organisation_id="org-a",
            workspace_id="ws-a",
            key_lineage_id="lineage-a",
            authenticated_key_id="key-a",
            operation_class="chat_completion",
            client_key="order-a",
            fingerprint="fingerprint-a",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: claim(), range(2)))

    outcomes = [outcome for outcome, _row in results]
    assert outcomes.count("claimed") == 1
    assert outcomes.count("in_progress") == 1

    claimed_row = next(row for outcome, row in results if outcome == "claimed")
    operation_id = claimed_row["operation_id"]
    owner = claimed_row["reservation_owner"]
    lease_id = claimed_row["lease_id"]
    generation = claimed_row["fencing_generation"]
    assert store.authorize(operation_id, owner, lease_id, generation)
    assert store.mark_invocation_started(operation_id, owner, lease_id, generation)

    old_owner = "stale-owner"
    assert not store.complete(
        operation_id,
        old_owner,
        lease_id,
        generation,
        body={"choices": []},
        deployment="primary",
    )
    assert not store.release(operation_id, old_owner, lease_id, generation)

    assert store.complete(
        operation_id,
        owner,
        lease_id,
        generation,
        body={"choices": []},
        deployment="primary",
    )
    replay_outcome, replay_row = store.claim(
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-b",
        operation_class="chat_completion",
        client_key="order-a",
        fingerprint="fingerprint-a",
    )
    assert replay_outcome == "replay"
    assert replay_row["response_body"] == {"choices": []}


def test_disposable_postgres_conflict_timeout_and_tenant_scope() -> None:
    store = _store()
    claimed, row = store.claim(
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="order-b",
        fingerprint="fingerprint-b",
    )
    assert claimed == "claimed"
    assert store.authorize(
        row["operation_id"],
        row["reservation_owner"],
        row["lease_id"],
        row["fencing_generation"],
    )
    assert store.mark_invocation_started(
        row["operation_id"],
        row["reservation_owner"],
        row["lease_id"],
        row["fencing_generation"],
    )
    assert store.mark_unknown(
        row["operation_id"],
        row["reservation_owner"],
        row["lease_id"],
        row["fencing_generation"],
    )

    unresolved, _ = store.claim(
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="order-b",
        fingerprint="fingerprint-b",
    )
    assert unresolved == "unresolved"

    conflict, _ = store.claim(
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="order-b",
        fingerprint="fingerprint-c",
    )
    assert conflict == "conflict"

    cross_tenant, _ = store.claim(
        organisation_id="org-b",
        workspace_id="ws-b",
        key_lineage_id="lineage-b",
        authenticated_key_id="key-b",
        operation_class="chat_completion",
        client_key="order-b",
        fingerprint="fingerprint-b",
    )
    assert cross_tenant == "claimed"


def test_disposable_postgres_queue_bind_claim_and_stale_fencing() -> None:
    store = _store()
    bound, row = store.bind_queue_authority(
        queue_id="01queue00000000000000000001",
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="queue-key-a",
        fingerprint="queue-fingerprint-a",
    )
    assert bound == "bound"
    assert row is not None
    assert row["queue_id"] == "01queue00000000000000000001"

    claimed, claim = store.claim_queue_authority(
        queue_id="01queue00000000000000000001",
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="queue-fingerprint-a",
        client_key="queue-key-a",
    )
    assert claimed == "claimed"
    assert claim is not None
    assert store.authorize_queue_invocation(
        queue_id="01queue00000000000000000001",
        operation_id=claim["operation_id"],
        owner=claim["reservation_owner"],
        lease_id=claim["lease_id"],
        generation=int(claim["fencing_generation"]),
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="queue-fingerprint-a",
    )

    stale_claim = dict(claim)
    assert not store.authorize_queue_invocation(
        queue_id="01queue00000000000000000001",
        operation_id=stale_claim["operation_id"],
        owner="stale-owner",
        lease_id=stale_claim["lease_id"],
        generation=int(stale_claim["fencing_generation"]),
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="queue-fingerprint-a",
    )


def test_disposable_postgres_queue_key_substitution_is_rejected() -> None:
    store = _store()
    bound, _ = store.bind_queue_authority(
        queue_id="01queue00000000000000000005",
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="original-idempotency-key",
        fingerprint="queue-fingerprint-key",
    )
    assert bound == "bound"

    outcome, _ = store.claim_queue_authority(
        queue_id="01queue00000000000000000005",
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="queue-fingerprint-key",
        client_key="substituted-idempotency-key",
    )
    assert outcome == "authority_conflict"


def test_disposable_postgres_replay_claim_terminal_states_are_typed() -> None:
    store = _store()
    queue_id = "01queue00000000000000000015"
    bound, _ = store.bind_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="terminal-key",
        fingerprint="terminal-fingerprint",
    )
    assert bound == "bound"
    for state, expected in (
        ("CONFIRMED_FAILURE", "confirmed_failure"),
        ("CANCELLED", "cancelled"),
        ("EXPIRED", "expired"),
    ):
        with store._engine.begin() as connection:
            connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(_IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id)
                .values(state=state, execution_phase=state)
            )
        outcome, _ = store.claim_queue_authority(
            queue_id=queue_id,
            organisation_id="org-a",
            workspace_id="ws-a",
            key_lineage_id="lineage-a",
            authenticated_key_id="key-a",
            operation_class="chat_completion",
            fingerprint="terminal-fingerprint",
            client_key="terminal-key",
        )
        assert outcome == expected


def test_disposable_postgres_complete_requires_matching_fence() -> None:
    store = _store()
    bound, row = store.bind_queue_authority(
        queue_id="01queue00000000000000000006",
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="completion-key",
        fingerprint="completion-fingerprint",
    )
    assert bound == "bound"
    outcome, claim = store.claim_queue_authority(
        queue_id="01queue00000000000000000006",
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="completion-fingerprint",
        client_key="completion-key",
    )
    assert outcome == "claimed"
    assert claim is not None
    assert store.authorize_queue_invocation(
        queue_id="01queue00000000000000000006",
        operation_id=claim["operation_id"],
        owner=claim["reservation_owner"],
        lease_id=claim["lease_id"],
        generation=int(claim["fencing_generation"]),
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="completion-fingerprint",
    )
    assert not store.complete(
        claim["operation_id"],
        "stale-owner",
        claim["lease_id"],
        int(claim["fencing_generation"]),
        body={"choices": []},
        deployment="primary",
    )


def test_disposable_postgres_queue_substitution_and_duplicate_binding_rejected() -> None:
    store = _store()
    bound, _ = store.bind_queue_authority(
        queue_id="01queue00000000000000000002",
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="queue-key-a",
        fingerprint="queue-fingerprint-a",
    )
    assert bound == "bound"

    duplicate, _ = store.bind_queue_authority(
        queue_id="01queue00000000000000000003",
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="queue-key-a",
        fingerprint="queue-fingerprint-a",
    )
    assert duplicate == "authority_conflict"

    queue_substitution, _ = store.claim_queue_authority(
        queue_id="01queue00000000000000000002",
        organisation_id="org-b",
        workspace_id="ws-b",
        key_lineage_id="lineage-b",
        authenticated_key_id="key-b",
        operation_class="chat_completion",
        fingerprint="queue-fingerprint-a",
        client_key="queue-key-a",
    )
    assert queue_substitution == "authority_conflict"

    fingerprint_substitution, _ = store.claim_queue_authority(
        queue_id="01queue00000000000000000002",
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="different-fingerprint",
        client_key="queue-key-a",
    )
    assert fingerprint_substitution == "authority_conflict"


def test_disposable_postgres_two_process_claim_has_one_invocation_authorization() -> None:
    store = _store()
    queue_id = "01queue00000000000000000004"
    bound, _ = store.bind_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="queue-key-a",
        fingerprint="queue-fingerprint-process",
    )
    assert bound == "bound"

    url = _pg_url()
    barrier = multiprocessing.Barrier(2)
    result_queue = multiprocessing.Queue()
    processes = [
        multiprocessing.Process(
            target=_pg_claim_worker,
            args=(url, queue_id, barrier, result_queue),
        )
        for _ in range(2)
    ]
    for process in processes:
        process.start()
    results = [result_queue.get(timeout=10) for _ in processes]
    for process in processes:
        process.join(timeout=10)
        assert process.exitcode == 0

    assert sum(1 for result in results if result["authorized"]) == 1
    assert all(result["outcome"] == "claimed" for result in results)


def test_disposable_postgres_process_exit_after_authorization_is_not_reclaimable() -> None:
    store = _store()
    queue_id = "01queue00000000000000000008"
    bound, _ = store.bind_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="queue-key-a",
        fingerprint="queue-fingerprint-process",
    )
    assert bound == "bound"
    url = _pg_url()
    process = multiprocessing.Process(
        target=_pg_exit_after_authorization_worker,
        args=(url, queue_id),
    )
    process.start()
    process.join(timeout=10)
    assert process.exitcode == 0

    outcome, _ = store.claim_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="queue-fingerprint-process",
        client_key="queue-key-a",
    )
    assert outcome == "in_progress"


def test_disposable_postgres_process_exit_after_provider_acceptance_is_unresolved(
    tmp_path: Path,
) -> None:
    store = _store()
    queue_db = str(tmp_path / "provider-exit.db")
    queue_id = "01queue00000000000000000009"
    body = {"model": "primary", "messages": [{"role": "user", "content": "exit"}]}
    fingerprint = payload_fingerprint(body)
    bound, authority = store.bind_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="provider-exit-key",
        fingerprint=fingerprint,
    )
    assert bound == "bound"
    authority = dict(authority or {})
    authority.update(
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        fingerprint=fingerprint,
    )
    from sabiroute.queue.store import QueueStore

    queue = QueueStore(queue_db)
    queue.enqueue_ordinary_completion(
        idempotency_key="provider-exit-key",
        scope="acme",
        body=body,
        ttl_hours=24,
        authority=authority,
    )
    marker_path = tmp_path / "provider-invoked.marker"
    url = _pg_url()
    process = multiprocessing.Process(
        target=_provider_exit_worker,
        args=(url, queue_db, queue_id, str(marker_path)),
    )
    process.start()
    process.join(timeout=10)
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    assert marker == {
        "invoked": True,
        "accepted": True,
        "response_delivered": False,
    }
    assert process.exitcode == 0

    outcome, _ = store.claim_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint=fingerprint,
        client_key="provider-exit-key",
    )
    assert outcome == "in_progress"


class _PausedPostgresAuthority(PostgresIdempotencyStore):
    def __init__(
        self,
        url: str,
        *,
        paused: Any,
        resume: Any,
    ) -> None:
        super().__init__(url, blind_index_key=bytes(range(32)))
        self._paused = paused
        self._resume = resume

    def authorize_queue_invocation(self, **kwargs: Any) -> bool:
        authorized = super().authorize_queue_invocation(**kwargs)
        if authorized:
            self._paused.set()
            if not self._resume.wait(timeout=10):
                return False
        return authorized


def _cross_process_mutation_worker(
    url: str,
    queue_db: str,
    queue_id: str,
    paused: Any,
    resume: Any,
    result_queue: Any,
) -> None:
    from sabiroute import commands
    from sabiroute.providers import protocol
    from sabiroute.queue.store import QueueStore

    calls = {"count": 0}

    class _FakeEngine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            calls["count"] += 1
            return {"choices": []}

    protocol.build_default_engine = lambda: _FakeEngine()
    store = QueueStore(queue_db)
    entry = store.get(queue_id)
    authority = _PausedPostgresAuthority(url, paused=paused, resume=resume)
    replayed = commands._replay_entry(entry, queue_store=store, authority_store=authority)
    result_queue.put(
        {"replayed": replayed, "provider_calls": calls["count"]}
    )


def _cross_process_mutator(
    queue_db: str,
    queue_id: str,
    paused: Any,
    resume: Any,
) -> None:
    from sabiroute.queue.store import QueueStore

    if not paused.wait(timeout=10):
        resume.set()
        return
    store = QueueStore(queue_db)
    mutated = {"model": "mutated", "messages": [{"role": "user", "content": "changed"}]}
    encoded = json.dumps(mutated, sort_keys=True, separators=(",", ":"))
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET body = ?, body_sha256 = ? WHERE queue_id = ?",
            (json.dumps(mutated), hashlib.sha256(encoded.encode()).hexdigest(), queue_id),
        )
    resume.set()


def test_disposable_postgres_cross_process_mutation_is_rejected(
    tmp_path: Path,
) -> None:
    store = _store()
    queue_db = str(tmp_path / "cross-process.db")
    queue_id = "01queue00000000000000000007"
    body = {"model": "primary", "messages": [{"role": "user", "content": "original"}]}
    fingerprint = payload_fingerprint(body)
    bound, authority = store.bind_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="cross-process-key",
        fingerprint=fingerprint,
    )
    assert bound == "bound"
    authority = dict(authority or {})
    authority.update(
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        fingerprint=fingerprint,
    )
    from sabiroute.queue.store import QueueStore

    queue = QueueStore(queue_db)
    queue.enqueue_ordinary_completion(
        idempotency_key="cross-process-key",
        scope="acme",
        body=body,
        ttl_hours=24,
        authority=authority,
    )

    paused = multiprocessing.Event()
    resume = multiprocessing.Event()
    result_queue = multiprocessing.Queue()
    url = _pg_url()
    worker = multiprocessing.Process(
        target=_cross_process_mutation_worker,
        args=(url, queue_db, queue_id, paused, resume, result_queue),
    )
    mutator = multiprocessing.Process(
        target=_cross_process_mutator,
        args=(queue_db, queue_id, paused, resume),
    )
    worker.start()
    mutator.start()
    mutator.join(timeout=10)
    worker.join(timeout=10)
    result = result_queue.get(timeout=10)

    assert mutator.exitcode == 0
    assert worker.exitcode == 0
    assert result["replayed"] is False
    assert result["provider_calls"] == 0


def test_disposable_postgres_0019_schema_columns_and_idempotence() -> None:
    store = _store()
    ensure_schema(store._engine, groups="full")
    inspector = inspect(store._engine)
    columns = {
        column["name"]: column
        for column in inspector.get_columns("sabiroute_idempotency_operations")
    }
    assert {
        "queue_id",
        "queue_fingerprint",
        "queue_protocol_version",
        "queue_admission_class",
        "queue_bound_at",
    }.issubset(columns)
    assert columns["queue_id"]["nullable"] is True
    indexes = inspector.get_indexes("sabiroute_idempotency_operations")
    assert any(index["name"] == "uq_sabiroute_idempotency_operations_queue_id" for index in indexes)
    with store._engine.connect() as connection:
        revision = connection.execute(
            select(_IDEMPOTENCY_OPERATIONS).with_only_columns(
                _IDEMPOTENCY_OPERATIONS.c.operation_id
            ).limit(1)
        ).first()
    assert revision is None


def test_disposable_postgres_recovery_status_matrix() -> None:
    store = _store()
    queue_id = "01queue00000000000000000011"
    bound, _ = store.bind_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="recovery-key",
        fingerprint="recovery-fingerprint",
    )
    assert bound == "bound"
    status, row = store.queue_recovery_status(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="recovery-fingerprint",
        client_key="recovery-key",
    )
    assert status == "claimable"
    assert row is not None and row["state"] == "RESERVED"

    outcome, claim = store.claim_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="recovery-fingerprint",
        client_key="recovery-key",
    )
    assert outcome == "claimed"
    assert claim is not None
    assert store.authorize_queue_invocation(
        queue_id=queue_id,
        operation_id=claim["operation_id"],
        owner=claim["reservation_owner"],
        lease_id=claim["lease_id"],
        generation=int(claim["fencing_generation"]),
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="recovery-fingerprint",
    )
    status, row = store.queue_recovery_status(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="recovery-fingerprint",
        client_key="recovery-key",
    )
    assert status == "reconciliation_required"
    assert row is not None and row["state"] == "INVOCATION_MAY_HAVE_STARTED"

    assert store.mark_unknown(
        claim["operation_id"],
        claim["reservation_owner"],
        claim["lease_id"],
        int(claim["fencing_generation"]),
    )
    status, row = store.queue_recovery_status(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="recovery-fingerprint",
        client_key="recovery-key",
    )
    assert status == "reconciliation_required"
    assert row is not None and row["state"] == "UNKNOWN"

    with store._engine.begin() as connection:
        connection.execute(
            update(_IDEMPOTENCY_OPERATIONS)
            .where(_IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id)
            .values(state="RECONCILIATION_REQUIRED", execution_phase="RECONCILIATION_REQUIRED")
        )
    status, row = store.queue_recovery_status(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="recovery-fingerprint",
        client_key="recovery-key",
    )
    assert status == "reconciliation_required"
    assert row is not None and row["state"] == "RECONCILIATION_REQUIRED"


def test_disposable_postgres_execution_authorized_recovery_after_expiry() -> None:
    store = _store()
    queue_id = "01queue00000000000000000012"
    bound, row = store.bind_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="recovery-authorized-key",
        fingerprint="recovery-authorized-fingerprint",
    )
    assert bound == "bound"
    assert row is not None
    assert store.authorize(
        row["operation_id"],
        row["reservation_owner"],
        row["lease_id"],
        int(row["fencing_generation"]),
    )
    decision = store.queue_recovery_decision(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="recovery-authorized-fingerprint",
        client_key="recovery-authorized-key",
    )
    assert decision.status == "execution_authorized"
    assert decision.action == "wait"

    expired = datetime.now(UTC) - timedelta(seconds=1)
    with store._engine.begin() as connection:
        connection.execute(
            update(_IDEMPOTENCY_OPERATIONS)
            .where(_IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id)
            .values(lease_expires_at=expired)
        )
    outcome, recovered = store.recover_execution_authorized(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="recovery-authorized-fingerprint",
        client_key="recovery-authorized-key",
    )
    assert outcome == "recovered"
    assert recovered is not None
    assert recovered["state"] == "RESERVED"
    assert recovered["execution_phase"] == "RESERVED"
    assert int(recovered["fencing_generation"]) == 2
    assert not store.mark_invocation_started(
        row["operation_id"],
        row["reservation_owner"],
        row["lease_id"],
        int(row["fencing_generation"]),
    )


def test_disposable_postgres_process_exit_after_execution_authorized_recovery() -> None:
    store = _store()
    queue_id = "01queue00000000000000000014"
    bound, row = store.bind_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="execution-authorized-exit-key",
        fingerprint="execution-authorized-exit-fingerprint",
    )
    assert bound == "bound"
    assert row is not None
    url = _pg_url()
    process = multiprocessing.Process(
        target=_execution_authorized_exit_worker,
        args=(url, queue_id),
    )
    process.start()
    process.join(timeout=10)
    assert process.exitcode == 0

    with store._engine.connect() as connection:
        authorized_row = connection.execute(
            select(_IDEMPOTENCY_OPERATIONS).where(
                _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
            )
        ).mappings().one()
    assert authorized_row["state"] == "EXECUTION_AUTHORIZED"
    expired = datetime.now(UTC) - timedelta(seconds=1)
    with store._engine.begin() as connection:
        connection.execute(
            update(_IDEMPOTENCY_OPERATIONS)
            .where(_IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id)
            .values(lease_expires_at=expired)
        )
    outcome, recovered = store.recover_execution_authorized(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        fingerprint="execution-authorized-exit-fingerprint",
        client_key="execution-authorized-exit-key",
    )
    assert outcome == "recovered"
    assert recovered is not None and recovered["state"] == "RESERVED"


def test_disposable_postgres_recovery_decision_terminal_and_expired_matrix() -> None:
    store = _store()
    queue_id = "01queue00000000000000000013"
    bound, _ = store.bind_queue_authority(
        queue_id=queue_id,
        organisation_id="org-a",
        workspace_id="ws-a",
        key_lineage_id="lineage-a",
        authenticated_key_id="key-a",
        operation_class="chat_completion",
        client_key="recovery-terminal-key",
        fingerprint="recovery-terminal-fingerprint",
    )
    assert bound == "bound"
    for state, expected in (
        ("COMPLETED", "terminal_completed"),
        ("CONFIRMED_FAILURE", "terminal_confirmed_failure"),
        ("CANCELLED", "terminal_cancelled"),
        ("EXPIRED", "terminal_expired"),
        ("IN_PROGRESS", "wait"),
        ("PROVIDER_ACCEPTED", "reconcile"),
    ):
        with store._engine.begin() as connection:
            connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(_IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id)
                .values(state=state, execution_phase=state)
            )
        decision = store.queue_recovery_decision(
            queue_id=queue_id,
            organisation_id="org-a",
            workspace_id="ws-a",
            key_lineage_id="lineage-a",
            authenticated_key_id="key-a",
            operation_class="chat_completion",
            fingerprint="recovery-terminal-fingerprint",
            client_key="recovery-terminal-key",
        )
        assert decision.action == expected


def test_disposable_postgres_outcome_write_loss_requires_reconciliation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sabiroute import commands
    from sabiroute.idempotency import payload_fingerprint
    from sabiroute.queue.store import QueueStore

    url = _pg_url()
    store = _store()
    queue_db = tmp_path / "connection-loss.db"
    queue_id = "01queue00000000000000000016"
    body = {"model": "primary", "messages": [{"role": "user", "content": "accepted"}]}
    fingerprint = payload_fingerprint(body)
    key = "connection-loss-key"
    process: multiprocessing.Process | None = None
    result_queue = multiprocessing.Queue()
    listener_installed = False
    provider = {"calls": 0, "accepted": False}
    termination = {"attempted": False, "succeeded": False}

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
        backend_pid = connection.exec_driver_sql(
            "SELECT pg_backend_pid()"
        ).scalar_one()
        with store._engine.connect() as terminator:
            termination["succeeded"] = bool(
                terminator.execute(
                    text("SELECT pg_terminate_backend(:backend_pid)"),
                    {"backend_pid": backend_pid},
                ).scalar_one()
            )

    try:
        bound, bound_authority = store.bind_queue_authority(
            queue_id=queue_id,
            organisation_id="org-a",
            workspace_id="ws-a",
            key_lineage_id="lineage-a",
            authenticated_key_id="key-a",
            operation_class="chat_completion",
            client_key=key,
            fingerprint=fingerprint,
        )
        assert bound == "bound"
        assert bound_authority is not None
        queue = QueueStore(queue_db)
        entry = queue.enqueue_ordinary_completion(
            idempotency_key=key,
            scope="acme",
            body=body,
            ttl_hours=24,
            now=datetime.now(UTC),
            authority=bound_authority,
        )

        class _AcceptedEngine:
            async def chat_completion(
                self, *_args: Any, **_kwargs: Any
            ) -> dict[str, Any]:
                provider["calls"] += 1
                provider["accepted"] = True
                return {"choices": [{"message": {"content": "accepted"}}]}

        monkeypatch.setattr(
            "sabiroute.providers.protocol.build_default_engine",
            lambda: _AcceptedEngine(),
        )
        monkeypatch.setattr(
            "sabiroute.idempotency.PostgresIdempotencyStore",
            lambda _url: store,
        )
        monkeypatch.setenv("DATABASE_URL", url)

        event.listen(Engine, "before_cursor_execute", terminate_outcome_write)
        listener_installed = True
        claimed_at = datetime.now(UTC)
        assert queue.drain_one(
            entry.queue_id,
            commands._replay_entry,
            now=claimed_at,
        ) == "replaying"
        event.remove(Engine, "before_cursor_execute", terminate_outcome_write)
        listener_installed = False

        assert termination == {"attempted": True, "succeeded": True}
        assert provider == {"calls": 1, "accepted": True}
        current = queue.get(queue_id)
        assert current is not None
        assert current.state == "replaying"
        assert current.last_error_class == "provider_outcome_unknown"
        assert current.attempts == 1
        with store._engine.connect() as connection:
            authority_row = connection.execute(
                select(_IDEMPOTENCY_OPERATIONS).where(
                    _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
                )
            ).mappings().one()
        assert authority_row["state"] == "INVOCATION_MAY_HAVE_STARTED"
        assert authority_row["state"] != "CONFIRMED_FAILURE"

        expired = datetime.now(UTC) - timedelta(seconds=1)
        with store._engine.begin() as connection:
            connection.execute(
                update(_IDEMPOTENCY_OPERATIONS)
                .where(_IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id)
                .values(lease_expires_at=expired)
            )

        process = multiprocessing.Process(
            target=_pg_unknown_outcome_recovery_worker,
            args=(
                url,
                str(queue_db),
                queue_id,
                fingerprint,
                dict(bound_authority),
                result_queue,
            ),
        )
        process.start()
        process.join(timeout=15)
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)
        assert process.exitcode == 0
        recovery = result_queue.get(timeout=5)
        assert recovery == {
            "recovery_status": "reconciliation_required",
            "recovery_action": "reconcile",
            "invocation_allowed": False,
            "automatic_replay_allowed": False,
            "claim_status": "in_progress",
            "stale_authorized": False,
            "stale_completed": False,
            "direct_replay": False,
            "drain_state": "replaying",
            "provider_calls": 0,
        }
        recovered_entry = queue.get(queue_id)
        assert recovered_entry is not None
        assert recovered_entry.state == "replaying"
        assert provider["calls"] == 1
    finally:
        if process is not None and process.is_alive():
            process.terminate()
            process.join(timeout=5)
        if listener_installed:
            event.remove(Engine, "before_cursor_execute", terminate_outcome_write)
        with store._engine.begin() as connection:
            connection.execute(
                delete(_IDEMPOTENCY_OPERATIONS).where(
                    _IDEMPOTENCY_OPERATIONS.c.queue_id == queue_id
                )
            )
        store._engine.dispose()
        result_queue.close()
        result_queue.join_thread()
        for path in (queue_db, Path(f"{queue_db}-wal"), Path(f"{queue_db}-shm")):
            path.unlink(missing_ok=True)
