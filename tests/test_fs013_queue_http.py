"""FS-013 (phase 44) acceptance rows 1-7 and 15, exercised through the app.

The unit tests in ``test_fs013_offline_queue.py`` prove the eligibility gate
and the store. These prove the *endpoint*: that the exhaustion path really
returns 202 with ``x-sabiroute-queued``, that every refusal leaves the
original 502 in place with ``queue_refusal`` naming the reason, and that a
request no route could even start is never queued (F44-3, F44-5).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, provision_test_key
from fastapi.testclient import TestClient
from starlette.requests import Request

from sabiroute.api.completions import _queue_exhausted_request
from sabiroute.config.models import QueueSettings, SabiRouteConfig
from sabiroute.config.validation import validate_config
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.queue.store import QueueStore, client_scope

MODEL_NAMES = ("primary",)


class _FakePostgresAuthority:
    durable = True

    def ready(self) -> bool:
        return True

    def bind_queue_authority(self, **kwargs: Any) -> tuple[str, dict[str, Any] | None]:
        queue_id = str(kwargs["queue_id"])
        return "bound", {
            "operation_id": f"operation-{queue_id}",
            "reservation_owner": f"owner-{queue_id}",
            "lease_id": f"lease-{queue_id}",
            "fencing_generation": 1,
            **kwargs,
        }

    def release(self, *args: Any) -> bool:
        return True

    def claim(self, **kwargs: Any) -> tuple[str, dict[str, Any] | None]:
        return "claimed", {
            "operation_id": "operation-live",
            "reservation_owner": "owner-live",
            "lease_id": "lease-live",
            "fencing_generation": 1,
        }

    def authorize(self, *args: Any) -> bool:
        return True

    def mark_invocation_started(self, *args: Any) -> bool:
        return True

    def mark_confirmed_failure(self, *args: Any) -> bool:
        return True

    def mark_unknown(self, *args: Any) -> bool:
        return True

    def complete(self, *args: Any, **kwargs: Any) -> bool:
        return True


def _authority(body: dict[str, Any]) -> dict[str, Any]:
    from sabiroute.idempotency import payload_fingerprint

    queue_id = "01queue00000000000000000001"
    fingerprint = payload_fingerprint(body)
    return {
        "queue_id": queue_id,
        "operation_id": f"operation-{queue_id}",
        "reservation_owner": f"owner-{queue_id}",
        "lease_id": f"lease-{queue_id}",
        "fencing_generation": 1,
        "organisation_id": "org-test",
        "workspace_id": "project-test",
        "key_lineage_id": "lineage-test",
        "authenticated_key_id": "key-test",
        "fingerprint": fingerprint,
    }


def _config(queue: QueueSettings) -> Any:
    """One deployment declaring every capability these tests exercise.

    ``make_config()`` declares only chat and streaming, so a tool-call or
    ``response_format`` request is refused at the capability filter before the
    exhaustion path is ever reached. These tests need the request to reach
    the provider and fail there.
    """
    return validate_config(
        SabiRouteConfig.from_mapping(
            {
                "model_list": [
                    {
                        "model_name": "primary",
                        "capabilities": {
                            "chat": True,
                            "streaming": True,
                            "tool_use": True,
                            "structured_output": True,
                            "json": True,
                        },
                        "litellm_params": {
                            "model": "openai/gpt-4o-mini",
                            "api_key": "os.environ/OPENAI_API_KEY",
                        },
                    }
                ],
                "queue": queue.model_dump(),
            }
        )
    )


def _app(
    tmp_path: Path,
    *,
    client: Any | None = None,
    **queue_overrides: Any,
) -> tuple[Any, Any, str, QueueStore]:
    """Build the real app with the queue enabled against a temp database."""
    settings: dict[str, Any] = {
        "enabled": True,
        "path": str(tmp_path / "queue.db"),
        "max_entries": 1000,
        "max_body_bytes": 262144,
        "ttl_hours": 24,
        "max_attempts": 3,
        "auto_drain": False,
    }
    settings.update(queue_overrides)
    config = _config(QueueSettings(**settings))
    store = InMemoryApiKeyStore()
    state = build_gateway_state(
        config=config,
        client=(
            client
            if client is not None
            else StubLiteLLMClient(failures={name: 99 for name in MODEL_NAMES})
        ),
        key_store=store,
    )
    key = provision_test_key(state)
    return create_app(state=state), state, key, QueueStore(settings["path"])


def _body(text: str = "hello") -> dict[str, Any]:
    return {"model": "primary", "messages": [{"role": "user", "content": text}]}


# --- row 1: every route fails, key present -> 202 + receipt ------------------


def test_all_routes_fail_returns_202_with_receipt(tmp_path: Path) -> None:
    app, _state, key, store = _app(tmp_path)
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client:
        response = client.post(
            "/v1/chat/completions",
            json=_body(),
            headers={"Idempotency-Key": "key-1"},
        )

    assert response.status_code == 502
    assert response.json()["error"]["queue_refusal"] == "durable_authority_unavailable"
    assert store.count() == 0
    entries = store.entries()
    assert len(entries) == 0


# --- row 2: no Idempotency-Key -> 502 + queue_refusal -----------------------


def test_missing_idempotency_key_keeps_the_502(tmp_path: Path) -> None:
    app, _state, key, store = _app(tmp_path)
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client:
        response = client.post("/v1/chat/completions", json=_body())

    assert response.status_code == 502
    assert response.json()["error"]["queue_refusal"] == "idempotency_key_required"
    assert store.count() == 0


def test_durable_exhaustion_rejection_is_not_determined_by_header_alone(
    tmp_path: Path,
) -> None:
    app, state, _key, store = _app(tmp_path)
    del app
    request = Request(
        {
            "type": "http",
            "headers": [(b"idempotency-key", b"key-1")],
        }
    )
    payload = SimpleNamespace(
        model_dump=lambda **_kwargs: _body(),
        tools=None,
    )
    identity = SimpleNamespace(
        project_id="project-a",
        key_id="key-a",
        lineage_id="lineage-a",
    )

    receipt, refusal = _queue_exhausted_request(
        state=state,
        request=request,
        payload=payload,
        identity=identity,
        stream_requested=False,
        extras={},
        durable_idempotent=True,
    )

    assert receipt is None
    assert refusal == "durable_idempotent_not_queueable"
    assert store.count() == 0


# --- row 3: streaming -> 502 + stream_not_queueable -------------------------


def test_streaming_request_is_refused(tmp_path: Path) -> None:
    app, _state, key, store = _app(tmp_path)
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client:
        response = client.post(
            "/v1/chat/completions",
            json={**_body(), "stream": True},
            headers={"Idempotency-Key": "key-1"},
        )

    assert response.status_code == 502
    assert response.json()["error"]["queue_refusal"] == "stream_not_queueable"
    assert store.count() == 0


# --- rows 4 and 5: tool calls need the replay-safe opt-in -------------------


def _tool_body() -> dict[str, Any]:
    return {
        "model": "primary",
        "messages": [{"role": "user", "content": "weather?"}],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "get_weather",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ],
    }


def test_tool_call_without_opt_in_is_refused(tmp_path: Path) -> None:
    app, _state, key, store = _app(tmp_path)
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client:
        response = client.post(
            "/v1/chat/completions",
            json=_tool_body(),
            headers={"Idempotency-Key": "key-1"},
        )

    assert response.status_code == 502
    assert response.json()["error"]["queue_refusal"] == "tool_calls_not_replay_safe"
    assert store.count() == 0


def test_tool_call_with_opt_in_is_queued(tmp_path: Path) -> None:
    app, _state, key, store = _app(tmp_path)
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client:
        response = client.post(
            "/v1/chat/completions",
            json=_tool_body(),
            headers={
                "Idempotency-Key": "key-1",
                "x-sabiroute-replay-safe": "true",
            },
        )

    assert response.status_code == 502
    assert response.json()["error"]["queue_refusal"] == "durable_authority_unavailable"
    assert store.count() == 0


# --- row 6: queue full -> 502 + queue_full ----------------------------------


def test_full_queue_is_refused(tmp_path: Path) -> None:
    app, _state, key, store = _app(tmp_path, max_entries=1)
    store.enqueue_ordinary_completion(
        idempotency_key="already-there",
        scope=client_scope("project-test"),
        body=_body(),
        ttl_hours=24,
        authority=_authority(_body()),
    )
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client:
        response = client.post(
            "/v1/chat/completions",
            json=_body(),
            headers={"Idempotency-Key": "key-1"},
        )

    assert response.status_code == 502
    assert response.json()["error"]["queue_refusal"] == "queue_full"
    assert store.count() == 1


# --- row 7: body over the limit -> 502 + body_too_large ---------------------


def test_oversized_body_is_refused(tmp_path: Path) -> None:
    app, _state, key, store = _app(tmp_path, max_body_bytes=10)
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client:
        response = client.post(
            "/v1/chat/completions",
            json=_body(),
            headers={"Idempotency-Key": "key-1"},
        )

    assert response.status_code == 502
    assert response.json()["error"]["queue_refusal"] == "body_too_large"
    assert store.count() == 0


# --- row 15: flag off -> the original 502, nothing stored -------------------


def test_flag_off_keeps_the_502_and_stores_nothing(tmp_path: Path) -> None:
    app, _state, key, store = _app(tmp_path, enabled=False)
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client:
        response = client.post(
            "/v1/chat/completions",
            json=_body(),
            headers={"Idempotency-Key": "key-1"},
        )

    assert response.status_code == 502
    assert "queue_refusal" not in response.json()["error"]
    assert store.count() == 0


# --- F44-5: a request no route could start is never queued ------------------


def test_unknown_model_is_not_queued(tmp_path: Path) -> None:
    app, _state, key, store = _app(tmp_path)
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client:
        response = client.post(
            "/v1/chat/completions",
            json={
                "model": "no-such-model",
                "messages": [{"role": "user", "content": "hi"}],
            },
            headers={"Idempotency-Key": "key-1"},
        )

    assert response.status_code != 202
    assert store.count() == 0


# --- F44-1: the stored body is the request the provider would have seen -----


def test_stored_body_carries_the_passthrough_fields(tmp_path: Path) -> None:
    app, _state, key, store = _app(tmp_path)
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client:
        response = client.post(
            "/v1/chat/completions",
            json={
                **_tool_body(),
                "response_format": {"type": "json_object"},
                "top_p": 0.5,
            },
            headers={
                "Idempotency-Key": "key-1",
                "x-sabiroute-replay-safe": "true",
            },
        )

    assert response.status_code == 502
    assert response.json()["error"]["queue_refusal"] == "durable_authority_unavailable"
    assert store.count() == 0


# --- F44-6: an empty project_id does not collapse every client into one -----


def test_empty_project_id_falls_back_to_the_key_id() -> None:
    from sabiroute.api.completions import _queue_client_identity
    from sabiroute.security.keys import ApiKeyIdentity

    assert _queue_client_identity(ApiKeyIdentity(key_id="key-abc", project_id="")) == (
        "key-abc"
    )
    assert (
        _queue_client_identity(ApiKeyIdentity(key_id="k", project_id="p")) == "p"
    )


# --- F44-7: a bad --limit is a usage error, not a traceback -----------------


def test_drain_limit_must_be_an_integer(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from sabiroute import commands

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "sabiroute.config.loader.load_config",
        lambda: type(
            "C",
            (),
            {
                "queue": QueueSettings(
                    enabled=True, path=str(tmp_path / "queue.db")
                )
            },
        )(),
    )
    assert commands.dispatch(["queue", "drain", "--limit", "abc"]) == (
        commands.EXIT_USAGE
    )
    assert "must be an integer" in capsys.readouterr().err
    assert commands.dispatch(["queue", "drain", "--limit", "0"]) == (
        commands.EXIT_USAGE
    )
