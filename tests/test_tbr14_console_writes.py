"""TBR-14 — the console's write half.

The console changes *who types the request*, not *what the server can do*:
every route here already existed and was already admin-key authenticated.
These tests hold the five controls that bound the change.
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

from sabiroute.config.models import ConsoleSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.key_audit import (
    ACTOR_API,
    ACTOR_CONSOLE,
    CONSOLE_HEADER,
    KeyAuditLog,
    UnknownConsoleHeader,
    resolve_actor,
)

ADMIN_KEY = "test-admin-console-writes-secret"


def _state(*, writes: bool = False) -> Any:
    config = with_deferred_features(
        make_config().model_copy(
            update={"console": ConsoleSettings(writes_enabled=writes)}
        ),
        admin_extensions=True,
    )
    return build_gateway_state(
        config=config,
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )


def _client(state: Any) -> TestClient:
    provision_test_key(state)
    return TestClient(create_app(state=state))


def _admin() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


def _console() -> dict[str, str]:
    return {**_admin(), CONSOLE_HEADER: "1"}


@pytest.fixture(autouse=True)
def _admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)


# ---------------------------------------------------------------------------
# D-14-B: the flag
# ---------------------------------------------------------------------------


def test_console_status_reports_the_flag_off_by_default() -> None:
    with _client(_state()) as client:
        body = client.get("/admin/console", headers=_admin()).json()
    assert body["writes_enabled"] is False
    assert body["playground_enabled"] is False


def test_console_status_reports_the_flag_on() -> None:
    with _client(_state(writes=True)) as client:
        body = client.get("/admin/console", headers=_admin()).json()
    assert body["writes_enabled"] is True


def test_console_status_needs_an_admin_key() -> None:
    with _client(_state()) as client:
        assert client.get("/admin/console").status_code == 401


def test_console_actor_write_is_refused_when_the_flag_is_off() -> None:
    """D-14-B: off means the write is refused, not merely unrendered."""
    with _client(_state(writes=False)) as client:
        response = client.post(
            "/admin/api-keys",
            headers=_console(),
            json={"project_id": "p", "name": "n"},
        )
    assert response.status_code == 403
    assert response.json()["detail"]["error"]["type"] == "console_writes_disabled"


def test_console_actor_write_is_accepted_when_the_flag_is_on() -> None:
    with _client(_state(writes=True)) as client:
        response = client.post(
            "/admin/api-keys",
            headers=_console(),
            json={"project_id": "p", "name": "n"},
        )
    assert response.status_code == 201


def test_a_plain_api_write_still_works_with_the_flag_off() -> None:
    """The flag gates the console actor, not the routes themselves."""
    with _client(_state(writes=False)) as client:
        response = client.post(
            "/admin/api-keys",
            headers=_admin(),
            json={"project_id": "p", "name": "n"},
        )
    assert response.status_code == 201


# ---------------------------------------------------------------------------
# D-14-A: auth on every write route
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "/admin/api-keys", {"project_id": "p", "name": "n"}),
        ("post", "/admin/api-keys/{id}/rotate", None),
        ("post", "/admin/api-keys/{id}/revoke", None),
    ],
)
def test_write_routes_refuse_a_request_with_no_admin_key(
    method: str, path: str, body: Any
) -> None:
    with _client(_state(writes=True)) as client:
        response = getattr(client, method)(path.format(id="k1"), json=body)
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# D-14-D: the secret is shown once
# ---------------------------------------------------------------------------


def test_created_secret_is_absent_from_every_later_response() -> None:
    with _client(_state(writes=True)) as client:
        created = client.post(
            "/admin/api-keys",
            headers=_console(),
            json={"project_id": "p", "name": "once"},
        ).json()
        secret = created["api_key"]
        assert secret
        listing = client.get("/admin/api-keys", headers=_admin())
    assert secret not in listing.text
    assert "secret" not in listing.text


def test_rotated_secret_is_absent_from_every_later_response() -> None:
    with _client(_state(writes=True)) as client:
        created = client.post(
            "/admin/api-keys",
            headers=_console(),
            json={"project_id": "p", "name": "rot"},
        ).json()
        rotated = client.post(
            f"/admin/api-keys/{created['id']}/rotate", headers=_console()
        ).json()
        listing = client.get("/admin/api-keys", headers=_admin())
    assert rotated["api_key"] not in listing.text


# ---------------------------------------------------------------------------
# D-14-E: the audit row
# ---------------------------------------------------------------------------


def test_console_create_emits_one_audit_row() -> None:
    state = _state(writes=True)
    with _client(state) as client:
        created = client.post(
            "/admin/api-keys",
            headers=_console(),
            json={"project_id": "p", "name": "audited"},
        ).json()
    rows = state.key_audit.rows()
    assert len(rows) == 1
    assert rows[0].actor == ACTOR_CONSOLE
    assert rows[0].route == "POST /admin/api-keys"
    assert rows[0].key_id == created["id"]
    assert rows[0].result == "created"


def test_console_revoke_emits_one_audit_row() -> None:
    state = _state(writes=True)
    with _client(state) as client:
        created = client.post(
            "/admin/api-keys",
            headers=_console(),
            json={"project_id": "p", "name": "gone"},
        ).json()
        client.post(f"/admin/api-keys/{created['id']}/revoke", headers=_console())
    rows = state.key_audit.rows()
    assert [r.result for r in rows] == ["created", "revoked"]
    assert all(r.actor == ACTOR_CONSOLE for r in rows)


def test_audit_row_carries_no_secret_material() -> None:
    state = _state(writes=True)
    with _client(state) as client:
        created = client.post(
            "/admin/api-keys",
            headers=_console(),
            json={"project_id": "p", "name": "quiet"},
        ).json()
    rendered = repr(state.key_audit.rows())
    assert created["api_key"] not in rendered


def test_api_actor_is_recorded_as_api() -> None:
    state = _state(writes=False)
    with _client(state) as client:
        client.post(
            "/admin/api-keys",
            headers=_admin(),
            json={"project_id": "p", "name": "plain"},
        )
    assert state.key_audit.rows()[0].actor == ACTOR_API


# ---------------------------------------------------------------------------
# Actor resolution
# ---------------------------------------------------------------------------


class _Req:
    def __init__(self, headers: dict[str, str]) -> None:
        self.headers = headers


def test_no_header_is_the_api_actor() -> None:
    assert resolve_actor(_Req({}), writes_enabled=False) == ACTOR_API


def test_console_header_is_the_console_actor_when_enabled() -> None:
    assert (
        resolve_actor(_Req({CONSOLE_HEADER: "1"}), writes_enabled=True)
        == ACTOR_CONSOLE
    )


def test_console_header_is_refused_when_disabled() -> None:
    with pytest.raises(UnknownConsoleHeader):
        resolve_actor(_Req({CONSOLE_HEADER: "1"}), writes_enabled=False)


@pytest.mark.parametrize("value", ["0", "true", "yes", "", "CONSOLE"])
def test_an_unknown_header_value_is_rejected_not_coerced(value: str) -> None:
    with pytest.raises(UnknownConsoleHeader):
        resolve_actor(_Req({CONSOLE_HEADER: value}), writes_enabled=True)


def test_an_unknown_actor_is_never_recorded() -> None:
    log = KeyAuditLog()
    assert log.record(actor="root", route="r", key_id=None, result="x") is None
    assert log.rows() == ()
