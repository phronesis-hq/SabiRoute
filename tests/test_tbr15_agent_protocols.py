"""TBR-15 — A2A (inbound) and ACP (outbound) agent protocols.

Covers the spec's acceptance list: both off by default, the calling key's
allowlist still binding on A2A, an unconfigured ACP peer unreachable, a
bounded task store, and a public peer refused at startup.
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient

from sabiroute.agent_protocols.a2a import (
    STATE_COMPLETED,
    STATE_FAILED,
    STATE_SUBMITTED,
    A2ASettings,
    A2ATask,
    TaskStore,
    agent_card,
)
from sabiroute.agent_protocols.acp import (
    AcpClient,
    AcpPeer,
    AcpSettings,
    InsecurePeerError,
    UnknownPeerError,
    validate_peers,
)
from sabiroute.config.models import AgentProtocolsSettings, DeferredFeaturesSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.keys import issue_api_key

ADMIN_KEY = "test-admin-agent-protocols-secret"


def _config(*, a2a: bool = False, acp: bool = False, peers: Any = None) -> Any:
    config = make_config()
    return config.model_copy(
        update={
            "deferred_features": DeferredFeaturesSettings(admin_extensions=True),
            "agent_protocols": AgentProtocolsSettings(
                a2a=A2ASettings(enabled=a2a),
                acp=AcpSettings(enabled=acp, peers=peers or []),
            )
        }
    )


def _state(*, a2a: bool = False, acp: bool = False, peers: Any = None) -> Any:
    return build_gateway_state(
        config=_config(a2a=a2a, acp=acp, peers=peers),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )


# ---------------------------------------------------------------------------
# A2A
# ---------------------------------------------------------------------------


def test_a2a_registers_no_route_when_disabled() -> None:
    """D-15-A: off means absent, not disabled."""
    state = _state(a2a=False)
    provision_test_key(state)
    app = create_app(state=state)
    with TestClient(app) as client:
        assert client.get("/.well-known/agent.json").status_code == 404


def test_a2a_agent_card_lists_registry_models() -> None:
    """D-15-D: the card cannot claim a model the gateway cannot route."""
    state = _state(a2a=True)
    card = agent_card(state)
    assert card["name"] == "sabiroute"
    assert card["skills"][0]["models"] == sorted(d.name for d in state.registry)


def test_a2a_serves_the_card_when_enabled() -> None:
    state = _state(a2a=True)
    provision_test_key(state)
    app = create_app(state=state)
    with TestClient(app) as client:
        response = client.get("/.well-known/agent.json")
    assert response.status_code == 200
    assert response.json()["name"] == "sabiroute"


def test_a2a_rejects_a_model_outside_the_key_allowlist() -> None:
    """D-15-B: A2A is a second door, not a way around the allowlist."""
    state = _state(a2a=True)
    _record, key = issue_api_key(
        state.key_store,
        project_id="project-test",
        name="a2a-restricted",
        allowed_models=("only-this-model",),
    )
    app = create_app(state=state)
    with TestClient(app) as client:
        response = client.post(
            "/a2a/tasks",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": "some-other-model", "input": {}},
        )
    assert response.status_code == 403
    assert response.json()["detail"]["error"]["type"] == "model_not_allowed"


def test_a2a_accepts_a_model_inside_the_allowlist() -> None:
    state = _state(a2a=True)
    _record, key = issue_api_key(
        state.key_store,
        project_id="project-test",
        name="a2a-allowed",
        allowed_models=("only-this-model",),
    )
    app = create_app(state=state)
    with TestClient(app) as client:
        response = client.post(
            "/a2a/tasks",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": "only-this-model", "input": {}},
        )
    assert response.status_code == 200
    body = response.json()
    # D-15-B is about the allowlist, not the outcome: the task is accepted
    # (200, an id) rather than refused with 403. It then settles — here to
    # ``failed``, because ``only-this-model`` is in the key's allowlist but
    # not in the registry, so routing cannot serve it. What must never happen
    # is a task parked in ``submitted``/``working``.
    assert body["id"]
    assert body["state"] in (STATE_COMPLETED, STATE_FAILED)


def test_task_store_evicts_the_oldest_at_the_cap() -> None:
    """D-15-C: the 257th task evicts the oldest."""
    store = TaskStore(max_tasks=2, ttl_seconds=3600.0)
    for i in range(3):
        store.put(
            A2ATask(
                id=f"t{i}",
                state=STATE_SUBMITTED,
                model="m",
                created_at=time.monotonic(),
                owner_key_id="owner",
            )
        )
    assert store.status()["tasks"] == 2
    assert store.status()["evictions"] == 1
    assert store.get("t0", owner_key_id="owner") is None


def test_task_store_expires_past_ttl() -> None:
    store = TaskStore(max_tasks=10, ttl_seconds=0.01)
    store.put(
        A2ATask(
            id="t1",
            state=STATE_SUBMITTED,
            model="m",
            created_at=time.monotonic(),
            owner_key_id="owner",
        )
    )
    time.sleep(0.02)
    assert store.get("t1", owner_key_id="owner") is None
    assert store.status()["expirations"] == 1


# ---------------------------------------------------------------------------
# ACP
# ---------------------------------------------------------------------------


def test_acp_unknown_peer_is_unreachable() -> None:
    """D-15-E: a request may name a peer; it may never introduce one."""
    client = AcpClient(AcpSettings(enabled=True, peers=[]))
    with pytest.raises(UnknownPeerError):
        client.resolve("not-configured")


def test_acp_configured_peer_resolves() -> None:
    client = AcpClient(
        AcpSettings(
            enabled=True,
            peers=[AcpPeer(name="local", base_url="http://127.0.0.1:9000")],
        )
    )
    assert client.resolve("local").base_url == "http://127.0.0.1:9000"


def test_acp_status_carries_names_not_urls() -> None:
    client = AcpClient(
        AcpSettings(
            enabled=True,
            peers=[AcpPeer(name="local", base_url="http://127.0.0.1:9000")],
        )
    )
    status = client.status()
    assert status["peers"] == ["local"]
    assert "127.0.0.1" not in repr(status)


def test_acp_refuses_a_public_peer_at_startup() -> None:
    """D-15-F: the listener's rule, applied to where we dial out."""
    settings = AcpSettings(
        enabled=True,
        peers=[AcpPeer(name="public", base_url="https://example.com")],
    )
    with pytest.raises(InsecurePeerError):
        validate_peers(settings)


