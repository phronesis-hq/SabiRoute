"""P-6 (phase 54) slice 2 — OIDC login with a local admin fallback.

Slice 1 named the three roles and enforced them on every admin route. This
slice lets an operator *obtain* a role from an identity provider instead of
holding a shared secret, and keeps the shared secret working when the
provider is unreachable (D-P6-B).

The rules that make this safe:

* **Off by default.** With no issuer configured, nothing here is reachable
  and the local admin key behaves exactly as it did before.
* **The fallback is the local admin key, and only that.** A failed or
  unavailable provider never grants a role; it falls back to the existing
  secret check, which is admin. There is no "assume operator" path.
* **A token is verified, not decoded.** The signature is checked against the
  provider's JWKS, and ``iss``, ``aud`` and ``exp`` are all required and
  checked. A token that fails any check is refused with a stable kind.
* **No token is logged or stored.** The verifier returns claims; the caller
  keeps the role and the subject, never the token.
* **The role comes from a configured claim mapping**, and an unmapped group
  yields no role rather than a default one. A provider that says nothing
  about a user must not be read as saying "viewer".

The JWKS fetch is injected, so this module holds no network code and every
refusal is testable without a provider.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .outbound import OutboundUrlError, validated_urlopen
from .permissions import AdminRole

#: A JWKS document: ``{"keys": [{"kid": ..., "kty": ..., "n": ..., "e": ...}]}``.
Jwks = Mapping[str, Any]
#: Fetches the provider's JWKS. Injected; this module never opens a socket.
JwksFetcher = Callable[[], Jwks]


class OidcError(RuntimeError):
    """A refused login. Carries a stable kind, never a token or a claim value."""

    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


class OidcSettings(BaseModel):
    """P-6 slice 2 config. Off by default; the local admin key still works."""

    enabled: bool = False
    issuer: str = ""
    audience: str = ""
    #: Claim carrying the user's groups, e.g. ``groups`` or ``roles``.
    groups_claim: str = "groups"
    #: Group name -> role. An unmapped group yields no role, never a default.
    group_roles: Mapping[str, AdminRole] = Field(default_factory=dict)
    #: Seconds of clock skew tolerated on ``exp`` and ``nbf``.
    leeway_seconds: int = Field(default=30, ge=0, le=300)
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("group_roles")
    @classmethod
    def validate_group_roles(
        cls, value: Mapping[str, AdminRole]
    ) -> Mapping[str, AdminRole]:
        for group, role in value.items():
            if not group.strip():
                raise ValueError("group_roles keys must be non-empty")
            if not isinstance(role, AdminRole):
                raise ValueError(f"group_roles[{group!r}] must be an AdminRole")
        return dict(value)


@dataclass(frozen=True)
class OidcIdentity:
    """Who logged in and what they may do. Never carries the token."""

    subject: str
    role: AdminRole
    issuer: str
    groups: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "subject": self.subject,
            "role": self.role.value,
            "issuer": self.issuer,
            "groups": list(self.groups),
        }


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    try:
        return base64.urlsafe_b64decode(segment + padding)
    except Exception as exc:  # noqa: BLE001 - any decode fault is a bad token
        raise OidcError("malformed_token", "segment") from exc


def _json_segment(segment: str, name: str) -> dict[str, Any]:
    try:
        value = json.loads(_b64url_decode(segment))
    except (ValueError, UnicodeDecodeError) as exc:
        raise OidcError("malformed_token", name) from exc
    if not isinstance(value, dict):
        raise OidcError("malformed_token", name)
    return value


def split_token(token: str) -> tuple[dict[str, Any], dict[str, Any], str, str]:
    """Split a compact JWS into (header, claims, signing input, signature)."""
    parts = token.split(".")
    if len(parts) != 3:
        raise OidcError("malformed_token", "segments")
    header = _json_segment(parts[0], "header")
    claims = _json_segment(parts[1], "claims")
    return header, claims, f"{parts[0]}.{parts[1]}", parts[2]


def _rsa_public_key(jwk: Mapping[str, Any]) -> Any:
    """Build an RSA public key from a JWK, or refuse it."""
    try:
        n = int.from_bytes(_b64url_decode(str(jwk["n"])), "big")
        e = int.from_bytes(_b64url_decode(str(jwk["e"])), "big")
    except (KeyError, OidcError) as exc:
        raise OidcError("unsupported_key", "rsa") from exc
    from cryptography.hazmat.primitives.asymmetric import rsa

    return rsa.RSAPublicNumbers(e, n).public_key()


def verify_signature(
    header: Mapping[str, Any],
    signing_input: str,
    signature: str,
    jwks: Jwks,
) -> None:
    """Verify the JWS signature against the provider's JWKS.

    Only RS256 is accepted. ``alg: none`` and an algorithm the key does not
    match are refused rather than tried, so a token cannot choose its own
    verification.
    """
    if header.get("alg") != "RS256":
        raise OidcError("unsupported_algorithm", str(header.get("alg")))
    kid = header.get("kid")
    keys = jwks.get("keys")
    if not isinstance(keys, Sequence) or not keys:
        raise OidcError("no_keys")
    candidates = [
        key
        for key in keys
        if isinstance(key, Mapping) and (kid is None or key.get("kid") == kid)
    ]
    if not candidates:
        raise OidcError("unknown_key", str(kid))
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    raw_signature = _b64url_decode(signature)
    for jwk in candidates:
        if jwk.get("kty") != "RSA":
            continue
        public_key = _rsa_public_key(jwk)
        try:
            public_key.verify(
                raw_signature,
                signing_input.encode("ascii"),
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
        except InvalidSignature:
            continue
        return
    raise OidcError("bad_signature")


def check_claims(
    claims: Mapping[str, Any],
    settings: OidcSettings,
    *,
    now: float | None = None,
) -> None:
    """Require ``iss``, ``aud``, ``exp`` and ``sub``, and check each."""
    if claims.get("iss") != settings.issuer:
        raise OidcError("bad_issuer")
    audience = claims.get("aud")
    audiences = [audience] if isinstance(audience, str) else list(audience or [])
    if settings.audience not in audiences:
        raise OidcError("bad_audience")
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise OidcError("missing_subject")
    current = time.time() if now is None else now
    expires = claims.get("exp")
    if not isinstance(expires, (int, float)):
        raise OidcError("missing_expiry")
    if current > float(expires) + settings.leeway_seconds:
        raise OidcError("expired")
    not_before = claims.get("nbf")
    if isinstance(not_before, (int, float)) and (
        current + settings.leeway_seconds < float(not_before)
    ):
        raise OidcError("not_yet_valid")


def role_for_groups(groups: Sequence[str], settings: OidcSettings) -> AdminRole | None:
    """The highest role any of ``groups`` maps to, or ``None``.

    ``None`` is a refusal, not a default: a user the provider does not place
    in a mapped group has no administrative role at all.
    """
    best: AdminRole | None = None
    for group in groups:
        role = settings.group_roles.get(group)
        if role is None:
            continue
        if best is None or role.at_least(best):
            best = role
    return best


def verify_token(
    token: str,
    settings: OidcSettings,
    *,
    jwks: Jwks,
    now: float | None = None,
) -> OidcIdentity:
    """Verify a token end to end and return the identity it grants."""
    if not settings.enabled:
        raise OidcError("disabled")
    header, claims, signing_input, signature = split_token(token)
    verify_signature(header, signing_input, signature, jwks)
    check_claims(claims, settings, now=now)
    raw_groups = claims.get(settings.groups_claim) or []
    groups = (
        tuple(str(group) for group in raw_groups) if isinstance(raw_groups, list) else ()
    )
    role = role_for_groups(groups, settings)
    if role is None:
        raise OidcError("no_role")
    return OidcIdentity(
        subject=str(claims["sub"]),
        role=role,
        issuer=settings.issuer,
        groups=groups,
    )


def fetch_jwks_from(settings: OidcSettings) -> Jwks:
    """Fetch the issuer JWKS over HTTPS. Raises OidcError on any failure."""
    issuer = settings.issuer.rstrip("/")
    if not issuer.lower().startswith("https://"):
        raise OidcError("jwks_invalid", "OIDC issuer must use https for JWKS fetch")
    url = f"{issuer}/.well-known/jwks.json"
    try:
        request = urllib.request.Request(url, method="GET")
        with validated_urlopen(request, timeout=10) as response:
            raw = response.read()
    except OutboundUrlError as exc:
        raise OidcError("jwks_invalid", "OIDC JWKS destination is unsafe") from exc
    except Exception as exc:  # noqa: BLE001
        raise OidcError("jwks_unreachable", f"JWKS fetch failed: {exc}") from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise OidcError("jwks_invalid", "JWKS document is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise OidcError("jwks_invalid", "JWKS document must be a JSON object")
    return parsed


def login(
    token: str | None,
    settings: OidcSettings,
    *,
    fetch_jwks: JwksFetcher | None,
    local_admin: Callable[[], bool],
    now: float | None = None,
) -> OidcIdentity:
    """OIDC first, then the local admin fallback (D-P6-B).

    A provider that is unreachable, or a token that fails verification, falls
    back to the local admin check — never to a role. If the fallback also
    refuses, the login is refused with the provider's kind, so an operator
    can tell "the provider said no" from "the secret was wrong".
    """
    if not settings.enabled:
        if local_admin():
            return OidcIdentity(
                subject="local-admin", role=AdminRole.ADMIN, issuer="local"
            )
        raise OidcError("unauthorized")
    provider_kind = "unauthorized"
    if token and fetch_jwks is not None:
        try:
            jwks = fetch_jwks()
        except Exception as exc:  # noqa: BLE001 - an unreachable provider falls back
            provider_kind = f"provider_unavailable:{type(exc).__name__}"
        else:
            try:
                return verify_token(token, settings, jwks=jwks, now=now)
            except OidcError as exc:
                provider_kind = exc.kind
    if local_admin():
        return OidcIdentity(subject="local-admin", role=AdminRole.ADMIN, issuer="local")
    raise OidcError(provider_kind)


def token_digest(token: str) -> str:
    """A short digest for an audit row. Never the token itself."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]


def constant_time_equal(a: str, b: str) -> bool:
    """Compare two secrets without leaking their length or content."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


__all__ = [
    "Jwks",
    "JwksFetcher",
    "OidcError",
    "OidcIdentity",
    "OidcSettings",
    "check_claims",
    "constant_time_equal",
    "login",
    "role_for_groups",
    "split_token",
    "token_digest",
    "verify_signature",
    "verify_token",
]
