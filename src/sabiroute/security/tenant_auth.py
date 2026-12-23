"""S1 (WP-02, Phase 58) — credential primitives for tenant members.

Accepted scope: ``docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md`` §4–§5 (P-S1-05
scrypt, P-S1-06 password bounds). Pure functions only: no database access, no
logging, no request objects. Nothing here returns or prints a secret; every
``repr`` is defined so token material never reaches a traceback or a log line.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from typing import Final

#: P-S1-05: stdlib scrypt, no new dependency.
SCRYPT_N: Final[int] = 2**14
SCRYPT_R: Final[int] = 8
SCRYPT_P: Final[int] = 1
SCRYPT_DKLEN: Final[int] = 64
SALT_BYTES: Final[int] = 16

#: P-S1-06: min 8 characters (counted as characters), max 256 UTF-8 bytes.
PASSWORD_MIN_CHARS: Final[int] = 8
PASSWORD_MAX_BYTES: Final[int] = 256

_TOKEN_BYTES: Final[int] = 32


class PasswordPolicyError(ValueError):
    """A refused password. Carries a stable kind only, never the value."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


def check_password_policy(password: str) -> None:
    """Raise ``PasswordPolicyError`` unless the password meets P-S1-06."""
    if not isinstance(password, str) or len(password) < PASSWORD_MIN_CHARS:
        raise PasswordPolicyError("password_too_short")
    if len(password.encode("utf-8")) > PASSWORD_MAX_BYTES:
        raise PasswordPolicyError("password_too_long")


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, dklen: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        maxmem=64 * 1024 * 1024,
        dklen=dklen,
    )


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _unb64(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """Return ``scrypt$n$r$p$salt$hash`` for a password that passes policy."""
    check_password_policy(password)
    real_salt = salt if salt is not None else secrets.token_bytes(SALT_BYTES)
    digest = _scrypt(password, real_salt, SCRYPT_N, SCRYPT_R, SCRYPT_P, SCRYPT_DKLEN)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(real_salt)}${_b64(digest)}"


def _parse(encoded: str) -> tuple[int, int, int, bytes, bytes] | None:
    parts = encoded.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return None
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = _unb64(parts[4])
        digest = _unb64(parts[5])
    except Exception:  # noqa: BLE001 - any malformed stored value is a non-match
        return None
    return n, r, p, salt, digest


def verify_password(password: str, encoded: str | None) -> bool:
    """Constant-time check. ``None``/malformed stored values verify nothing.

    When ``encoded`` is missing or malformed a full scrypt run still happens
    so an unknown email costs the same as a wrong password.
    """
    parsed = _parse(encoded) if isinstance(encoded, str) else None
    if parsed is None:
        if isinstance(password, str):
            _scrypt(password, b"\x00" * SALT_BYTES, SCRYPT_N, SCRYPT_R, SCRYPT_P, SCRYPT_DKLEN)
        return False
    n, r, p, salt, digest = parsed
    if n > SCRYPT_N * 4 or r > 32 or p > 16:  # refuse pathological stored params
        return False
    if not isinstance(password, str):
        return False
    candidate = _scrypt(password, salt, n, r, p, len(digest))
    return hmac.compare_digest(candidate, digest)


def needs_rehash(encoded: str | None) -> bool:
    """True when a stored hash was made with parameters other than current."""
    parsed = _parse(encoded) if isinstance(encoded, str) else None
    if parsed is None:
        return True
    n, r, p, salt, digest = parsed
    return (n, r, p, len(salt), len(digest)) != (
        SCRYPT_N,
        SCRYPT_R,
        SCRYPT_P,
        SALT_BYTES,
        SCRYPT_DKLEN,
    )


def new_token() -> str:
    """Opaque bearer token: 32 random bytes, base64url (no padding)."""
    return secrets.token_urlsafe(_TOKEN_BYTES)


def token_digest(token: str) -> str:
    """SHA-256 hex of a token. Only this digest is ever stored."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def digest_text(domain: str, *parts: str) -> str:
    """Domain-separated SHA-256 hex for ip / user-agent / email keys."""
    material = "\x1f".join((domain, *parts)).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def login_key_digest(organisation_key: str, email_normalised: str) -> str:
    """Lockout key: digest of organisation key (id or ``*``) and email."""
    return digest_text("login", organisation_key, email_normalised)


def mask_email(email: str) -> str:
    """``alice@example.com`` -> ``a***@example.com``. Never the full local part."""
    local, sep, domain = email.partition("@")
    if not sep:
        return "***"
    first = local[:1] if local else ""
    return f"{first}***@{domain}"
