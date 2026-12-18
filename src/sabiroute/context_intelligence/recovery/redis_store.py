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

Atomicity, cross-instance quotas and fencing:

* The object write is a single atomic server-side operation: a Lua script
  checks that the caller still owns the put lease and then, in the same
  atomic step, adds the index entry and writes the object hash. A worker
  whose lease expired (slow put, GC pause, stalled network) therefore
  cannot insert behind a new lease holder: the guarded insert returns 0,
  the worker re-acquires the lease and re-checks the quota. The index entry
  is written before the hash, so even an unexpected script error cannot
  leave an unindexed object.
* The quota check + guarded insert run under a short-lived lease
  (``<prefix>putlock`` via ``SET NX PX``) that is renewed in the background
  while the put is in flight, released with an atomic compare-and-delete
  Lua script, and fenced at insert time as described above. Clients without
  ``EVAL`` fall back to a ``MULTI/EXEC`` pipeline with delete-hash/srem
  rollback on failure.
* Audit events live in ``<prefix>audit`` (:class:`RedisRecoveryAuditSink`),
  trimmed to ``max_events`` and visible to every worker.
"""

from __future__ import annotations

import base64
import binascii
import json
import secrets
import threading
import time
from collections.abc import Sequence
from typing import Any

from .audit import RecoveryAuditSink, RedisRecoveryAuditSink
from .crypto import RecoveryCipher
from .errors import RecoveryStorageError
from .store import (
    PutRejected,
    RecoveryRef,
    RecoveryStoreBase,
    StoredRow,
    limit_error,
)

DEFAULT_PREFIX = "sabiroute:recovery:"
PUT_LOCK_TTL_MS = 5000
PUT_LOCK_WAIT_SECONDS = 5.0
PUT_LOCK_MAX_ATTEMPTS = 3

# Atomic compare-and-delete release: only the owner deletes the lease.
_RELEASE_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""

# Atomic compare-and-renew: only the owner extends the lease.
_RENEW_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('PEXPIRE', KEYS[1], ARGV[2])
end
return 0
"""

# Fenced insert: index entry + object hash only if the caller still owns the
# lease, all in one atomic server-side step. SADD precedes HSET so no error
# can leave an unindexed object (a stale index entry self-heals in _rows).
_GUARDED_INSERT_SCRIPT = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then
    return 0
end
redis.call('SADD', KEYS[2], ARGV[2])
local mapping = {}
for i = 3, #ARGV, 2 do
    mapping[#mapping + 1] = ARGV[i]
    mapping[#mapping + 1] = ARGV[i + 1]
end
if #mapping > 0 then
    redis.call('HSET', KEYS[3], unpack(mapping))
end
return 1
"""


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
        put_lock_ttl_ms: int = PUT_LOCK_TTL_MS,
        put_lock_wait_seconds: float = PUT_LOCK_WAIT_SECONDS,
        put_lock_renew: bool = True,
        **kwargs: Any,
    ) -> None:
        if put_lock_ttl_ms <= 0:
            raise ValueError("put_lock_ttl_ms must be positive")
        resolved_audit = (
            audit if audit is not None else RedisRecoveryAuditSink(client, prefix=prefix)
        )
        super().__init__(cipher, audit=resolved_audit, **kwargs)
        self._client = client
        self._prefix = prefix
        self._put_lock_ttl_ms = int(put_lock_ttl_ms)
        self._put_lock_wait_seconds = float(put_lock_wait_seconds)
        self._put_lock_renew = bool(put_lock_renew)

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

    # --- cross-instance lease ------------------------------------------------

    def _eval_available(self) -> bool:
        return callable(getattr(self._client, "eval", None))

    def _acquire_put_lock(self) -> str:
        token = secrets.token_hex(16)
        deadline = time.monotonic() + self._put_lock_wait_seconds
        while True:
            try:
                acquired = self._client.set(
                    self._lock_key, token, nx=True, px=self._put_lock_ttl_ms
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

    def _renew_put_lock(self, token: str) -> None:
        try:
            if self._eval_available():
                self._client.eval(
                    _RENEW_SCRIPT, 1, self._lock_key, token, str(self._put_lock_ttl_ms)
                )
                return
            pexpire = getattr(self._client, "pexpire", None)
            if not callable(pexpire):
                return
            current = self._client.get(self._lock_key)
            if isinstance(current, bytes):
                current = current.decode("utf-8")
            if current == token:
                pexpire(self._lock_key, self._put_lock_ttl_ms)
        except Exception:  # noqa: BLE001 - renewal failures surface as lost lease
            pass

    def _release_put_lock(self, token: str) -> None:
        try:
            if self._eval_available():
                self._client.eval(_RELEASE_SCRIPT, 1, self._lock_key, token)
                return
            current = self._client.get(self._lock_key)
            if isinstance(current, bytes):
                current = current.decode("utf-8")
            if current == token:
                self._client.delete(self._lock_key)
        except Exception:  # noqa: BLE001 - best-effort; the lease expires anyway
            pass

    def _start_lease_renewal(
        self, token: str
    ) -> tuple[threading.Event, threading.Thread | None]:
        stop = threading.Event()
        if not self._put_lock_renew:
            return stop, None
        interval = max(self._put_lock_ttl_ms / 3000.0, 0.005)

        def run() -> None:
            while not stop.wait(interval):
                self._renew_put_lock(token)

        thread = threading.Thread(
            target=run, name="recovery-redis-lease", daemon=True
        )
        thread.start()
        return stop, thread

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
        """Quota check + lease-guarded insert (retried if the lease was lost)."""

        del reference, digest
        for _attempt in range(PUT_LOCK_MAX_ATTEMPTS):
            token = self._acquire_put_lock()
            stop, thread = self._start_lease_renewal(token)
            try:
                with self._lock:
                    self._purge_locked(moment)
                    reason = self._check_limits(self._rows(), tenant=tenant, size=size)
                    if reason is not None:
                        raise PutRejected(reason, limit_error(reason))
                    inserted = self._insert_guarded(row, token)
                if inserted:
                    return
            finally:
                stop.set()
                if thread is not None:
                    thread.join(timeout=1.0)
                self._release_put_lock(token)
        raise RecoveryStorageError("recovery redis put lost its lease before insert")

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

    @staticmethod
    def _mapping(row: StoredRow) -> dict[str, str]:
        return {
            "tenant_id": row.tenant_id,
            "ref": json.dumps(
                row.ref.as_dict(), separators=(",", ":"), sort_keys=True
            ),
            "ciphertext": base64.b64encode(row.ciphertext).decode("ascii"),
        }

    def _insert_guarded(self, row: StoredRow, token: str) -> bool:
        """Insert only while ``token`` still owns the lease (atomic on server)."""

        reference = row.ref.reference
        obj_key = self._obj_key(reference)
        mapping = self._mapping(row)
        if self._eval_available():
            args: list[Any] = [
                self._lock_key,
                self._index_key,
                obj_key,
                token,
                reference,
            ]
            for field, value in mapping.items():
                args.extend([field, value])
            result = self._client.eval(_GUARDED_INSERT_SCRIPT, 3, *args)
            return bool(result)
        current = self._client.get(self._lock_key)
        if isinstance(current, bytes):
            current = current.decode("utf-8")
        if current != token:
            return False
        self._insert(row)
        return True

    def _insert(self, row: StoredRow) -> None:
        """Non-EVAL fallback: pipeline or HSET+SADD with rollback."""

        reference = row.ref.reference
        obj_key = self._obj_key(reference)
        mapping = self._mapping(row)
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
