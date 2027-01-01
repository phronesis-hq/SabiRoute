"""TBR-13 — opt-in, redacted, bounded conversation store.

Covers the spec's acceptance tests: nothing is stored without the opt-in
header and the config flag, secrets never reach storage, the bounds hold, the
admin routes expose metadata only, and delete is a hard delete.

Every assertion here is about behaviour this slice owns. Nothing in this file
claims a provider was contacted.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
    with_deferred_features,
)
from fastapi.testclient import TestClient

from sabiroute.conversations.store import (
    CONVERSATION_HEADER,
    REDACTED,
    ConversationPolicy,
    ConversationStore,
    redact_turn,
)
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "test-admin-conversation-secret"

# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------


def _store(**overrides: Any) -> ConversationStore:
    """An enabled store with the spec's defaults unless a test says otherwise."""
    return ConversationStore(ConversationPolicy(enabled=True, **overrides))


def _append(store: ConversationStore, text: str, **overrides: Any) -> bool:
    fields: dict[str, Any] = {
        "tenant_id": "tenant-a",
        "project_id": "project-a",
        "conversation_id": "conv-1",
        "role": "user",
        "text": text,
    }
    fields.update(overrides)
    return store.append(**fields)


def _config(*, enabled: bool) -> Any:
    """The shared test config with the conversation store switched on or off."""
    return with_deferred_features(
        make_config().model_copy(
            update={"conversations": ConversationPolicy(enabled=enabled)}
        ),
        admin_extensions=True,
    )


def _app(monkeypatch: pytest.MonkeyPatch, *, enabled: bool) -> Any:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    client = StubLiteLLMClient()
    state = build_gateway_state(
        config=_config(enabled=enabled), client=client, key_store=InMemoryApiKeyStore()
    )
    key = provision_test_key(state)
    app = create_app(state=state)
    app.state.test_key = key
    app.state.stub_client = client
    return app


def _body(**extra: Any) -> dict[str, Any]:
    return {
        "model": "primary",
        "messages": [{"role": "user", "content": "hello"}],
        **extra,
    }


# ---------------------------------------------------------------------------
# D-13-B: off by default, and the header is the opt-in
# ---------------------------------------------------------------------------


def test_disabled_store_writes_nothing() -> None:
    """D-13-B: a disabled store is inert even when a caller appends."""
    store = ConversationStore(ConversationPolicy(enabled=False))
    assert _append(store, "hello") is False
    assert store.list("tenant-a") == []


def test_enabled_store_without_header_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-13-B: the config flag alone is not consent; the header is."""
    app = _app(monkeypatch, enabled=True)
    with TestClient(
        app, headers={"Authorization": f"Bearer {app.state.test_key}"}
    ) as client:
        response = client.post("/v1/chat/completions", json=_body())
    assert response.status_code == 200
    assert app.state.gateway.conversations.list("project-test") == []


def test_header_without_config_flag_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-13-B: the header alone is not consent either; both gates must open."""
    app = _app(monkeypatch, enabled=False)
    with TestClient(
        app,
        headers={
            "Authorization": f"Bearer {app.state.test_key}",
            CONVERSATION_HEADER: "conv-1",
        },
    ) as client:
        response = client.post("/v1/chat/completions", json=_body())
    assert response.status_code == 200
    assert app.state.gateway.conversations is None


