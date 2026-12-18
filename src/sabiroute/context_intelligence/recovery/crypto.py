"""Encryption at rest for recovery objects (spec §9 SCIE-05, §6.5).

No new runtime dependency. Two authenticated ciphers share one interface:

* :class:`AesGcmCipher` — AES-256-GCM through ``cryptography`` when that
  package is importable in the environment. It is a transitive dependency of
  the tree, not a declared one, so it is optional.
* :class:`HmacCtrCipher` — stdlib fallback: an HMAC-SHA256 counter-mode
  keystream (encrypt-then-MAC with HMAC-SHA256 over version, nonce, ciphertext
  and associated data). It exists so encryption never silently degrades to
  plaintext when ``cryptography`` is absent.

Key source: the environment only (the repo's existing secret mechanism —
``SABIROUTE_RECOVERY_KEY``, 32 bytes hex or urlsafe-base64). When that is
absent but ``SABIROUTE_ADMIN_KEY`` is set, the key is derived from it with a
domain-separated HMAC so a deployment with only the admin key still gets
encryption at rest. With neither, encryption fails closed
(:class:`RecoveryKeyMissing`); nothing is ever stored in plaintext.

Every blob is bound to its reference and tenant through associated data, so
a ciphertext cannot be re-attached to another reference or another tenant.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from collections.abc import Callable, Mapping
from typing import Protocol, runtime_checkable

from .errors import RecoveryCorrupt, RecoveryKeyMissing

KEY_ENV = "SABIROUTE_RECOVERY_KEY"
_FALLBACK_ENV = "SABIROUTE_ADMIN_KEY"
_DOMAIN = b"sabiroute-recovery-key-v1"
KEY_BYTES = 32
_NONCE_BYTES = 12
_TAG_BYTES = 32


@runtime_checkable
class RecoveryCipher(Protocol):
    """Authenticated encryption bound to caller-supplied associated data."""

    name: str
    version_byte: int

    def encrypt(self, plaintext: bytes, *, aad: bytes) -> bytes: ...

    def decrypt(self, blob: bytes, *, aad: bytes) -> bytes: ...


def parse_key(raw: str) -> bytes:
    """Decode a configured key (64 hex chars, or urlsafe base64 of 32 bytes)."""

    raw = raw.strip()
    if len(raw) == KEY_BYTES * 2:
        try:
            key = bytes.fromhex(raw)
        except ValueError as exc:
            raise RecoveryKeyMissing("recovery key is not valid hex") from exc
    else:
        try:
            padded = raw + "=" * (-len(raw) % 4)
            key = base64.urlsafe_b64decode(padded.encode("ascii"))
        except (ValueError, UnicodeEncodeError) as exc:
            raise RecoveryKeyMissing("recovery key is not valid base64") from exc
    if len(key) < KEY_BYTES:
        raise RecoveryKeyMissing("recovery key must be at least 32 bytes")
    return key[:KEY_BYTES]


def load_recovery_key(env: Mapping[str, str] | None = None) -> bytes | None:
    """Return the 32-byte recovery key, or ``None`` when none is configured."""

    source = os.environ if env is None else env
    raw = source.get(KEY_ENV)
    if raw and raw.strip():
        return parse_key(raw)
    admin = source.get(_FALLBACK_ENV)
    if admin and admin.strip():
        return hmac.new(
            admin.strip().encode("utf-8"), _DOMAIN, hashlib.sha256
        ).digest()
    return None


class AesGcmCipher:
    """AES-256-GCM. Blob: version(1) || nonce(12) || ciphertext+tag."""

    name = "aes-256-gcm"
    version_byte = 1

    def __init__(
        self,
        key: bytes,
        *,
        nonce_factory: Callable[[int], bytes] | None = None,
    ) -> None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        self._aead = AESGCM(key)
        self._nonce = nonce_factory or os.urandom

    def encrypt(self, plaintext: bytes, *, aad: bytes) -> bytes:
        nonce = self._nonce(_NONCE_BYTES)
        return bytes([self.version_byte]) + nonce + self._aead.encrypt(nonce, plaintext, aad)

    def decrypt(self, blob: bytes, *, aad: bytes) -> bytes:
        from cryptography.exceptions import InvalidTag

        if len(blob) < 1 + _NONCE_BYTES + 16 or blob[0] != self.version_byte:
            raise RecoveryCorrupt("recovery blob header is invalid")
        nonce = blob[1 : 1 + _NONCE_BYTES]
        try:
            return self._aead.decrypt(nonce, blob[1 + _NONCE_BYTES :], aad)
        except InvalidTag as exc:
            raise RecoveryCorrupt("recovery blob failed authentication") from exc


class HmacCtrCipher:
    """Stdlib fallback: HMAC-SHA256 counter keystream + HMAC-SHA256 tag.

    Blob: version(1) || nonce(16) || ciphertext || tag(32).
    """

    name = "hmac-sha256-ctr"
    version_byte = 2
    _NONCE = 16

    def __init__(
        self,
        key: bytes,
        *,
        nonce_factory: Callable[[int], bytes] | None = None,
    ) -> None:
        self._enc = hmac.new(key, b"encrypt", hashlib.sha256).digest()
        self._mac = hmac.new(key, b"authenticate", hashlib.sha256).digest()
        self._nonce = nonce_factory or os.urandom

    def _keystream(self, nonce: bytes, length: int) -> bytes:
        blocks = bytearray()
        counter = 0
        while len(blocks) < length:
            blocks += hmac.new(
                self._enc, nonce + counter.to_bytes(8, "big"), hashlib.sha256
            ).digest()
            counter += 1
        return bytes(blocks[:length])

    def _tag(self, header: bytes, ciphertext: bytes, aad: bytes) -> bytes:
        mac = hmac.new(self._mac, header + ciphertext, hashlib.sha256)
        mac.update(aad)
        return mac.digest()

    def encrypt(self, plaintext: bytes, *, aad: bytes) -> bytes:
        nonce = self._nonce(self._NONCE)
        stream = self._keystream(nonce, len(plaintext))
        ciphertext = bytes(a ^ b for a, b in zip(plaintext, stream, strict=True))
        header = bytes([self.version_byte]) + nonce
        return header + ciphertext + self._tag(header, ciphertext, aad)

    def decrypt(self, blob: bytes, *, aad: bytes) -> bytes:
        header_len = 1 + self._NONCE
        if len(blob) < header_len + _TAG_BYTES or blob[0] != self.version_byte:
            raise RecoveryCorrupt("recovery blob header is invalid")
        header = blob[:header_len]
        ciphertext = blob[header_len:-_TAG_BYTES]
        tag = blob[-_TAG_BYTES:]
        if not hmac.compare_digest(tag, self._tag(header, ciphertext, aad)):
            raise RecoveryCorrupt("recovery blob failed authentication")
        stream = self._keystream(header[1:], len(ciphertext))
        return bytes(a ^ b for a, b in zip(ciphertext, stream, strict=True))


def cipher_for_key(
    key: bytes,
    *,
    nonce_factory: Callable[[int], bytes] | None = None,
    prefer: str | None = None,
) -> RecoveryCipher:
    """Pick the cipher for ``key``: AES-GCM when available, else the fallback.

    ``prefer`` is a test seam: ``"hmac"`` forces the stdlib fallback so both
    paths are exercised on any environment.
    """

    if prefer == "hmac":
        return HmacCtrCipher(key, nonce_factory=nonce_factory)
    try:
        return AesGcmCipher(key, nonce_factory=nonce_factory)
    except ImportError:
        return HmacCtrCipher(key, nonce_factory=nonce_factory)


def cipher_from_env(
    env: Mapping[str, str] | None = None,
    *,
    prefer: str | None = None,
    nonce_factory: Callable[[int], bytes] | None = None,
) -> RecoveryCipher:
    """Build the cipher from the environment; fail closed when no key."""

    key = load_recovery_key(env)
    if key is None:
        raise RecoveryKeyMissing(
            "encryption at rest requires SABIROUTE_RECOVERY_KEY or "
            "SABIROUTE_ADMIN_KEY in the environment"
        )
    return cipher_for_key(key, nonce_factory=nonce_factory, prefer=prefer)
