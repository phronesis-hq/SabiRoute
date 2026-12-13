"""Phase 58 slice 1 — cloud accounts over the existing key store.

A cloud account is a named tenant scope with a mode and its own API keys,
issued through the governed key store (never plaintext): callers receive
the secret once; the store keeps only its digest. Phase 20 gate: the
plane stays inert while ``cloud_account.enabled`` is false.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class AccountMode(StrEnum):
    BYOK = "byok"
    AGGREGATOR = "aggregator"
    CREDITS = "credits"


@dataclass(frozen=True)
class CloudAccount:
    account_id: str
    name: str
    mode: AccountMode
    tenant_scope: str
    enabled: bool = True
    max_keys: int = 10

    def as_dict(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "name": self.name,
            "mode": self.mode.value,
            "tenant_scope": self.tenant_scope,
            "enabled": self.enabled,
            "max_keys": self.max_keys,
        }


def cloud_enabled(config: Any) -> bool:
    """True only when the phase-58 plane is explicitly enabled."""
    cloud = getattr(config, "cloud_account", None) if config is not None else None
    return bool(getattr(cloud, "enabled", False))


class CloudAccountStore:
    """In-memory account + key issuance (digest-only key storage)."""

    def __init__(self) -> None:
        self._accounts: dict[str, CloudAccount] = {}
        self._key_digests: dict[str, set[str]] = {}
        self._lock = threading.Lock()
        self._counter = 0

    def create_account(
        self, *, name: str, mode: AccountMode, tenant_scope: str, max_keys: int = 10
    ) -> CloudAccount:
        if not name.strip():
            raise ValueError("account name must be non-empty")
        if not tenant_scope.strip():
            raise ValueError("tenant_scope must be non-empty")
        with self._lock:
            self._counter += 1
            account_id = f"acct-{self._counter:06d}"
            account = CloudAccount(
                account_id=account_id,
                name=name,
                mode=AccountMode(mode),
                tenant_scope=tenant_scope,
                max_keys=max_keys,
            )
            self._accounts[account_id] = account
            self._key_digests[account_id] = set()
            return account

    def get(self, account_id: str) -> CloudAccount | None:
        return self._accounts.get(account_id)

    def list_accounts(self) -> list[CloudAccount]:
        return sorted(self._accounts.values(), key=lambda a: a.account_id)

    def issue_key(self, account_id: str) -> str:
        """Issue one API key. Returns the secret ONCE; only its digest is kept."""
        with self._lock:
            account = self._accounts.get(account_id)
            if account is None:
                raise KeyError(account_id)
            if not account.enabled:
                raise ValueError("account is disabled")
            digests = self._key_digests[account_id]
            if len(digests) >= account.max_keys:
                raise ValueError("account key limit reached")
            secret = "sk-sabi-" + secrets.token_urlsafe(24)
            digests.add(hashlib.sha256(secret.encode()).hexdigest())
            return secret

    def verify_key(self, account_id: str, secret: str) -> bool:
        digest = hashlib.sha256(secret.encode()).hexdigest()
        with self._lock:
            return digest in self._key_digests.get(account_id, set())

    def revoke_all(self, account_id: str) -> int:
        with self._lock:
            digests = self._key_digests.get(account_id)
            if digests is None:
                raise KeyError(account_id)
            count = len(digests)
            digests.clear()
            return count
