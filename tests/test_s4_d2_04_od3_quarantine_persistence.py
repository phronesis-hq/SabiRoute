"""OD-3 quarantine persistence regressions (S4-D2-04 / S4R-01 /
IDEM-07AR-01): the three additive columns exist on both the fresh and the
upgrade schema, and ``QueueStore.quarantine`` is a guarded single-row park
that records a label and never grants authority. Pure SQLite plus offline
fakes; the PostgreSQL test skips cleanly when ``SABIROUTE_TEST_PG_URL`` is
unset (existing convention).
"""

from __future__ import annotations

import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest

from sabiroute.queue.eligibility import is_replay_eligible
from sabiroute.queue.store import (
    PAUSED,
    PENDING,
    QUARANTINE_REASONS,
    QUARANTINED,
    QueueError,
    QueueStore,
)

FIXED_TIME = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
PG_URL_ENV = "SABIROUTE_TEST_PG_URL"
EXPECTED_DATABASE = "sabiroute_test_s4r08"
SNAPSHOT_REF = "worm://evidence/queue-1/snapshot"
AUTHORIZER = "owner-1"

BODY: dict[str, Any] = {
    "model": "default",
    "messages": [{"role": "user", "content": "ok"}],
}


def _enqueue(store: QueueStore, *, queue_id: str = "queue-1", key: str = "idem-key") -> Any:
    return store._enqueue(
        idempotency_key=key,
        scope="scope-1",
        body=BODY,
        ttl_hours=24,
        now=FIXED_TIME,
        execution_scope="ordinary",
        admission_origin="ordinary_completion_v1",
        queue_id=queue_id,
    )


def _shaped_row(
    store: QueueStore,
    *,
    queue_id: str,
    key: str,
    execution_scope: str | None,
    admission_origin: str | None,
    last_error_class: str | None = None,
) -> None:
    """Insert a row with an arbitrary stored shape (the legacy row shapes).

    ``_enqueue`` refuses a shape it cannot prove, which is the point; these
    rows are what the quarantine vocabulary exists to label.
    """
    store.count()
    with sqlite3.connect(store.path) as connection:
        connection.execute(
            "INSERT INTO queue_entries (queue_id, idempotency_key,"
            " client_scope, body_sha256, body, enqueued_at, expires_at,"
            " attempts, last_error_class, state, execution_scope,"
            " admission_origin)"
            " VALUES (?, ?, 'scope-1', 'sha', '{}', ?, ?, 0, ?, 'pending', ?, ?)",
            (
                queue_id,
                key,
                FIXED_TIME.isoformat(),
                "2027-01-01T12:00:00+00:00",
                last_error_class,
                execution_scope,
                admission_origin,
            ),
        )


def _store(tmp_path: Path) -> QueueStore:
    return QueueStore(tmp_path / "queue.db")


def _columns(path: Path) -> set[str]:
    with sqlite3.connect(path) as connection:
        return {
            str(row[1])
            for row in connection.execute("PRAGMA table_info(queue_entries)")
        }


def _quarantine_columns() -> set[str]:
    return {"quarantine_reason", "quarantine_snapshot_ref", "quarantined_at"}


def _counting_executor(calls: list[str]) -> Any:
    def executor(entry: Any) -> bool:
        calls.append(str(getattr(entry, "queue_id", "")))
        return True

    return executor


# -- schema ----------------------------------------------------------


