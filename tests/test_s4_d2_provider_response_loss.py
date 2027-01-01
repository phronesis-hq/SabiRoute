"""S4-D2 controlled provider response-loss and outcome-ambiguity regressions."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from sabiroute import commands
from sabiroute.idempotency import payload_fingerprint
from sabiroute.providers.litellm_client import LiteLLMClientError
from sabiroute.providers.protocol import ProviderOutcomeUnknown
from sabiroute.queue.store import QueueStore, client_scope

NOW = datetime(2026, 12, 30, 10, 0, tzinfo=UTC)


def _body() -> dict[str, Any]:
    return {"model": "primary", "messages": [{"role": "user", "content": "hi"}]}


def _authority(queue_id: str, body: dict[str, Any]) -> dict[str, Any]:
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
        "fingerprint": payload_fingerprint(body),
    }


class _Authority:
    durable = True

    def __init__(self, *, authorized: bool = True, complete: bool = True) -> None:
        self.authorized = authorized
        self.complete_result = complete
        self.mark_unknown_calls = 0
        self.complete_calls = 0

    def ready(self) -> bool:
        return True

    def claim_queue_authority(self, **kwargs: Any) -> tuple[str, dict[str, Any] | None]:
        queue_id = str(kwargs["queue_id"])
        return "claimed", {
            "operation_id": f"operation-{queue_id}",
            "reservation_owner": f"owner-{queue_id}",
            "lease_id": f"lease-{queue_id}",
            "fencing_generation": 1,
        }

    def authorize_queue_invocation(self, **_kwargs: Any) -> bool:
        return self.authorized

    def mark_unknown(self, *_args: Any) -> bool:
        self.mark_unknown_calls += 1
        return True

    def complete(self, *_args: Any, **_kwargs: Any) -> bool:
        self.complete_calls += 1
        if isinstance(self.complete_result, Exception):
            raise self.complete_result
        return self.complete_result


def _enqueue(
    tmp_path: Path,
    *,
    idempotency_key: str = "key-a",
) -> tuple[QueueStore, Any]:
    store = QueueStore(tmp_path / "queue.db")
    body = _body()
    queue_id = "01queue00000000000000000020"
    authority = _authority(queue_id, body)
    entry = store.enqueue_ordinary_completion(
        idempotency_key=idempotency_key,
        scope=client_scope("project-a"),
        body=body,
        ttl_hours=24,
        now=NOW,
        authority=authority,
    )
    return store, entry


def test_response_lost_after_acceptance_is_unknown_and_not_retryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, entry = _enqueue(tmp_path)
    counters = {"invoked": 0, "accepted": 0, "delivered": 0}

    class _AcceptedThenLost:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            counters["invoked"] += 1
            counters["accepted"] += 1
            raise httpx.ConnectError("response lost")

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: _AcceptedThenLost(),
    )
    authority = _Authority()

    with pytest.raises(ProviderOutcomeUnknown):
        commands._replay_entry(
            store.entries()[0],
            queue_store=store,
            authority_store=authority,
            now=NOW,
        )

    assert counters == {"invoked": 1, "accepted": 1, "delivered": 0}
    assert authority.mark_unknown_calls == 1


@pytest.mark.parametrize(
    "error",
    [
        LiteLLMClientError("timeout", timed_out=True),
        LiteLLMClientError("reset", status_code=None),
        LiteLLMClientError("bad request", status_code=400),
        LiteLLMClientError("server", status_code=500),
    ],
)
def test_timeout_reset_and_status_errors_are_unknown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: LiteLLMClientError,
) -> None:
    store, _entry = _enqueue(tmp_path)
    counters = {"invoked": 0, "accepted": 0}

    class _ErrorEngine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            counters["invoked"] += 1
            counters["accepted"] += 1
            raise error

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: _ErrorEngine(),
    )
    authority = _Authority()

    with pytest.raises(ProviderOutcomeUnknown):
        commands._replay_entry(
            store.entries()[0],
            queue_store=store,
            authority_store=authority,
            now=NOW,
        )

    assert counters == {"invoked": 1, "accepted": 1}
    assert authority.mark_unknown_calls == 1


def test_failure_before_invocation_and_stale_final_authorization_zero_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, _entry = _enqueue(tmp_path)
    calls = 0

    class _Engine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: _Engine(),
    )
    for authorized in (False,):
        authority = _Authority(authorized=authorized)
        assert commands._replay_entry(
            store.entries()[0],
            queue_store=store,
            authority_store=authority,
            now=NOW,
        ) is False
    assert calls == 0


def test_complete_exception_and_false_result_are_unknown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, _entry = _enqueue(tmp_path)

    class _Engine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: _Engine(),
    )
    for complete in (RuntimeError("postgres unavailable"), False):
        authority = _Authority(complete=complete)
        with pytest.raises(ProviderOutcomeUnknown):
            commands._replay_entry(
                store.entries()[0],
                queue_store=store,
                authority_store=authority,
                now=NOW,
            )


def test_admin_mutation_authority_removed_current_bypass_is_denied(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, entry = _enqueue(tmp_path)
    with store._connect() as connection:
        connection.execute(
            "UPDATE queue_entries SET execution_scope = ?, admission_origin = ?,"
            " authority_operation_id = NULL, authority_owner = NULL,"
            " authority_lease_id = NULL, authority_generation = NULL,"
            " authority_organisation_id = NULL, authority_workspace_id = NULL,"
            " authority_key_lineage_id = NULL,"
            " authority_authenticated_key_id = NULL,"
            " authority_fingerprint = NULL WHERE queue_id = ?",
            ("admin_unkeyed", "admin_job_v1", entry.queue_id),
        )
    calls = 0

    class _Engine:
        async def chat_completion(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"choices": []}

    monkeypatch.setattr(
        "sabiroute.providers.protocol.build_default_engine",
        lambda: _Engine(),
    )
    assert commands._replay_entry(store.entries()[0], queue_store=store) is False
    assert calls == 0