def test_header_and_flag_store_the_turn_pair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-13-A: with both gates open, the user turn and the reply are kept."""
    app = _app(monkeypatch, enabled=True)
    with TestClient(
        app,
        headers={
            "Authorization": f"Bearer {app.state.test_key}",
            CONVERSATION_HEADER: "conv-1",
        },
    ) as client:
        response = client.post("/v1/chat/completions", json=_body())
    assert response.status_code == 200
    listed = app.state.gateway.conversations.list("project-test")
    assert len(listed) == 1
    assert listed[0]["conversation_id"] == "conv-1"
    assert listed[0]["turns"] == 2


# ---------------------------------------------------------------------------
# D-13-C: redaction happens before anything is kept
# ---------------------------------------------------------------------------


def test_redact_turn_masks_a_secret() -> None:
    """D-13-C: a recognisable secret never survives into stored text."""
    stored, was_redacted = redact_turn("my key is sk-abcdef0123456789abcdef")
    assert was_redacted is True
    assert "sk-abcdef0123456789abcdef" not in stored


def test_redact_turn_leaves_ordinary_text_alone() -> None:
    """D-13-C: redaction is not a rewrite; clean text is stored verbatim."""
    stored, was_redacted = redact_turn("what is the weather in Lisbon?")
    assert stored == "what is the weather in Lisbon?"
    assert was_redacted is False


def test_stored_turn_carries_no_secret() -> None:
    """D-13-C: the store redacts on the way in, not on the way out."""
    store = _store()
    _append(store, "token: sk-abcdef0123456789abcdef")
    conversation = store.metadata("tenant-a", "conv-1")
    assert conversation is not None
    assert "sk-abcdef0123456789abcdef" not in str(conversation)


# ---------------------------------------------------------------------------
# D-13-D: the bounds hold
# ---------------------------------------------------------------------------


def test_turn_count_is_bounded() -> None:
    """D-13-D: the oldest turns are dropped once the cap is reached."""
    store = _store(max_turns_per_conversation=3)
    for index in range(5):
        _append(store, f"turn {index}")
    conversation = store.metadata("tenant-a", "conv-1")
    assert conversation is not None
    assert conversation["turns"] == 3


def test_oversized_turn_is_truncated() -> None:
    """D-13-D: one turn cannot exceed the byte cap."""
    store = _store(max_bytes_per_turn=16)
    _append(store, "x" * 500)
    conversation = store.metadata("tenant-a", "conv-1")
    assert conversation is not None
    assert conversation["bytes"] <= 16


def test_retention_sweep_drops_stale_conversations() -> None:
    """D-13-D: a conversation past the retention window is swept away."""
    store = _store(retention_days=1)
    _append(store, "hello")
    assert store.sweep(now=10**9) == 1
    assert store.list("tenant-a") == []


# ---------------------------------------------------------------------------
# Tenant isolation
# ---------------------------------------------------------------------------


def test_tenants_never_see_each_other() -> None:
    """A conversation id is scoped to its tenant, not global."""
    store = _store()
    _append(store, "tenant a text", tenant_id="tenant-a")
    _append(store, "tenant b text", tenant_id="tenant-b")
    assert store.metadata("tenant-a", "conv-1") is not None
    assert store.metadata("tenant-b", "conv-1") is not None
    assert len(store.list("tenant-a")) == 1
    assert len(store.list("tenant-b")) == 1
    assert store.delete("tenant-a", "conv-1") is True
    assert store.metadata("tenant-b", "conv-1") is not None


# ---------------------------------------------------------------------------
# D-13-E / D-13-F: admin routes expose metadata only, delete is hard
# ---------------------------------------------------------------------------


def test_admin_list_returns_metadata_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """D-13-E: the admin route never returns message text."""
    app = _app(monkeypatch, enabled=True)
    with TestClient(
        app,
        headers={
            "Authorization": f"Bearer {app.state.test_key}",
            CONVERSATION_HEADER: "conv-1",
        },
    ) as client:
        client.post("/v1/chat/completions", json=_body())
        response = client.get(
            "/admin/conversations",
            params={"tenant_id": "project-test"},
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 1
    assert len(payload["items"]) == 1
    assert "hello" not in response.text
    assert "ok" not in response.text


def test_admin_delete_is_hard_and_then_404(monkeypatch: pytest.MonkeyPatch) -> None:
    """D-13-F: delete removes the row, and a follow-up read is a 404."""
    app = _app(monkeypatch, enabled=True)
    with TestClient(
        app,
        headers={
            "Authorization": f"Bearer {app.state.test_key}",
            CONVERSATION_HEADER: "conv-1",
        },
    ) as client:
        client.post("/v1/chat/completions", json=_body())
        deleted = client.delete(
            "/admin/conversations/conv-1",
            params={"tenant_id": "project-test"},
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        )
        assert deleted.status_code == 204
        after = client.get(
            "/admin/conversations/conv-1",
            params={"tenant_id": "project-test"},
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        )
    assert after.status_code == 404


def test_admin_routes_require_the_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The admin surface is not reachable with a tenant key alone."""
    app = _app(monkeypatch, enabled=True)
    with TestClient(
        app, headers={"Authorization": f"Bearer {app.state.test_key}"}
    ) as client:
        response = client.get(
            "/admin/conversations", params={"tenant_id": "project-test"}
        )
    assert response.status_code in {401, 403}


def test_redacted_constant_is_the_documented_marker() -> None:
    """D-13-C: the whole-turn redaction marker is the documented literal."""
    assert REDACTED == "[redacted]"