def test_fresh_schema_has_the_three_columns(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _enqueue(store)
    assert _quarantine_columns() <= _columns(store.path)


def test_upgrade_path_adds_columns_and_keeps_existing_rows(
    tmp_path: Path,
) -> None:
    path = tmp_path / "queue.db"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE queue_entries (
                queue_id TEXT PRIMARY KEY,
                idempotency_key TEXT NOT NULL,
                client_scope TEXT NOT NULL,
                body_sha256 TEXT NOT NULL,
                body TEXT NOT NULL,
                enqueued_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error_class TEXT,
                state TEXT NOT NULL,
                UNIQUE (client_scope, idempotency_key)
            );
            """
        )
        connection.execute(
            "INSERT INTO queue_entries (queue_id, idempotency_key,"
            " client_scope, body_sha256, body, enqueued_at, expires_at,"
            " attempts, last_error_class, state)"
            " VALUES ('legacy-1', 'legacy-key', 'scope-1', 'sha', '{}',"
            " '2026-12-31T12:00:00+00:00', '2027-01-01T12:00:00+00:00',"
            " 0, NULL, 'pending')",
        )
    store = QueueStore(path)
    store.count()
    assert _quarantine_columns() <= _columns(path)
    legacy = store.get("legacy-1")
    assert legacy is not None
    assert legacy.state == PENDING
    assert legacy.quarantine_reason is None
    assert legacy.quarantine_snapshot_ref is None
    assert legacy.quarantined_at is None


def test_new_columns_have_no_default_and_no_backfill(tmp_path: Path) -> None:
    path = tmp_path / "queue.db"
    store = _store(tmp_path)
    store.count()
    with sqlite3.connect(path) as connection:
        defaults = {
            str(row[1]): row[4]
            for row in connection.execute("PRAGMA table_info(queue_entries)")
            if str(row[1]) in _quarantine_columns()
        }
    assert defaults == {name: None for name in _quarantine_columns()}


# -- guarded operation ------------------------------------------------


def test_quarantine_accepts_an_allowed_stored_reason(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _shaped_row(
        store,
        queue_id="queue-1",
        key="idem-key",
        execution_scope=None,
        admission_origin=None,
    )
    parked = store.quarantine(
        "queue-1",
        reason="null_scope",
        snapshot_ref=SNAPSHOT_REF,
        authorized_by=AUTHORIZER,
        now=FIXED_TIME,
    )
    assert parked.state == QUARANTINED
    assert parked.quarantine_reason == "null_scope"
    assert parked.quarantine_snapshot_ref == SNAPSHOT_REF
    assert parked.quarantined_at == FIXED_TIME.isoformat()
    # A label only: scope, origin and authority fields are untouched.
    assert parked.execution_scope is None
    assert parked.admission_origin is None


def test_reason_enum_is_fixed(tmp_path: Path) -> None:
    assert QUARANTINE_REASONS == (
        "null_scope",
        "null_origin",
        "pair_mismatch",
        "owner_review",
        "reconciliation_pending",
    )


def test_each_storable_reason_in_the_fixed_enum(tmp_path: Path) -> None:
    shapes = (
        ("null_scope", None, None),
        ("null_origin", "ordinary", None),
        ("pair_mismatch", "ordinary", "some_other_origin"),
        ("owner_review", "admin_unkeyed", "admin_job_v1"),
    )
    for index, (reason, scope, origin) in enumerate(shapes):
        directory = tmp_path / str(index)
        directory.mkdir()
        store = QueueStore(directory / "queue.db")
        _shaped_row(
            store,
            queue_id=f"queue-{index}",
            key=f"idem-{index}",
            execution_scope=scope,
            admission_origin=origin,
        )
        parked = store.quarantine(
            f"queue-{index}",
            reason=reason,
            snapshot_ref=SNAPSHOT_REF,
            authorized_by=AUTHORIZER,
        )
        assert parked.state == QUARANTINED
        assert parked.quarantine_reason == reason
    # reconciliation_pending describes a row already in that condition.
    (tmp_path / "recon").mkdir()
    store = QueueStore(tmp_path / "recon" / "queue.db")
    _shaped_row(
        store,
        queue_id="queue-recon",
        key="idem-recon",
        execution_scope="ordinary",
        admission_origin="ordinary_completion_v1",
        last_error_class="provider_outcome_unknown",
    )
    parked = store.quarantine(
        "queue-recon",
        reason="reconciliation_pending",
        snapshot_ref=SNAPSHOT_REF,
        authorized_by=AUTHORIZER,
    )
    assert parked.quarantine_reason == "reconciliation_pending"


def test_quarantine_rejects_an_invalid_reason(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _shaped_row(
        store,
        queue_id="queue-1",
        key="idem-key",
        execution_scope=None,
        admission_origin=None,
    )
    with pytest.raises(QueueError) as excinfo:
        store.quarantine(
            "queue-1",
            reason="inferred_from_body",
            snapshot_ref=SNAPSHOT_REF,
            authorized_by=AUTHORIZER,
        )
    assert excinfo.value.kind == "invalid_reason"
    assert store.get("queue-1").state == PENDING


def test_quarantine_refuses_without_authorization_or_evidence(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    _shaped_row(
        store,
        queue_id="queue-1",
        key="idem-key",
        execution_scope=None,
        admission_origin=None,
    )
    with pytest.raises(QueueError) as excinfo:
        store.quarantine(
            "queue-1", reason="null_scope", snapshot_ref="", authorized_by=""
        )
    assert excinfo.value.kind == "quarantine_unauthorized"
    assert store.get("queue-1").state == PENDING


def test_quarantine_refuses_a_reason_the_row_does_not_match(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    # A fully formed ordinary row: null_scope does not describe it.
    _enqueue(store)
    with pytest.raises(QueueError) as excinfo:
        store.quarantine(
            "queue-1",
            reason="null_scope",
            snapshot_ref=SNAPSHOT_REF,
            authorized_by=AUTHORIZER,
        )
    assert excinfo.value.kind == "quarantine_not_applicable"
    assert store.get("queue-1").state == PENDING


def test_quarantine_is_single_row_and_only_from_pending(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    _shaped_row(
        store,
        queue_id="q-a",
        key="key-a",
        execution_scope=None,
        admission_origin=None,
    )
    _shaped_row(
        store,
        queue_id="q-b",
        key="key-b",
        execution_scope=None,
        admission_origin=None,
    )
    store.pause("q-b")
    store.quarantine(
        "q-a",
        reason="null_scope",
        snapshot_ref=SNAPSHOT_REF,
        authorized_by=AUTHORIZER,
    )
    assert store.get("q-a").state == QUARANTINED
    assert store.get("q-b").state == PAUSED
    with pytest.raises(QueueError) as excinfo:
        store.quarantine(
            "q-b",
            reason="null_scope",
            snapshot_ref=SNAPSHOT_REF,
            authorized_by=AUTHORIZER,
        )
    assert excinfo.value.kind == "invalid_state"
    with pytest.raises(QueueError) as excinfo:
        store.quarantine(
            "q-missing",
            reason="null_scope",
            snapshot_ref=SNAPSHOT_REF,
            authorized_by=AUTHORIZER,
        )
    assert excinfo.value.kind == "unknown_job"


# -- terminal, non-replayable, no authority ----------------------------


def test_quarantined_row_is_terminal_and_not_replayable(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _shaped_row(
        store,
        queue_id="queue-1",
        key="idem-key",
        execution_scope=None,
        admission_origin=None,
    )
    store.quarantine(
        "queue-1",
        reason="null_scope",
        snapshot_ref=SNAPSHOT_REF,
        authorized_by=AUTHORIZER,
    )
    entry = store.get("queue-1")
    assert entry is not None
    assert is_replay_eligible(entry, now=FIXED_TIME) is False
    calls: list[str] = []
    state = store.drain_one("queue-1", _counting_executor(calls), now=FIXED_TIME)
    assert state == QUARANTINED
    assert calls == []
    result = store.drain(_counting_executor(calls), now=FIXED_TIME)
    assert result["replayed"] == 0
    assert calls == []


def test_quarantine_never_grants_authority(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _shaped_row(
        store,
        queue_id="queue-1",
        key="idem-key",
        execution_scope=None,
        admission_origin=None,
    )
    store.quarantine(
        "queue-1",
        reason="null_scope",
        snapshot_ref=SNAPSHOT_REF,
        authorized_by=AUTHORIZER,
    )
    # Resuming is refused and the parked row is never expired or deleted.
    with pytest.raises(QueueError) as excinfo:
        store.resume("queue-1")
    assert excinfo.value.kind == "invalid_state"
    purged = store.purge(now=FIXED_TIME)
    assert purged == {"marked_expired": 0, "deleted": 0}
    assert store.get("queue-1").state == QUARANTINED


def test_quarantine_does_not_alter_ordinary_pending_rows(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    _shaped_row(
        store,
        queue_id="q-parked",
        key="key-parked",
        execution_scope=None,
        admission_origin=None,
    )
    _enqueue(store, queue_id="q-live", key="key-live")
    store.quarantine(
        "q-parked",
        reason="null_scope",
        snapshot_ref=SNAPSHOT_REF,
        authorized_by=AUTHORIZER,
    )
    # The live row is still claimable exactly as before; the parked row is
    # absent from every drain list and grants nothing.
    dry = store.drain(_counting_executor([]), now=FIXED_TIME, dry_run=True)
    assert [row["queue_id"] for row in dry["would_replay"]] == ["q-live"]
    assert dry["blocked"] == []
    live = store.get("q-live")
    assert live is not None
    assert is_replay_eligible(live, now=FIXED_TIME) is True
    parked_entry = store.get("q-parked")
    assert parked_entry is not None
    assert parked_entry.state == QUARANTINED
    counts = store.status(now=FIXED_TIME)["counts"]
    assert counts[QUARANTINED] == 1
    assert counts[PENDING] == 1


# -- PostgreSQL scope ---------------------------------------------------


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


def test_queue_entries_is_sqlite_only_and_postgres_schema_is_unaffected() -> None:
    """OD-3 has no PostgreSQL counterpart: the queue lives in SQLite only.

    Skips cleanly when the test URL is unset. With it set, the authoritative
    PostgreSQL schema still applies and still holds no ``queue_entries``
    table, so the additive columns cannot have been applied there by
    accident.
    """
    url = _pg_url()
    from sqlalchemy import create_engine, inspect

    from sabiroute.security.store import ensure_schema

    engine = create_engine(url)
    try:
        ensure_schema(engine, groups="full")
        assert "queue_entries" not in set(inspect(engine).get_table_names())
    finally:
        engine.dispose()