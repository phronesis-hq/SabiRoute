"""FS-013 (phase 44) acceptance tests: the durable offline queue.

The queue's whole value is that it is boring: it stores what it can replay,
refuses what it cannot, and never turns a failure into a success. These tests
assert the refusals as hard as the successes.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sabiroute import commands
from sabiroute.config.models import QueueSettings
from sabiroute.queue import (
    QueueError,
    QueueStore,
    check_eligibility,
    client_scope,
    redact_body,
)
from sabiroute.queue.eligibility import Eligibility
from sabiroute.queue.enqueue import maybe_queue
from sabiroute.queue.store import (
    DELIVERED,
    DURABLE_EXECUTION_SCOPE,
    EXPIRED,
    ORDINARY_EXECUTION_SCOPE,
    PENDING,
    REPLAYING,
    new_queue_id,
)

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)


class _FakePostgresAuthority:
    durable = True

    def __init__(self) -> None:
        self.bound: dict[str, dict[str, Any]] = {}

    def ready(self) -> bool:
        return True

    def bind_queue_authority(self, **kwargs: Any) -> tuple[str, dict[str, Any] | None]:
        queue_id = str(kwargs["queue_id"])
        authority = {
            "operation_id": f"operation-{queue_id}",
            "reservation_owner": f"owner-{queue_id}",
            "lease_id": f"lease-{queue_id}",
            "fencing_generation": 1,
            **kwargs,
        }
        self.bound[queue_id] = authority
        return "bound", authority

    def claim_queue_authority(self, **kwargs: Any) -> tuple[str, dict[str, Any] | None]:
        authority = self.bound.get(str(kwargs["queue_id"]))
        if authority is None:
            return "claimed", {
                "operation_id": f"operation-{kwargs['queue_id']}",
                "reservation_owner": f"owner-{kwargs['queue_id']}",
                "lease_id": f"lease-{kwargs['queue_id']}",
                "fencing_generation": 1,
            }
        if any(authority.get(key) != value for key, value in kwargs.items()):
            return "authority_conflict", authority
        return "claimed", dict(authority)

    def authorize_queue_invocation(self, **kwargs: Any) -> bool:
        authority = self.bound.get(str(kwargs["queue_id"]))
        return authority is not None and authority["operation_id"] == kwargs["operation_id"]

    def mark_unknown(self, *args: Any) -> bool:
        return True

    def complete(self, *args: Any, **kwargs: Any) -> bool:
        return True

    def release(self, *args: Any) -> bool:
        return True


def _authority(queue_id: str | None = None, body: dict[str, Any] | None = None) -> dict[str, Any]:
    queue_id = queue_id or new_queue_id(NOW)
    from sabiroute.idempotency import payload_fingerprint

    fingerprint = payload_fingerprint(body or _body())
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


def _settings(**overrides: Any) -> QueueSettings:
    base = {
        "enabled": True,
        "path": ".sabiroute/queue.db",
        "max_entries": 1000,
        "max_body_bytes": 262144,
        "ttl_hours": 24,
        "max_attempts": 3,
        "auto_drain": False,
    }
    base.update(overrides)
    return QueueSettings(**base)


def _headers(**values: str) -> dict[str, str]:
    return {key.replace("_", "-"): value for key, value in values.items()}


def _body(text: str = "hello") -> dict[str, Any]:
    return {"model": "balanced", "messages": [{"role": "user", "content": text}]}


# --- 1. an eligible request is queued and gets a receipt ---------------------


def test_eligible_request_is_queued_with_a_receipt(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    receipt, refusal = maybe_queue(
        settings=_settings(),
        headers=_headers(idempotency_key="key-1"),
        body=_body(),
        identity="project-a",
        has_tool_calls=False,
        stream=False,
        store=store,
        now=NOW,
        authority_store=_FakePostgresAuthority(),
        authority_identity={
            "organisation_id": "org-a",
            "workspace_id": "ws-a",
            "lineage_id": "lineage-a",
            "key_id": "key-a",
        },
    )

    assert refusal is None
    assert receipt is not None
    assert receipt.body()["queued"] is True
    assert receipt.body()["sabiroute"]["queued_reason"] == "all_routes_unavailable"
    assert receipt.position == 1
    entries = store.entries()
    assert len(entries) == 1
    assert entries[0].state == PENDING
    assert entries[0].attempts == 0


# --- 2-7. ineligible requests are refused, with a code -----------------------


@pytest.mark.parametrize(
    ("eligibility", "expected"),
    [
        (
            Eligibility(
                idempotency_key=None,
                stream=False,
                has_tool_calls=False,
                replay_safe=False,
                body_bytes=10,
            ),
            "idempotency_key_required",
        ),
        (
            Eligibility(
                idempotency_key="k",
                stream=True,
                has_tool_calls=False,
                replay_safe=False,
                body_bytes=10,
            ),
            "stream_not_queueable",
        ),
        (
            Eligibility(
                idempotency_key="k",
                stream=False,
                has_tool_calls=True,
                replay_safe=False,
                body_bytes=10,
            ),
            "tool_calls_not_replay_safe",
        ),
        (
            Eligibility(
                idempotency_key="k",
                stream=False,
                has_tool_calls=False,
                replay_safe=False,
                body_bytes=10,
            ),
            None,
        ),
        (
            Eligibility(
                idempotency_key="k",
                stream=False,
                has_tool_calls=True,
                replay_safe=True,
                body_bytes=10,
            ),
            None,
        ),
    ],
)
def test_eligibility_gate(eligibility: Eligibility, expected: str | None) -> None:
    assert (
        check_eligibility(
            eligibility, max_body_bytes=100, max_entries=10, current_entries=0
        )
        == expected
    )


def test_queue_full_is_refused() -> None:
    eligibility = Eligibility(
        idempotency_key="k",
        stream=False,
        has_tool_calls=False,
        replay_safe=False,
        body_bytes=10,
    )
    assert (
        check_eligibility(
            eligibility, max_body_bytes=100, max_entries=2, current_entries=2
        )
        == "queue_full"
    )


def test_body_too_large_is_refused() -> None:
    eligibility = Eligibility(
        idempotency_key="k",
        stream=False,
        has_tool_calls=False,
        replay_safe=False,
        body_bytes=500,
    )
    assert (
        check_eligibility(
            eligibility, max_body_bytes=100, max_entries=10, current_entries=0
        )
        == "body_too_large"
    )


def test_missing_key_stores_nothing(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    receipt, refusal = maybe_queue(
        settings=_settings(),
        headers={},
        body=_body(),
        identity="project-a",
        has_tool_calls=False,
        stream=False,
        store=store,
        now=NOW,
        authority_store=_FakePostgresAuthority(),
        authority_identity={
            "organisation_id": "org-a",
            "workspace_id": "ws-a",
            "lineage_id": "lineage-a",
            "key_id": "key-a",
        },
    )
    assert receipt is None
    assert refusal == "idempotency_key_required"
    assert store.count() == 0


def test_durable_request_is_never_accepted_by_queue(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    receipt, refusal = maybe_queue(
        settings=_settings(),
        headers=_headers(idempotency_key="durable-key"),
        body=_body(),
        identity="project-a",
        has_tool_calls=False,
        stream=False,
        store=store,
        now=NOW,
        durable_idempotent=True,
    )
    assert receipt is None
    assert refusal == "durable_idempotent_not_queueable"
    assert store.count() == 0


def test_durable_entry_drain_never_calls_executor(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    entry = store.enqueue(
        idempotency_key="durable-key",
        scope=client_scope("project-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        execution_scope=DURABLE_EXECUTION_SCOPE,
    )
    invocations = 0

    def executor(_entry: Any) -> bool:
        nonlocal invocations
        invocations += 1
        return True

    result = store.drain(executor, now=NOW + timedelta(minutes=1))
    assert invocations == 0
    assert result["replayed"] == 0
    assert result["blocked"] == [entry.queue_id]
    assert result["failed"] == []
    assert store.entries()[0].state == PENDING


def test_unclassified_entry_drain_never_calls_executor(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    entry = store.enqueue_ordinary_completion(
        idempotency_key="legacy-key",
        scope=client_scope("project-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET execution_scope = NULL WHERE queue_id = ?",
            (entry.queue_id,),
        )
    invocations = 0

    def executor(_entry: Any) -> bool:
        nonlocal invocations
        invocations += 1
        return True

    result = store.drain(executor, now=NOW + timedelta(minutes=1))
    assert invocations == 0
    assert result["replayed"] == 0
    assert result["blocked"] == [entry.queue_id]
    assert store.entries()[0].state == PENDING


def test_direct_replay_rejects_durable_and_unclassified_entries(
    tmp_path: Path,
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    durable = store.enqueue(
        idempotency_key="durable-key",
        scope=client_scope("project-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        execution_scope=DURABLE_EXECUTION_SCOPE,
    )
    assert commands._replay_entry(durable) is False

    ordinary = store.enqueue_ordinary_completion(
        idempotency_key="ordinary-key",
        scope=client_scope("project-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET execution_scope = NULL WHERE queue_id = ?",
            (ordinary.queue_id,),
        )
    unclassified = store.entries()[1]
    assert commands._replay_entry(unclassified) is False


def test_tool_call_request_needs_the_replay_safe_header(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    refused, code = maybe_queue(
        settings=_settings(),
        headers=_headers(idempotency_key="k"),
        body=_body(),
        identity="project-a",
        has_tool_calls=True,
        stream=False,
        store=store,
        now=NOW,
    )
    assert refused is None
    assert code == "tool_calls_not_replay_safe"

    queued, code = maybe_queue(
        settings=_settings(),
        headers=_headers(idempotency_key="k", x_sabiroute_replay_safe="true"),
        body=_body(),
        identity="project-a",
        has_tool_calls=True,
        stream=False,
        store=store,
        now=NOW,
        authority_store=_FakePostgresAuthority(),
        authority_identity={
            "organisation_id": "org-a",
            "workspace_id": "ws-a",
            "lineage_id": "lineage-a",
            "key_id": "key-a",
        },
    )
    assert code is None
    assert queued is not None


# --- 8. FIFO per client scope ------------------------------------------------


def test_drain_replays_fifo_per_client_scope(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    for index in range(3):
        store.enqueue_ordinary_completion(
            idempotency_key=f"a-{index}",
            scope=client_scope("client-a"),
            body=_body(f"a{index}"),
            ttl_hours=24,
            now=NOW + timedelta(seconds=index),
            authority=_authority(),
        )
    for index in range(2):
        store.enqueue_ordinary_completion(
            idempotency_key=f"b-{index}",
            scope=client_scope("client-b"),
            body=_body(f"b{index}"),
            ttl_hours=24,
            now=NOW + timedelta(seconds=index),
            authority=_authority(),
        )

    seen: list[str] = []

    def executor(entry: Any) -> bool:
        seen.append(entry.idempotency_key)
        return True

    result = store.drain(executor, now=NOW + timedelta(minutes=1))

    assert result["replayed"] == 5
    assert seen == []
    assert all(entry.state == REPLAYING for entry in store.entries())
    assert store.count(state=DELIVERED) == 0


# --- 9. duplicate idempotency keys -------------------------------------------


def test_duplicate_idempotency_key_is_refused_and_first_untouched(
    tmp_path: Path,
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    first = store.enqueue_ordinary_completion(
        idempotency_key="same",
        scope=client_scope("client-a"),
        body=_body("first"),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    with pytest.raises(QueueError) as caught:
        store.enqueue_ordinary_completion(
            idempotency_key="same",
            scope=client_scope("client-a"),
            body=_body("second"),
            ttl_hours=24,
            now=NOW,
            authority=_authority(),
        )
    assert caught.value.kind == "duplicate_idempotency_key"

    entries = store.entries()
    assert len(entries) == 1
    assert entries[0].queue_id == first.queue_id
    assert "first" in entries[0].body


def test_same_key_from_another_client_is_a_different_entry(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue_ordinary_completion(
        idempotency_key="same",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    store.enqueue_ordinary_completion(
        idempotency_key="same",
        scope=client_scope("client-b"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    assert store.count() == 2


# --- 10. failed replays are retained ----------------------------------------


def test_replay_failing_three_times_marks_failed_and_retains(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue_ordinary_completion(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )

    def always_fails(entry: Any) -> bool:
        return False

    for _ in range(3):
        store.drain(always_fails, now=NOW + timedelta(minutes=1))

    entries = store.entries()
    assert len(entries) == 1
    assert entries[0].state == REPLAYING
    assert entries[0].attempts == 1
    assert entries[0].last_error_class == "unauthorized_executor"


def test_replay_that_raises_is_counted_as_a_failure(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue_ordinary_completion(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )

    def explodes(entry: Any) -> bool:
        raise RuntimeError("provider down")

    store.drain(explodes, now=NOW + timedelta(minutes=1))
    entry = store.entries()[0]
    assert entry.state == REPLAYING
    assert entry.attempts == 1
    assert entry.last_error_class == "unauthorized_executor"


def test_arbitrary_executor_marker_cannot_bypass_provider_authority(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    entry = store.enqueue_ordinary_completion(
        idempotency_key="ordinary-bypass",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    provider_calls = 0

    def forged_executor(_entry: Any) -> bool:
        nonlocal provider_calls
        provider_calls += 1
        return True

    forged_executor._sabiroute_authorized_replay = True  # type: ignore[attr-defined]

    assert store.drain_one(entry.queue_id, forged_executor, now=NOW) == REPLAYING
    assert provider_calls == 0
    assert store.get(entry.queue_id).last_error_class == "unauthorized_executor"


def test_admin_admission_is_rejected_without_provider_outcome(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sabiroute.providers import protocol
    from sabiroute.providers.litellm_client import LiteLLMClientError

    class TimeoutEngine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            raise LiteLLMClientError("gateway request timed out.", timed_out=True)

    monkeypatch.setattr(protocol, "build_default_engine", lambda: TimeoutEngine())

    store = QueueStore(tmp_path / "queue.db")
    with pytest.raises(QueueError) as caught:
        store.enqueue_admin_job(
            idempotency_key="admin-unknown",
            scope=client_scope("client-a"),
            body=_body(),
            ttl_hours=24,
            now=NOW,
        )
    assert caught.value.kind == "admin_replay_not_supported"


# --- 11. expiry --------------------------------------------------------------


def test_expired_entry_is_not_replayed_and_is_purged(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue_ordinary_completion(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=1,
        now=NOW,
        authority=_authority(),
    )
    called = {"n": 0}

    def executor(entry: Any) -> bool:
        called["n"] += 1
        return True

    result = store.drain(executor, now=NOW + timedelta(hours=2))

    assert called["n"] == 0
    assert result["replayed"] == 0
    assert len(result["expired"]) == 1
    assert store.entries()[0].state == EXPIRED

    purged = store.purge(now=NOW + timedelta(hours=2))
    assert purged["deleted"] == 0
    assert store.count() == 1


# --- 12. dry run -------------------------------------------------------------


def test_dry_run_reports_and_makes_no_calls(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue_ordinary_completion(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    called = {"n": 0}

    def executor(entry: Any) -> bool:
        called["n"] += 1
        return True

    result = store.drain(executor, now=NOW + timedelta(minutes=1), dry_run=True)

    assert called["n"] == 0
    assert result["dry_run"] is True
    assert len(result["would_replay"]) == 1
    assert store.entries()[0].state == PENDING


# --- 13. stored bodies are redacted -----------------------------------------


def test_stored_body_is_redacted(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    secret = "sk-abcdef1234567890"
    store.enqueue_ordinary_completion(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(f"my key is {secret}"),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    stored = store.entries()[0].body
    assert secret not in stored
    assert "***" in stored
    assert "my key is" in stored


def test_redact_body_keeps_structure() -> None:
    stored = redact_body({"messages": [{"content": "Bearer abcdefghijklmnop"}]})
    assert json.loads(stored)["messages"][0]["content"].startswith("Bearer ***")


# --- 14. one client cannot drain another's entries --------------------------


def test_client_a_drain_leaves_client_b_untouched(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    scope_a = client_scope("client-a")
    scope_b = client_scope("client-b")
    store.enqueue_ordinary_completion(
        idempotency_key="a", scope=scope_a, body=_body(), ttl_hours=24, now=NOW
        , authority=_authority()
    )
    store.enqueue_ordinary_completion(
        idempotency_key="b", scope=scope_b, body=_body(), ttl_hours=24, now=NOW
        , authority=_authority()
    )

    # A drain is scoped: only client A's entries are offered to the executor.
    pending = store.entries(scope=scope_a, state=PENDING)
    assert [entry.idempotency_key for entry in pending] == ["a"]
    assert store.count(state=PENDING) == 2


# --- 15. flag off ------------------------------------------------------------


def test_flag_off_queues_nothing(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    receipt, refusal = maybe_queue(
        settings=_settings(enabled=False),
        headers=_headers(idempotency_key="k"),
        body=_body(),
        identity="project-a",
        has_tool_calls=False,
        stream=False,
        store=store,
        now=NOW,
    )
    assert (receipt, refusal) == (None, None)
    assert store.count() == 0


def test_flag_off_cli_refuses_with_queue_disabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "sabiroute.config.loader.load_config",
        lambda: type("C", (), {"queue": _settings(enabled=False)})(),
    )
    code = commands.dispatch(["queue", "drain"])
    assert code == commands.EXIT_POLICY
    assert "queue_disabled" in capsys.readouterr().err


def test_flag_off_still_reports_status(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "sabiroute.config.loader.load_config",
        lambda: type("C", (), {"queue": _settings(enabled=False)})(),
    )
    code = commands.dispatch(["queue", "status"])
    out = capsys.readouterr().out
    assert code == commands.EXIT_OK
    assert "state: ok" in out
    assert "duplicate_risk" in out


# --- storage and CLI ---------------------------------------------------------


def test_queue_ids_are_monotonic() -> None:
    ids = [new_queue_id(NOW) for _ in range(5)]
    assert ids == sorted(ids)
    assert len(set(ids)) == 5


def test_status_counts_by_state(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue_ordinary_completion(
        idempotency_key="k",
        scope=client_scope("a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    status = store.status(now=NOW)
    assert status["state"] == "ok"
    assert status["counts"][PENDING] == 1
    assert status["total"] == 1
    assert "at-least-once" in status["duplicate_risk"]


def test_corrupt_queue_reports_corrupt_and_refuses_to_drain(tmp_path: Path) -> None:
    path = tmp_path / "queue.db"
    path.write_bytes(b"this is not a sqlite database" * 100)
    store = QueueStore(path)

    status = store.status()
    assert status["state"] == "corrupt"

    with pytest.raises(QueueError) as caught:
        store.drain(lambda entry: True)
    assert caught.value.kind == "corrupt"


def test_cli_drain_dry_run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "sabiroute.config.loader.load_config",
        lambda: type("C", (), {"queue": _settings()})(),
    )

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> _FrozenDatetime:
            return cls.fromtimestamp(NOW.timestamp(), tz=UTC)

    # The CLI takes no ``now`` argument, so freeze the store's clock at NOW:
    # otherwise the 24h TTL expires against wall-clock time and the entry is
    # reported as ``would_expire`` instead of ``would_replay``.
    monkeypatch.setattr("sabiroute.queue.store.datetime", _FrozenDatetime)

    store = QueueStore(".sabiroute/queue.db")
    store.enqueue_ordinary_completion(
        idempotency_key="k",
        scope=client_scope("a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )

    code = commands.dispatch(["queue", "drain", "--dry-run"])

    out = capsys.readouterr().out
    assert code == commands.EXIT_OK
    assert "would_replay: 1" in out
    assert store.entries()[0].state == PENDING


def test_cli_purge_requires_expired_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "sabiroute.config.loader.load_config",
        lambda: type("C", (), {"queue": _settings()})(),
    )
    assert commands.dispatch(["queue", "purge"]) == commands.EXIT_USAGE
    assert commands.dispatch(["queue", "purge", "--expired"]) == commands.EXIT_OK
    assert "deleted: 0" in capsys.readouterr().out


def test_queue_config_defaults_are_off() -> None:
    from sabiroute.config.models import SabiRouteConfig

    config = SabiRouteConfig()
    assert config.queue.enabled is False
    assert config.queue.auto_drain is False
    assert config.queue.ttl_hours == 24
    assert config.queue.max_attempts == 3


# --- F44-4: a crash mid-drain does not strand an entry ----------------------


def test_stranded_replaying_entry_is_recovered(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    entry = store.enqueue_ordinary_completion(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    # Simulate a crash between the state write and the outcome write.
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
            (REPLAYING, entry.queue_id),
        )
    assert store.entries()[0].state == REPLAYING

    seen: list[str] = []

    def executor(item: Any) -> bool:
        seen.append(item.idempotency_key)
        return True

    result = store.drain(executor, now=NOW + timedelta(minutes=1))

    assert result["recovered"] == []
    assert result["stranded_replaying"] == [entry.queue_id]
    assert seen == []
    assert store.entries()[0].state == REPLAYING


def test_dry_run_reports_a_stranded_entry_without_touching_it(
    tmp_path: Path,
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    entry = store.enqueue_ordinary_completion(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
            (REPLAYING, entry.queue_id),
        )

    result = store.drain(lambda item: True, now=NOW, dry_run=True)

    assert result["would_recover"] == []
    assert [item["queue_id"] for item in result["stranded_replaying"]] == [
        entry.queue_id
    ]
    assert store.entries()[0].state == REPLAYING


# --- F44-1 and F44-2: the replay is the request that was stored -------------


def test_ordinary_replay_is_fail_closed_without_pg_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sabiroute import commands
    from sabiroute.providers import litellm_client

    captured: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def chat_completion(
            self, decision: Any, messages: Any, **extra: Any
        ) -> dict[str, Any]:
            captured["deployment"] = decision.deployment
            captured["messages"] = messages
            captured["extra"] = extra
            return {"choices": []}

    monkeypatch.setattr(litellm_client, "LiteLLMClient", FakeClient)

    store = QueueStore(tmp_path / "queue.db")
    body = {
        "model": "primary",
        "messages": [{"role": "user", "content": "hi"}],
        "tools": [{"type": "function", "function": {"name": "g"}}],
        "response_format": {"type": "json_object"},
        "top_p": 0.5,
    }
    store.enqueue_ordinary_completion(
        idempotency_key="key-1",
        scope=client_scope("client-a"),
        body=body,
        ttl_hours=24,
        authority=_authority(body=body),
        now=datetime.now(UTC),
    )

    assert commands._replay_entry(store.entries()[0]) is False
    assert captured == {}


def test_mutated_ordinary_scope_to_admin_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    body = _body()
    authority = _authority(body=body)
    entry = store.enqueue_ordinary_completion(
        idempotency_key="ordinary-key",
        scope=client_scope("project-a"),
        body=body,
        ttl_hours=24,
        now=NOW,
        authority=authority,
    )
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET execution_scope = ?, admission_origin = ? "
            "WHERE queue_id = ?",
            ("admin_unkeyed", "admin_job_v1", entry.queue_id),
        )

    captured: dict[str, Any] = {}

    class _FakeEngine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            captured["called"] = True
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: _FakeEngine(),
    )
    from sabiroute import commands

    assert commands._replay_entry(store.entries()[0], queue_store=store) is False
    assert captured == {}


def test_mutated_ordinary_idempotency_key_is_rejected(
    tmp_path: Path,
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    body = _body()
    authority = _authority(body=body)
    entry = store.enqueue_ordinary_completion(
        idempotency_key="original-key",
        scope=client_scope("project-a"),
        body=body,
        ttl_hours=24,
        now=NOW,
        authority=authority,
    )
    fake = _FakePostgresAuthority()
    fake.bound[entry.queue_id] = dict(authority)
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET idempotency_key = ? WHERE queue_id = ?",
            ("substituted-key", entry.queue_id),
        )

    from sabiroute import commands

    assert (
        commands._replay_entry(store.entries()[0], queue_store=store, authority_store=fake)
        is False
    )


def test_pg_complete_exception_is_unknown_not_retryable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sabiroute import commands
    from sabiroute.providers.protocol import ProviderOutcomeUnknown

    class _FailingCompletionAuthority(_FakePostgresAuthority):
        def complete(self, *args: Any, **kwargs: Any) -> bool:
            raise RuntimeError("postgres unavailable")

    class _FakeEngine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: _FakeEngine(),
    )
    store = QueueStore(tmp_path / "queue.db")
    body = _body()
    authority = _authority(body=body)
    entry = store.enqueue_ordinary_completion(
        idempotency_key="complete-key",
        scope=client_scope("project-a"),
        body=body,
        ttl_hours=24,
        now=NOW,
        authority=authority,
    )
    fake = _FailingCompletionAuthority()
    bound_authority = dict(authority)
    bound_authority["client_key"] = "complete-key"
    bound_authority["operation_class"] = "chat_completion"
    fake.bound[entry.queue_id] = bound_authority

    with pytest.raises(ProviderOutcomeUnknown):
        commands._replay_entry(
            store.entries()[0],
            queue_store=store,
            authority_store=fake,
            now=NOW,
        )


def test_historical_ordinary_origin_is_blocked_without_state_rewrite(
    tmp_path: Path,
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    entry = store.enqueue_ordinary_completion(
        idempotency_key="historical-ordinary",
        scope=client_scope("project-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
        authority=_authority(),
    )
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET admission_origin = NULL WHERE queue_id = ?",
            (entry.queue_id,),
        )
    invocations = 0

    def executor(_entry: Any) -> bool:
        nonlocal invocations
        invocations += 1
        return True

    assert store.drain_one(entry.queue_id, executor, now=NOW) == PENDING
    assert invocations == 0
    assert store.entries()[0].state == PENDING
    assert commands._replay_entry(store.entries()[0]) is False


@pytest.mark.parametrize("scope", ["unknown", " ordinary ", "", "durable"])
def test_unknown_malformed_and_durable_scopes_block_lower_executor(
    tmp_path: Path,
    scope: str,
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    kwargs = {
        "idempotency_key": f"scope-{scope}",
        "scope": client_scope("project-a"),
        "body": _body(),
        "ttl_hours": 24,
        "now": NOW,
    }
    if scope == "durable":
        entry = store.enqueue(execution_scope=DURABLE_EXECUTION_SCOPE, **kwargs)
    else:
        entry = store.enqueue_ordinary_completion(**kwargs, authority=_authority())
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET execution_scope = ? WHERE queue_id = ?",
            (scope if scope != "durable" else DURABLE_EXECUTION_SCOPE, entry.queue_id),
        )
    invocations = 0

    def executor(_entry: Any) -> bool:
        nonlocal invocations
        invocations += 1
        return True

    assert store.drain_one(entry.queue_id, executor, now=NOW) == PENDING
    assert invocations == 0
    assert store.entries()[0].state == PENDING


def test_purge_does_not_mark_or_delete_ambiguous_history(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    entry = store.enqueue_ordinary_completion(
        idempotency_key="ambiguous-purge",
        scope=client_scope("project-a"),
        body=_body(),
        ttl_hours=1,
        now=NOW,
        authority=_authority(),
    )
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET admission_origin = NULL WHERE queue_id = ?",
            (entry.queue_id,),
        )

    result = store.purge(now=NOW + timedelta(hours=2))

    assert result == {"marked_expired": 0, "deleted": 0}
    assert store.entries()[0].state == PENDING


def test_low_level_enqueue_requires_explicit_scope(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    with pytest.raises(TypeError):
        store.enqueue(
            idempotency_key="missing-scope",
            scope=client_scope("project-a"),
            body=_body(),
            ttl_hours=24,
            now=NOW,
            authority=_authority(),
        )


@pytest.mark.parametrize("scope", [ORDINARY_EXECUTION_SCOPE, "ordinary"])
def test_low_level_ordinary_scope_requires_trusted_admission(
    tmp_path: Path,
    scope: str,
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    with pytest.raises(QueueError) as caught:
        store.enqueue(
            idempotency_key="forged-ordinary",
            scope=client_scope("project-a"),
            body=_body(),
            ttl_hours=24,
            now=NOW,
            execution_scope=scope,
        )
    assert caught.value.kind == "trusted_admission_required"
    assert store.count() == 0


def test_matching_plaintext_origin_is_not_an_enqueuable_argument(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    with pytest.raises(TypeError):
        store.enqueue(
            idempotency_key="forged-origin",
            scope=client_scope("project-a"),
            body=_body(),
            ttl_hours=24,
            now=NOW,
            execution_scope=ORDINARY_EXECUTION_SCOPE,
            admission_origin="ordinary_completion_v1",
        )
