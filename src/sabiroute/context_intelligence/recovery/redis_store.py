"""Redis recovery store — backend over the existing ``redis`` dependency.

Each object is one Redis hash (``<prefix>obj:<reference>``) holding the
tenant, the reference metadata JSON and the base64 ciphertext; an index set
(``<prefix>index``) names every stored reference so quotas, stats and the
deletion pass work without ``KEYS``.

Spec §6.5: Redis may hold recovery objects only when the Redis server has
persistence enabled (AOF/RDB); the adapter relies on the server's
persistence for durability and performs expiry through its own deletion
pass rather than Redis TTLs so TTL semantics (clamp, EXPIRED audit) are
identical to every other backend.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Sequence
from typing import Any

from .crypto import RecoveryCipher
from .errors import RecoveryStorageError
from .store import RecoveryRef, RecoveryStoreBase, StoredRow

DEFAULT_PREFIX = "sabiroute:recovery:"


class RedisRecoveryStore(RecoveryStoreBase):
    """Recovery store over a synchronous Redis client (``redis.Redis`` API)."""

    backend_name = "redis"

    def __init__(
        self,
        client: Any,
        cipher: RecoveryCipher,
        *,
        prefix: str = DEFAULT_PREFIX,
        **kwargs: Any,
    ) -> None:
        super().__init__(cipher, **kwargs)
        self._client = client
        self._prefix = prefix

    @property
    def client(self) -> Any:
        return self._client

    def _obj_key(self, reference: str) -> str:
        return f"{self._prefix}obj:{reference}"

    @property
    def _index_key(self) -> str:
        return f"{self._prefix}index"

    def _insert(self, row: StoredRow) -> None:
        mapping = {
            "tenant_id": row.tenant_id,
            "ref": json.dumps(row.ref.as_dict(), separators=(",", ":"), sort_keys=True),
            "ciphertext": base64.b64encode(row.ciphertext).decode("ascii"),
        }
        self._client.hset(self._obj_key(row.ref.reference), mapping=mapping)
        self._client.sadd(self._index_key, row.ref.reference)

    def _fetch(self, reference: str) -> StoredRow | None:
        raw = self._client.hgetall(self._obj_key(reference))
        if not raw:
            return None
        try:
            tenant_id = raw["tenant_id"]
            ref_field = raw["ref"]
            if isinstance(tenant_id, bytes):
                tenant_id = tenant_id.decode("utf-8")
            if isinstance(ref_field, bytes):
                ref_field = ref_field.decode("utf-8")
            cipher_raw = raw["ciphertext"]
            if isinstance(cipher_raw, bytes):
                ciphertext = base64.b64decode(cipher_raw, validate=True)
            else:
                ciphertext = base64.b64decode(cipher_raw, validate=True)
            ref = RecoveryRef.from_dict(json.loads(ref_field))
            tenant_text = str(tenant_id)
        except (KeyError, TypeError, ValueError, binascii.Error) as exc:
            raise RecoveryStorageError("recovery redis object is malformed") from exc
        return StoredRow(tenant_id=tenant_text, ref=ref, ciphertext=ciphertext)

    def _remove(self, reference: str) -> bool:
        removed = self._client.delete(self._obj_key(reference))
        self._client.srem(self._index_key, reference)
        return bool(removed)

    def _remove_many(self, references: Sequence[str]) -> int:
        refs = list(references)
        if not refs:
            return 0
        keys = [self._obj_key(reference) for reference in refs]
        removed = self._client.delete(*keys)
        for reference in refs:
            self._client.srem(self._index_key, reference)
        return int(removed or 0)

    def _rows(self) -> list[StoredRow]:
        members = self._client.smembers(self._index_key) or set()
        rows: list[StoredRow] = []
        for member in members:
            reference = member.decode("utf-8") if isinstance(member, bytes) else str(member)
            row = self._fetch(reference)
            if row is None:
                # Index entry without an object (e.g. external eviction).
                self._client.srem(self._index_key, reference)
                continue
            rows.append(row)
        return rows
