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

Atomicity and cross-instance quotas:

* ``put`` writes the object hash and the index entry in one ``MULTI/EXEC``
  pipeline, so a failure never leaves an unindexed object that stats,
  quotas or the deletion pass could not see. A failed pipeline is followed
  by an explicit cleanup of the object key; clients without pipelines fall
  back to ``HSET`` then ``SADD`` with a delete-hash rollback on failure.
* The quota check and insert run under a short-lived Redis lock
  (``<prefix>putlock`` via ``SET NX PX``) so several workers sharing the
  Redis server cannot exceed the per-tenant or global bounds.
* Audit events live in ``<prefix>audit`` (:class:`RedisRecoveryAuditSink`),
  trimmed to ``max_events`` and visible to every worker.
"""

from __future__ import annotations

import base64
import binascii
import json
import secrets
import time
from collections.abc import Sequence
from typing import Any

from .audit import RecoveryAuditSink, RedisRecoveryAuditSink
from .crypto import RecoveryCipher
from .errors import RecoveryStorageError
from .store import RecoveryRef, RecoveryStoreBase, StoredRow

DEFAULT_PREFIX = "sabiroute:recovery:"
PUT_LOCK_TTL_MS = 5000
PUT_LOCK_WAIT_SECONDS = 5.0


class RedisRecoveryStore(RecoveryStoreBase):
    """Recovery store over a synchronous Redis client (``redis.Redis`` API)."""

    backend_name = "redis"

    def __init__(
        self,
        client: Any,
        cipher: RecoveryCipher,
        *,
        prefix: str = DEFAULT_PREFIX,
        audit: RecoveryAuditSink | None = None,
        **kwargs: Any,
    ) -> None:
        resolved_audit = (
            audit if audit is not None else RedisRecoveryAuditSink(client, prefix=prefix)
        )
        super().__init__(cipher, audit=resolved_audit, **kwargs)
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

    @property
    def _lock_key(self) -> str:
        return f"{self._prefix}putlock"

    # --- cross-instance put lock -------------------------------------------

    def _acquire_put_lock(self, wait_seconds: float = PUT_LOCK_WAIT_SECONDS) -> str:
        token = secrets.token_hex(16)
        deadline = time.monotonic() + wait_seconds
        while True:
            try:
                acquired = self._client.set(
                    self._lock_key, token, nx=True, px=PUT_LOCK_TTL_MS
                )
            except Exception as exc:  # noqa: BLE001 - storage boundary fails closed
                raise RecoveryStorageError("recovery redis put lock failed") from exc
            if acquired:
                return token
            if time.monotonic() >= deadline:
                raise RecoveryStorageError(
                    "recovery redis put lock could not be acquired"
                )
            time.sleep(0.005)

    def _release_put_lock(self, token: str) -> None:
        try:
            current = self._client.get(self._lock_key)
            if isinstance(current, bytes):
                current = current.decode("utf-8")
            if current == token:
                self._client.delete(self._lock_key)
        except Exception:  # noqa: BLE001 - best-effort release; lock expires
            pass

    def _store_row(
        self,
        row: StoredRow,
        moment: float,
        *,
        tenant: str,
        reference: str,
        digest: str,
        size: int,
    ) -> None:
        token = self._acquire_put_lock()
        try:
            super()._store_row(
                row,
                moment,
                tenant=tenant,
                reference=reference,
                digest=digest,
                size=size,
            )
        finally:
            self._release_put_lock(token)

    # --- storage primitives --------------------------------------------------

    def _rollback_unindexed(self, obj_key: str, reference: str) -> None:
        """Best-effort removal of anything a failed insert wrote."""

        try:
            self._client.delete(obj_key)
        except Exception:  # noqa: BLE001 - rollback must not mask the failure
            pass
        try:
            self._client.srem(self._index_key, reference)
        except Exception:  # noqa: BLE001 - rollback must not mask the failure
            pass

    def _insert(self, row: StoredRow) -> None:
        reference = row.ref.reference
        obj_key = self._obj_key(reference)
        mapping = {
            "tenant_id": row.tenant_id,
            "ref": json.dumps(
                row.ref.as_dict(), separators=(",", ":"), sort_keys=True
            ),
            "ciphertext": base64.b64encode(row.ciphertext).decode("ascii"),
        }
        pipeline = getattr(self._client, "pipeline", None)
        try:
            if callable(pipeline):
                transaction = pipeline(transaction=True)
                if transaction is not None:
                    transaction.hset(obj_key, mapping=mapping)
                    transaction.sadd(self._index_key, reference)
                    transaction.execute()
                    return
            self._client.hset(obj_key, mapping=mapping)
            self._client.sadd(self._index_key, reference)
        except Exception:
            self._rollback_unindexed(obj_key, reference)
            raise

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
            reference = (
                member.decode("utf-8") if isinstance(member, bytes) else str(member)
            )
            row = self._fetch(reference)
            if row is None:
                # Index entry without an object (e.g. external eviction).
                self._client.srem(self._index_key, reference)
                continue
            rows.append(row)
        return rows
