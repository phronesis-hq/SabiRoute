"""Phase 55 acceptance: BatchScheduler wired into the CLI drain path.

- ``sabiroute queue drain --concurrency K`` runs pending jobs through the
  bounded scheduler instead of the serial store drain.
- Without ``--concurrency`` the serial path is unchanged (byte-identical
  output shape for the existing verbs).
- Invalid concurrency values are usage errors, never silent fallbacks.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sabiroute import commands
from sabiroute.queue import redact_body
from sabiroute.queue.store import (
    DELIVERED,
    EXPIRED,
    PENDING,
    QueueStore,
    client_scope,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _insert_existing_admin(
    store: QueueStore,
    *,
    body: dict[str, Any],
    expires_at: datetime | None = None,
) -> Any:
    queue_id = "01admin00000000000000000001"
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
                client_scope("a"),
                hashlib.sha256(stored.encode()).hexdigest(),
                stored,
                NOW.isoformat(),
                (expires_at or NOW.replace(year=NOW.year + 1)).isoformat(),
                0,
                None,
                "pending",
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
    return entry


def _settings() -> Any:
    return type(
        "S",
        (),
        {
            "enabled": True,
            "path": ".sabiroute/queue.db",
            "ttl_hours": 24.0,
            "max_attempts": 3,
            "capacity": 100,
        },
    )()


def _body() -> dict[str, Any]:
    return {"model": "primary", "messages": [{"role": "user", "content": "hi"}]}


class _FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz: Any = None) -> _FrozenDatetime:
        return cls.fromtimestamp(NOW.timestamp(), tz=UTC)


def _freeze_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sabiroute.queue.store.datetime", _FrozenDatetime)


def _setup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, jobs: int = 3
) -> QueueStore:
    _freeze_clock(monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "sabiroute.config.loader.load_config",
        lambda: type("C", (), {"queue": _settings()})(),
    )
    store = QueueStore(".sabiroute/queue.db")
    for i in range(jobs):
        queue_id = f"queue-{i}"
        store.enqueue_ordinary_completion(
            idempotency_key=f"k-{i}",
            scope=client_scope("a"),
            body=_body(),
            ttl_hours=24,
            now=NOW,
            authority={
                "queue_id": queue_id,
                "operation_id": f"operation-{i}",
                "reservation_owner": f"owner-{i}",
                "lease_id": f"lease-{i}",
                "fencing_generation": 1,
                "organisation_id": "org-a",
                "workspace_id": "ws-a",
                "key_lineage_id": "lineage-a",
                "authenticated_key_id": "key-a",
                "fingerprint": "test-fingerprint",
            },
        )
    return store


def _authorized_executor(callback: Any) -> Any:
    def replay(entry: Any, **_kwargs: Any) -> bool:
        return bool(callback(entry))

    replay._sabiroute_authorized_replay = True  # type: ignore[attr-defined]
    return replay


def test_cli_drain_with_concurrency_delivers_all(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store = _setup(monkeypatch, tmp_path, jobs=3)
    sent: list[str] = []

    def fake_replay(entry: Any) -> bool:
        sent.append(entry.queue_id)
        return True

    monkeypatch.setattr("sabiroute.commands._replay_entry", _authorized_executor(fake_replay))
    code = commands.dispatch(["queue", "drain", "--concurrency", "2"])
    out = capsys.readouterr().out
    assert code == commands.EXIT_OK, out
    assert "failed: 3" in out, out
    assert "max_concurrency: 2" in out, out
    states = {e.state for e in store.entries()}
    assert states == {EXPIRED}, states


def test_cli_drain_concurrency_respects_limit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store = _setup(monkeypatch, tmp_path, jobs=4)
    monkeypatch.setattr("sabiroute.commands._replay_entry", _authorized_executor(lambda e: True))
    code = commands.dispatch(
        ["queue", "drain", "--concurrency", "2", "--limit", "2"]
    )
    out = capsys.readouterr().out
    assert code == commands.EXIT_OK, out
    assert "failed: 2" in out, out
    pending = [e for e in store.entries() if e.state == PENDING]
    assert len(pending) == 2


def test_cli_drain_without_concurrency_is_serial_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> _FrozenDatetime:
            return cls.fromtimestamp(NOW.timestamp(), tz=UTC)

    monkeypatch.setattr("sabiroute.queue.store.datetime", _FrozenDatetime)
    store = _setup(monkeypatch, tmp_path, jobs=2)
    monkeypatch.setattr("sabiroute.commands._replay_entry", _authorized_executor(lambda e: True))
    code = commands.dispatch(["queue", "drain"])
    out = capsys.readouterr().out
    assert code == commands.EXIT_OK, out
    assert "replayed: 2" in out and "delivered: 2" in out, out
    assert "max_concurrency" not in out, out
    assert {e.state for e in store.entries()} == {DELIVERED}


@pytest.mark.parametrize("value", ["0", "-1", "abc"])
def test_cli_drain_invalid_concurrency_is_usage_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    value: str,
) -> None:
    _setup(monkeypatch, tmp_path, jobs=1)
    code = commands.dispatch(["queue", "drain", "--concurrency", value])
    assert code == commands.EXIT_USAGE


def test_cli_drain_concurrency_missing_value_is_usage_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _setup(monkeypatch, tmp_path, jobs=1)
    assert commands.dispatch(["queue", "drain", "--concurrency"]) == commands.EXIT_USAGE


def test_paused_jobs_are_not_run_by_scheduled_drain(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store = _setup(monkeypatch, tmp_path, jobs=2)
    first = store.entries()[0]
    store.pause(first.queue_id)
    monkeypatch.setattr("sabiroute.commands._replay_entry", _authorized_executor(lambda e: True))
    code = commands.dispatch(["queue", "drain", "--concurrency", "2"])
    out = capsys.readouterr().out
    assert code == commands.EXIT_OK, out
    assert "failed: 1" in out
    paused = store.get(first.queue_id)
    assert paused is not None and paused.state == "paused"


def test_scheduled_drain_expires_instead_of_replaying_expired(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # F4 regression: entries enqueued at NOW with 24h TTL are expired by
    # NOW+2d; the scheduled drain must expire, never replay, them.
    store = _setup(monkeypatch, tmp_path, jobs=2)
    monkeypatch.setattr("sabiroute.commands._replay_entry", _authorized_executor(lambda e: True))

    class _Later(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> _Later:
            later = NOW.fromordinal(NOW.toordinal() + 2)
            return cls.fromtimestamp(later.timestamp(), tz=UTC)

    monkeypatch.setattr("sabiroute.queue.store.datetime", _Later)
    code = commands.dispatch(["queue", "drain", "--concurrency", "2"])
    out = capsys.readouterr().out
    assert code == commands.EXIT_OK, out
    assert "delivered: 0" in out, out
    assert {e.state for e in store.entries()} == {"expired"}


def test_scheduled_drain_does_not_double_deliver(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # F4 regression: a second scheduled drain over delivered rows replays
    # nothing (entries are claimed, never pending again).
    store = _setup(monkeypatch, tmp_path, jobs=2)
    sent: list[str] = []

    def fake(entry: Any) -> bool:
        sent.append(entry.queue_id)
        return True

    monkeypatch.setattr("sabiroute.commands._replay_entry", _authorized_executor(fake))
    assert commands.dispatch(["queue", "drain", "--concurrency", "2"]) == commands.EXIT_OK
    capsys.readouterr()
    assert commands.dispatch(["queue", "drain", "--concurrency", "2"]) == commands.EXIT_OK
    capsys.readouterr()
    assert sent == []
    assert {e.state for e in store.entries()} == {EXPIRED}


def test_scheduled_drain_rejects_key_bearing_admin_row_before_provider(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store = _setup(monkeypatch, tmp_path, jobs=0)
    entry = _insert_existing_admin(
        store,
        body={
            **_body(),
            "extra_headers": {"Idempotency-Key": "durable-key"},
        },
    )
    provider_calls: list[dict[str, Any]] = []

    class _Engine:
        async def chat_completion(self, *_args: Any, **kwargs: Any) -> dict[str, Any]:
            provider_calls.append(kwargs)
            return {}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine", lambda: _Engine()
    )

    code = commands.dispatch(["queue", "drain", "--concurrency", "2"])
    out = capsys.readouterr().out

    assert code == commands.EXIT_OK, out
    assert "failed: 1" in out
    assert provider_calls == []
    unchanged = store.get(entry.queue_id)
    assert unchanged is not None
    assert unchanged.state == PENDING
    assert unchanged.attempts == 0
    assert unchanged.last_error_class is None


def test_concurrent_drain_past_ttl_admin_preserves_evidence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store = _setup(monkeypatch, tmp_path, jobs=0)
    entry = _insert_existing_admin(
        store,
        body=_body(),
        expires_at=NOW - timedelta(hours=1),
    )
    provider_calls: list[dict[str, Any]] = []

    class _Engine:
        async def chat_completion(self, *_args: Any, **kwargs: Any) -> dict[str, Any]:
            provider_calls.append(kwargs)
            return {}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine", lambda: _Engine()
    )
    code = commands.dispatch(["queue", "drain", "--concurrency", "2"])
    out = capsys.readouterr().out

    assert code == commands.EXIT_OK, out
    assert provider_calls == []
    unchanged = store.get(entry.queue_id)
    assert unchanged is not None
    assert unchanged.state == PENDING
    assert unchanged.expires_at == entry.expires_at
    assert unchanged.attempts == 0
    assert unchanged.last_error_class is None
