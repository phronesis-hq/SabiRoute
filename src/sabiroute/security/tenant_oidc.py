"""S1 (WP-02, Phase 58) — optional tenant OIDC verifier (P-S1-02).

Accepted scope: ``docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md`` §5.8. Off by
default (``TenantOidcSettings.enabled`` is false). No HTTP routes are added in
S1; this module only verifies a token against a tenant-scoped settings object
and maps a verified identity to an email claimed by an **existing active
member**. It never returns an operator ``AdminRole`` and never reuses the
operator ``OidcSettings``. Callers: ``config/models.py`` (settings field) and
the S1 tests; it reads/writes no schema.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TenantOidcSettings(BaseModel):
    """Tenant member OIDC. Off by default; the client secret is env-only."""

    enabled: bool = False
    issuer: str = ""
    audience: str = ""
    client_id: str = ""
    client_secret: str = Field(default="", repr=False)
    email_claim: str = "email"
    leeway_seconds: int = Field(default=30, ge=0, le=300)
    model_config = ConfigDict(extra="forbid", frozen=True)

    @model_validator(mode="after")
    def _required_when_enabled(self) -> TenantOidcSettings:
        if self.enabled and not (self.issuer and self.audience and self.client_id):
            raise ValueError(
                "tenant_oidc: issuer, audience and client_id are required when enabled"
            )
        return self


class TenantOidcError(RuntimeError):
    """A refused tenant OIDC login. Carries a stable kind, never a claim value."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


@dataclass(frozen=True, slots=True)
class TenantOidcIdentity:
    subject: str
    email: str | None
    issuer: str


def tenant_oidc_enabled(settings: Any) -> bool:
    return bool(getattr(settings, "enabled", False))


def _b64url(segment: str) -> bytes:
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def _rsa_public_key(jwk: Mapping[str, Any]) -> tuple[int, int]:
    n = int.from_bytes(_b64url(str(jwk["n"])), "big")
    e = int.from_bytes(_b64url(str(jwk["e"])), "big")
    return (n, e)


def _verify_rs256(signing_input: bytes, signature: bytes, jwk: Mapping[str, Any]) -> bool:
    """RS256 verify with stdlib only (no third-party crypto dependency)."""
    n, e = _rsa_public_key(jwk)
    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    m = pow(s, e, n)
    em = m.to_bytes(k, "big")
    digest = hashlib.sha256(signing_input).digest()
    prefix = bytes.fromhex("3031300d060960864801650304020105000420")
    expected = (
        b"\x00\x01" + b"\xff" * (k - len(prefix) - len(digest) - 3) + b"\x00" + prefix + digest
    )
    return hmac.compare_digest(em, expected)


def verify_tenant_token(
    token: str,
    settings: TenantOidcSettings,
    *,
    jwks: Mapping[str, Any],
    now: float | None = None,
) -> TenantOidcIdentity:
    """Verify signature, ``iss``, ``aud``, ``exp`` and ``sub``; map to an email."""
    if not settings.enabled:
        raise TenantOidcError("disabled")
    parts = token.split(".")
    if len(parts) != 3:
        raise TenantOidcError("malformed_token")
    header = json.loads(_b64url(parts[0]))
    claims = json.loads(_b64url(parts[1]))
    signature = _b64url(parts[2])
    signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
    if header.get("alg") != "RS256":
        raise TenantOidcError("unsupported_alg")
    keys = jwks.get("keys") if isinstance(jwks, Mapping) else None
    if not isinstance(keys, list) or not keys:
        raise TenantOidcError("jwks_unavailable")
    key = next((k for k in keys if k.get("kid") == header.get("kid")), None)
    if key is None:
        key = next((k for k in keys if k.get("kty") == "RSA"), None)
    if key is None or not _verify_rs256(signing_input, signature, key):
        raise TenantOidcError("bad_signature")
    if claims.get("iss") != settings.issuer:
        raise TenantOidcError("bad_issuer")
    aud = claims.get("aud")
    aud_ok = (
        (aud == settings.audience)
        if isinstance(aud, str)
        else (isinstance(aud, list) and settings.audience in aud)
    )
    if not aud_ok:
        raise TenantOidcError("bad_audience")
    exp = claims.get("exp")
    current = time.time() if now is None else now
    if not isinstance(exp, (int, float)) or float(exp) + settings.leeway_seconds < current:
        raise TenantOidcError("expired")
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        raise TenantOidcError("missing_subject")
    email_claim = claims.get(settings.email_claim)
    email = email_claim if isinstance(email_claim, str) and "@" in email_claim else None
    if email is None and "@" in subject:
        email = subject
    return TenantOidcIdentity(
        subject=subject, email=email.lower() if email else None, issuer=settings.issuer
    )
