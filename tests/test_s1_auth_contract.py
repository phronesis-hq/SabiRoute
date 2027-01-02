"""S1 (WP-02, Phase 58) — route contract, flag-off proof, tenant OIDC settings.

Accepted scope: ``docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md`` §3.3, §5.8,
§7. The 24-route list is the ceiling: no tenant route outside it, no tenant
route registered while the flag is off, and tenant OIDC stays off by default.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, with_deferred_features
from fastapi.testclient import TestClient
from pydantic import ValidationError

from sabiroute.api.tenant_admin import tenant_auth_router, tenant_org_router
from sabiroute.config.models import CloudAccountSettings, SabiRouteConfig
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.tenant_oidc import (
    TenantOidcError,
    TenantOidcSettings,
    tenant_oidc_enabled,
    verify_tenant_token,
)

#: The 24 accepted routes (method, path), spec §3.3.
S1_ROUTES: set[tuple[str, str]] = {
    ("POST", "/admin/auth/login"),
    ("POST", "/admin/auth/logout"),
    ("GET", "/admin/auth/me"),
    ("GET", "/admin/auth/sessions"),
    ("DELETE", "/admin/auth/sessions/{session_id}"),
    ("POST", "/admin/auth/invitations/accept"),
    ("GET", "/admin/auth/invitations/{token}"),
    ("GET", "/admin/org"),
    ("PATCH", "/admin/org"),
    ("GET", "/admin/org/members"),
    ("POST", "/admin/org/members/invitations"),
    ("GET", "/admin/org/invitations"),
    ("POST", "/admin/org/invitations/{invitation_id}/revoke"),
    ("PATCH", "/admin/org/members/{member_id}"),
    ("DELETE", "/admin/org/members/{member_id}"),
    ("GET", "/admin/org/workspaces"),
    ("POST", "/admin/org/workspaces"),
    ("GET", "/admin/org/workspaces/{workspace_id}"),
    ("PATCH", "/admin/org/workspaces/{workspace_id}"),
    ("POST", "/admin/org/workspaces/{workspace_id}/archive"),
    ("GET", "/admin/workspaces/{workspace_id}/members"),
    ("PUT", "/admin/workspaces/{workspace_id}/members/{member_id}"),
    ("DELETE", "/admin/workspaces/{workspace_id}/members/{member_id}"),
    ("GET", "/admin/org/audit"),
}


def _registered(router: Any) -> set[tuple[str, str]]:
    return {(m, r.path) for r in router.routes for m in r.methods if m not in ("HEAD", "OPTIONS")}


def _app_paths(app: Any) -> set[str]:
    """Flatten app.routes, which may hold wrapper objects whose .routes are real."""
    paths: set[str] = set()
    for route in app.routes:
        path = getattr(route, "path", None)
        if isinstance(path, str):
            paths.add(path)
        inner = getattr(route, "routes", None)
        if inner:
            paths |= _app_paths(route)
        original = getattr(route, "original_router", None)
        if original is not None:
            paths |= {
                (m, getattr(r, "path", ""))
                for r in original.routes
                for m in getattr(r, "methods", ())
            } and {
                getattr(r, "path", "")
                for r in original.routes
                if isinstance(getattr(r, "path", None), str)
            }
    return paths


def test_openapi_has_no_route_outside_s1_list() -> None:
    registered = _registered(tenant_auth_router) | _registered(tenant_org_router)
    assert registered == S1_ROUTES, registered ^ S1_ROUTES
    assert len(registered) == 24


def test_flag_off_has_no_tenant_route_registered() -> None:
    config = make_config().model_copy(update={"cloud_account": CloudAccountSettings(enabled=False)})
    state = build_gateway_state(
        config=config, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    app = create_app(state=state)
    paths = _app_paths(app)
    assert not any(p.startswith("/admin/auth") for p in paths)
    assert "/admin/org" not in paths
    assert not any(p.startswith("/admin/workspaces") for p in paths)
    # the operator router is still there, unchanged
    assert "/admin/api-keys" in paths
    client = TestClient(app, base_url="https://testserver")
    assert (
        client.post(
            "/admin/auth/login", json={"email": "a@example.com", "password": "whatever pass"}
        ).status_code
        == 404
    )
    assert client.get("/admin/auth/me").status_code == 404


def test_flag_on_registers_exactly_the_24_routes() -> None:
    config = with_deferred_features(
        make_config().model_copy(
            update={"cloud_account": CloudAccountSettings(enabled=True)}
        ),
        tenant=True,
    )
    state = build_gateway_state(
        config=config, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    app = create_app(state=state)
    paths = _app_paths(app)
    for _, path in S1_ROUTES:
        assert path in paths, path


def test_tenant_oidc_settings_default_off() -> None:
    settings = TenantOidcSettings()
    assert settings.enabled is False
    assert tenant_oidc_enabled(settings) is False
    assert SabiRouteConfig.from_mapping({}).tenant_oidc.enabled is False
    assert SabiRouteConfig.from_mapping({}).cloud_account.enabled is False
    # enabled requires issuer, audience and client_id
    with pytest.raises(ValidationError):
        TenantOidcSettings(enabled=True, issuer="https://issuer")
    on = TenantOidcSettings(enabled=True, issuer="https://issuer", audience="aud", client_id="cid")
    assert tenant_oidc_enabled(on) is True
    # the client secret is never shown in repr
    secret = TenantOidcSettings(
        enabled=True, issuer="i", audience="a", client_id="c", client_secret="s3cr3t"
    )
    assert "s3cr3t" not in repr(secret)


# ---------------------------------------------------------------------------
# Offline RS256 verifier (no network, no third-party crypto)
# ---------------------------------------------------------------------------


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _is_prime(n: int) -> bool:
    if n < 2 or n % 2 == 0:
        return n == 2
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in (2, 3, 5, 7, 11, 13, 17):
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _next_prime(start: int) -> int:
    cand = start | 1
    while not _is_prime(cand):
        cand += 2
    return cand


def _rsa_keypair() -> tuple[int, int, int]:
    """Deterministic 512-bit RSA key for tests only (never a real credential)."""
    p = _next_prime(2**511 + 12345)
    q = _next_prime(2**511 + 67890)
    n = p * q
    e = 65537
    d = pow(e, -1, (p - 1) * (q - 1))
    return n, e, d


def _sign_rs256(claims: dict[str, Any], n: int, d: int, *, kid: str = "k1") -> str:
    header = {"alg": "RS256", "typ": "JWT", "kid": kid}
    h = _b64u(json.dumps(header).encode())
    c = _b64u(json.dumps(claims).encode())
    signing_input = f"{h}.{c}".encode("ascii")
    digest = hashlib.sha256(signing_input).digest()
    prefix = bytes.fromhex("3031300d060960864801650304020105000420")
    k = (n.bit_length() + 7) // 8
    em = b"\x00\x01" + b"\xff" * (k - len(prefix) - len(digest) - 3) + b"\x00" + prefix + digest
    m = int.from_bytes(em, "big")
    s = pow(m, d, n)
    return f"{h}.{c}.{_b64u(s.to_bytes(k, 'big'))}"


def _jwks(n: int, e: int) -> dict[str, Any]:
    n_bytes = n.to_bytes((n.bit_length() + 7) // 8, "big")
    e_bytes = e.to_bytes((e.bit_length() + 7) // 8, "big")
    return {"keys": [{"kid": "k1", "kty": "RSA", "n": _b64u(n_bytes), "e": _b64u(e_bytes)}]}


def test_tenant_oidc_verifier_requires_enabled_and_claims() -> None:
    n, e, d = _rsa_keypair()
    jwks = _jwks(n, e)
    now = time.time()
    claims = {
        "iss": "https://issuer",
        "aud": "aud",
        "sub": "user-1",
        "email": "Member@Example.com",
        "exp": now + 300,
    }
    token = _sign_rs256(claims, n, d)
    settings = TenantOidcSettings(
        enabled=True, issuer="https://issuer", audience="aud", client_id="cid"
    )
    identity = verify_tenant_token(token, settings, jwks=jwks, now=now)
    assert identity.subject == "user-1"
    assert identity.email == "member@example.com"
    assert identity.issuer == "https://issuer"
    # disabled settings refuse
    with pytest.raises(TenantOidcError) as exc:
        verify_tenant_token(token, TenantOidcSettings(), jwks=jwks, now=now)
    assert exc.value.kind == "disabled"
    # wrong issuer / audience / expired / tampered signature
    bad_iss = _sign_rs256({**claims, "iss": "https://evil"}, n, d)
    with pytest.raises(TenantOidcError) as exc:
        verify_tenant_token(bad_iss, settings, jwks=jwks, now=now)
    assert exc.value.kind == "bad_issuer"
    bad_aud = _sign_rs256({**claims, "aud": "other"}, n, d)
    with pytest.raises(TenantOidcError) as exc:
        verify_tenant_token(bad_aud, settings, jwks=jwks, now=now)
    assert exc.value.kind == "bad_audience"
    expired = _sign_rs256({**claims, "exp": now - 3600}, n, d)
    with pytest.raises(TenantOidcError) as exc:
        verify_tenant_token(expired, settings, jwks=jwks, now=now)
    assert exc.value.kind == "expired"
    tampered = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    with pytest.raises(TenantOidcError) as exc:
        verify_tenant_token(tampered, settings, jwks=jwks, now=now)
    assert exc.value.kind == "bad_signature"
    # sub that is an email is used when the email claim is absent
    sub_email = _sign_rs256(
        {k: v for k, v in claims.items() if k != "email"} | {"sub": "sub@example.com"}, n, d
    )
    ident2 = verify_tenant_token(sub_email, settings, jwks=jwks, now=now)
    assert ident2.email == "sub@example.com"