def test_acp_accepts_loopback_and_tailnet_peers() -> None:
    validate_peers(
        AcpSettings(
            enabled=True,
            peers=[
                AcpPeer(name="loop", base_url="http://127.0.0.1:9000"),
                AcpPeer(name="tail", base_url="http://100.64.0.5:9000"),
            ],
        )
    )


def test_gateway_builds_no_acp_client_when_disabled() -> None:
    assert _state(acp=False).acp_client is None


def test_gateway_builds_acp_client_when_enabled() -> None:
    state = _state(
        acp=True, peers=[AcpPeer(name="local", base_url="http://127.0.0.1:9000")]
    )
    assert state.acp_client is not None
    assert state.acp_client.status()["peers"] == ["local"]


def test_gateway_refuses_a_public_peer() -> None:
    with pytest.raises(InsecurePeerError):
        _state(
            acp=True, peers=[AcpPeer(name="public", base_url="https://example.com")]
        )


# ---------------------------------------------------------------------------
# Admin surface
# ---------------------------------------------------------------------------


def test_admin_reports_both_protocols_off_as_null(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state = _state()
    provision_test_key(state)
    app = create_app(state=state)
    with TestClient(app) as client:
        body = client.get(
            "/admin/agent-protocols",
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        ).json()
    assert body["a2a"] is None
    assert body["acp"] is None
