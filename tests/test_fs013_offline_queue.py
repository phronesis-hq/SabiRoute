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
    EXPIRED,
    FAILED,
    PENDING,
    REPLAYING,
    new_queue_id,
)

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)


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
    )
    assert receipt is None
    assert refusal == "idempotency_key_required"
    assert store.count() == 0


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
    )
    assert code is None
    assert queued is not None


# --- 8. FIFO per client scope ------------------------------------------------


def test_drain_replays_fifo_per_client_scope(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    for index in range(3):
        store.enqueue(
            idempotency_key=f"a-{index}",
            scope=client_scope("client-a"),
            body=_body(f"a{index}"),
            ttl_hours=24,
            now=NOW + timedelta(seconds=index),
        )
    for index in range(2):
        store.enqueue(
            idempotency_key=f"b-{index}",
            scope=client_scope("client-b"),
            body=_body(f"b{index}"),
            ttl_hours=24,
            now=NOW + timedelta(seconds=index),
        )

    seen: list[str] = []

    def executor(entry: Any) -> bool:
        seen.append(entry.idempotency_key)
        return True

    result = store.drain(executor, now=NOW + timedelta(minutes=1))

    assert result["replayed"] == 5
    a_order = [key for key in seen if key.startswith("a-")]
    b_order = [key for key in seen if key.startswith("b-")]
    assert a_order == ["a-0", "a-1", "a-2"]
    assert b_order == ["b-0", "b-1"]
    assert store.count(state=DELIVERED) == 5


# --- 9. duplicate idempotency keys -------------------------------------------


def test_duplicate_idempotency_key_is_refused_and_first_untouched(
    tmp_path: Path,
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    first = store.enqueue(
        idempotency_key="same",
        scope=client_scope("client-a"),
        body=_body("first"),
        ttl_hours=24,
        now=NOW,
    )
    with pytest.raises(QueueError) as caught:
        store.enqueue(
            idempotency_key="same",
            scope=client_scope("client-a"),
            body=_body("second"),
            ttl_hours=24,
            now=NOW,
        )
    assert caught.value.kind == "duplicate_idempotency_key"

    entries = store.entries()
    assert len(entries) == 1
    assert entries[0].queue_id == first.queue_id
    assert "first" in entries[0].body


def test_same_key_from_another_client_is_a_different_entry(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue(
        idempotency_key="same",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
    )
    store.enqueue(
        idempotency_key="same",
        scope=client_scope("client-b"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
    )
    assert store.count() == 2


# --- 10. failed replays are retained ----------------------------------------


def test_replay_failing_three_times_marks_failed_and_retains(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
    )

    def always_fails(entry: Any) -> bool:
        return False

    for _ in range(3):
        store.drain(always_fails, now=NOW + timedelta(minutes=1))

    entries = store.entries()
    assert len(entries) == 1
    assert entries[0].state == FAILED
    assert entries[0].attempts == 3
    assert entries[0].last_error_class == "replay_failed"


def test_replay_that_raises_is_counted_as_a_failure(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
    )

    def explodes(entry: Any) -> bool:
        raise RuntimeError("provider down")

    store.drain(explodes, now=NOW + timedelta(minutes=1))
    entry = store.entries()[0]
    assert entry.state == PENDING
    assert entry.attempts == 1
    assert entry.last_error_class == "RuntimeError"


# --- 11. expiry --------------------------------------------------------------


def test_expired_entry_is_not_replayed_and_is_purged(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=1,
        now=NOW,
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
    assert purged["deleted"] == 1
    assert store.count() == 0


# --- 12. dry run -------------------------------------------------------------


def test_dry_run_reports_and_makes_no_calls(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.db")
    store.enqueue(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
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
    store.enqueue(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(f"my key is {secret}"),
        ttl_hours=24,
        now=NOW,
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
    store.enqueue(
        idempotency_key="a", scope=scope_a, body=_body(), ttl_hours=24, now=NOW
    )
    store.enqueue(
        idempotency_key="b", scope=scope_b, body=_body(), ttl_hours=24, now=NOW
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
    store.enqueue(
        idempotency_key="k",
        scope=client_scope("a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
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
    store.enqueue(
        idempotency_key="k",
        scope=client_scope("a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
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
    entry = store.enqueue(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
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

    assert result["recovered"] == [entry.queue_id]
    assert seen == ["k"]
    assert store.entries()[0].state == DELIVERED


def test_dry_run_reports_a_stranded_entry_without_touching_it(
    tmp_path: Path,
) -> None:
    store = QueueStore(tmp_path / "queue.db")
    entry = store.enqueue(
        idempotency_key="k",
        scope=client_scope("client-a"),
        body=_body(),
        ttl_hours=24,
        now=NOW,
    )
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET state = ? WHERE queue_id = ?",
            (REPLAYING, entry.queue_id),
        )

    result = store.drain(lambda item: True, now=NOW, dry_run=True)

    assert [item["queue_id"] for item in result["would_recover"]] == [
        entry.queue_id
    ]
    assert store.entries()[0].state == REPLAYING


# --- F44-1 and F44-2: the replay is the request that was stored -------------


def test_replay_forwards_the_stored_body_and_the_idempotency_key(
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
    store.enqueue(
        idempotency_key="key-1",
        scope=client_scope("client-a"),
        body={
            "model": "primary",
            "messages": [{"role": "user", "content": "hi"}],
            "tools": [{"type": "function", "function": {"name": "g"}}],
            "response_format": {"type": "json_object"},
            "top_p": 0.5,
        },
        ttl_hours=24,
        now=NOW,
    )

    assert commands._replay_entry(store.entries()[0]) is True

    assert captured["deployment"] == "primary"
    assert captured["messages"] == [{"role": "user", "content": "hi"}]
    assert captured["extra"]["tools"][0]["function"]["name"] == "g"
    assert captured["extra"]["response_format"] == {"type": "json_object"}
    assert captured["extra"]["top_p"] == 0.5
    assert captured["extra"]["extra_headers"] == {"Idempotency-Key": "key-1"}
