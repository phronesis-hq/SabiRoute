"""Phase 54 acceptance: RBAC / OIDC / audit wired into the live app.

Covers the production wiring (not just the libraries):
- role enforcement on a real admin route (viewer key refused a write)
- OIDC bearer accepted on an admin route when enabled, rejected when off
- audit trail records an admin write when enabled via config
- off-by-default: no audit middleware, OIDC disabled, behaviour unchanged
"""

from __future__ import annotations

import json
import time
from typing import Any

from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, with_deferred_features
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.audit import AuditConfig
from sabiroute.security.oidc import OidcSettings
from sabiroute.security.permissions import AdminRole

_ISSUER = "https://idp.example.test"
_AUDIENCE = "sabiroute-admin"
_KID = "test-key-1"


def _b64url(data: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _key_and_jwks() -> tuple[rsa.RSAPrivateKey, dict[str, Any]]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    numbers = key.public_key().public_numbers()
    jwks = {
        "keys": [
            {
                "kty": "RSA",
                "kid": _KID,
                "use": "sig",
                "alg": "RS256",
                "n": _b64url(numbers.n.to_bytes((numbers.n.bit_length() + 7) // 8, "big")),
                "e": _b64url(numbers.e.to_bytes(3, "big")),
            }
        ]
    }
    return key, jwks


_ADMIN_ENV = "SABIROUTE_ADMIN_KEY"


def _set_admin_key(monkeypatch: Any) -> None:
    monkeypatch.setenv(_ADMIN_ENV, "test-primary-admin-key")
    monkeypatch.delenv("SABIROUTE_ADMIN_VIEWER_KEY", raising=False)
    monkeypatch.delenv("SABIROUTE_ADMIN_OPERATOR_KEY", raising=False)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)


def _oidc_token(key: rsa.RSAPrivateKey, *, group: str) -> str:
    now = int(time.time())
    body = {
        "iss": _ISSUER,
        "aud": _AUDIENCE,
        "sub": "user-1",
        "exp": now + 300,
        "groups": [group],
    }
    head = {"alg": "RS256", "kid": _KID, "typ": "JWT"}
    signing_input = (
        f"{_b64url(json.dumps(head).encode())}.{_b64url(json.dumps(body).encode())}"
    )
    signature = key.sign(
        signing_input.encode("ascii"), padding.PKCS1v15(), hashes.SHA256()
    )
    return f"{signing_input}.{_b64url(signature)}"


def _oidc_settings() -> OidcSettings:
    return OidcSettings(
        enabled=True,
        issuer=_ISSUER,
        audience=_AUDIENCE,
        group_roles={
            "sabiroute-viewers": AdminRole.VIEWER,
            "sabiroute-operators": AdminRole.OPERATOR,
            "sabiroute-admins": AdminRole.ADMIN,
        },
    )


def _state(**config_overrides: Any) -> Any:
    cfg = with_deferred_features(make_config(), admin_extensions=True)
    if config_overrides:
        cfg = cfg.model_copy(update=config_overrides)
    return build_gateway_state(
        config=cfg, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )


def test_viewer_key_refused_admin_write(monkeypatch: Any) -> None:
    _set_admin_key(monkeypatch)
    monkeypatch.setenv("SABIROUTE_ADMIN_VIEWER_KEY", "test-viewer-key")
    state = _state()
    app = create_app(state=state)
    with TestClient(app, raise_server_exceptions=False) as client:
        # A read is fine for a viewer...
        read_resp = client.get(
            "/admin/api-keys", headers={"Authorization": "Bearer test-viewer-key"}
        )
        assert read_resp.status_code in (200, 404, 405), read_resp.text
        # ...but a write is refused (403 from the role check).
        write_resp = client.post(
            "/admin/api-keys",
            json={"name": "x"},
            headers={"Authorization": "Bearer test-viewer-key"},
        )
        assert write_resp.status_code == 403, write_resp.text


def test_oidc_bearer_accepted_when_enabled(monkeypatch: Any) -> None:
    _set_admin_key(monkeypatch)
    key, jwks = _key_and_jwks()
    state = _state(oidc=_oidc_settings())
    app = create_app(state=state)
    app.state.oidc_jwks_fetcher = lambda: jwks
    token = _oidc_token(key, group="sabiroute-operators")
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.get(
            "/admin/api-keys", headers={"Authorization": f"Bearer {token}"}
        )
        assert resp.status_code != 401, resp.text
        assert resp.status_code != 403, resp.text


def test_oidc_bearer_rejected_when_disabled(monkeypatch: Any) -> None:
    _set_admin_key(monkeypatch)
    key, jwks = _key_and_jwks()
    state = _state()  # oidc off by default
    app = create_app(state=state)
    app.state.oidc_jwks_fetcher = lambda: jwks
    token = _oidc_token(key, group="sabiroute-admins")
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.get(
            "/admin/api-keys", headers={"Authorization": f"Bearer {token}"}
        )
        assert resp.status_code == 401, resp.text


def test_oidc_viewer_refused_write(monkeypatch: Any) -> None:
    _set_admin_key(monkeypatch)
    key, jwks = _key_and_jwks()
    state = _state(oidc=_oidc_settings())
    app = create_app(state=state)
    app.state.oidc_jwks_fetcher = lambda: jwks
    token = _oidc_token(key, group="sabiroute-viewers")
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.post(
            "/admin/api-keys",
            json={"name": "x"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 403, resp.text


def test_audit_records_admin_write_when_config_enabled(monkeypatch: Any) -> None:
    _set_admin_key(monkeypatch)
    state = _state(audit=AuditConfig(enabled=True))
    app = create_app(state=state)
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.delete(
            "/admin/cache",
            headers={"Authorization": "Bearer test-primary-admin-key"},
        )
        assert resp.status_code in (200, 503), resp.text
        trail = getattr(app.state, "audit_trail", None)
        assert trail is not None, "config audit.enabled must mount the middleware"
        entries = list(getattr(trail, "_entries", []) or [])
        assert any(getattr(e, "target", "") == "/admin/cache" for e in entries), entries


def test_audit_off_by_default(monkeypatch: Any) -> None:
    _set_admin_key(monkeypatch)
    state = _state()
    app = create_app(state=state)
    assert getattr(app.state, "audit_trail", None) is None


def test_oidc_off_by_default_in_config() -> None:
    cfg = make_config()
    assert cfg.oidc.enabled is False
    assert cfg.audit.enabled is False
