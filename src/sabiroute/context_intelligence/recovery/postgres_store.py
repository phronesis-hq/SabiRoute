"""Postgres recovery store — durable production backend (§6.5).

Uses the existing SQLAlchemy engine (the same engine that backs the
Postgres security store); no new dependency. Each row holds the reference,
tenant, encrypted ciphertext (BYTEA / BLOB), hash and TTL metadata — never
plaintext. Tables are created idempotently on construction.

Cross-worker safety: the quota check and insert run in one database
transaction that first locks a single row of ``sabiroute_recovery_lock``
(``SELECT ... FOR UPDATE`` on PostgreSQL; an ``UPDATE`` on the lock row on
SQLite, which takes the database write lock). Concurrent workers therefore
serialize the check-and-insert and cannot exceed per-tenant or global
quotas. Audit events live in ``sabiroute_recovery_audit`` (see
:class:`PostgresRecoveryAuditSink`), so history survives restarts and is
shared by every worker.
"""

from __future__ import annotations

import secrets
from typing import Any

from sqlalchemy import (
    Column,
    Float,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    delete,
    insert,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError

from .audit import PostgresRecoveryAuditSink, RecoveryAuditSink
from .crypto import RecoveryCipher
from .store import (
    PutRejected,
    RecoveryRef,
    RecoveryStoreBase,
    StoredRow,
    limit_error,
)

RECOVERY_TABLE_NAME = "sabiroute_recovery_objects"
RECOVERY_LOCK_TABLE_NAME = "sabiroute_recovery_lock"

_METADATA = MetaData()

RECOVERY_TABLE = Table(
    RECOVERY_TABLE_NAME,
    _METADATA,
    Column("reference", String(128), primary_key=True),
    Column("tenant_id", String(256), nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("ciphertext", LargeBinary, nullable=False),
    Column("optimizer", String(128), nullable=False),
    Column("optimizer_version", String(64), nullable=False),
    Column("compatibility_version", String(64), nullable=False),
    Column("content_bytes", Integer, nullable=False),
    Column("expires_at", Float, nullable=False),
)

RECOVERY_LOCK_TABLE = Table(
    RECOVERY_LOCK_TABLE_NAME,
    _METADATA,
    Column("id", Integer, primary_key=True),
    Column("holder", String(64), nullable=True),
)

_LOCK_ROW_ID = 1


class PostgresRecoveryStore(RecoveryStoreBase):
    """Durable recovery store over a SQLAlchemy engine (Postgres, or SQLite
    for tests)."""

    backend_name = "postgres"

    def __init__(
        self,
        engine: Any,
        cipher: RecoveryCipher,
        *,
        create_table: bool = True,
        audit: RecoveryAuditSink | None = None,
        **kwargs: Any,
    ) -> None:
        resolved_audit = (
            audit
            if audit is not None
            else PostgresRecoveryAuditSink(engine, create_table=create_table)
        )
        super().__init__(cipher, audit=resolved_audit, **kwargs)
        self._engine = engine
        if create_table:
            _METADATA.create_all(
                self._engine,
                tables=[RECOVERY_TABLE, RECOVERY_LOCK_TABLE],
                checkfirst=True,
            )
            try:
                with self._engine.begin() as connection:
                    connection.execute(
                        insert(RECOVERY_LOCK_TABLE).values(
                            id=_LOCK_ROW_ID, holder=None
                        )
                    )
            except IntegrityError:
                # Seeded by another worker; the lock row exists.
                pass

    @property
    def engine(self) -> Any:
        return self._engine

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
        """Quota check + insert in one transaction holding the lock row."""

        del reference, digest
        with self._lock, self._engine.begin() as connection:
            if self._engine.dialect.name == "postgresql":
                connection.execute(
                    select(RECOVERY_LOCK_TABLE.c.id)
                    .where(RECOVERY_LOCK_TABLE.c.id == _LOCK_ROW_ID)
                    .with_for_update()
                ).first()
            else:
                # SQLite: writing the lock row takes the database write lock
                # and serializes writers across connections and processes.
                connection.execute(
                    update(RECOVERY_LOCK_TABLE)
                    .where(RECOVERY_LOCK_TABLE.c.id == _LOCK_ROW_ID)
                    .values(holder=secrets.token_hex(8))
                )
            rows = self._rows_in(connection)
            expired = [
                item.ref.reference
                for item in rows
                if moment >= item.ref.expires_at
            ]
            if expired:
                connection.execute(
                    delete(RECOVERY_TABLE).where(
                        RECOVERY_TABLE.c.reference.in_(expired)
                    )
                )
                removed = set(expired)
                rows = [item for item in rows if item.ref.reference not in removed]
            reason = self._check_limits(rows, tenant=tenant, size=size)
            if reason is not None:
                raise PutRejected(reason, limit_error(reason))
            self._insert_in(connection, row)

    @staticmethod
    def _insert_in(connection: Any, row: StoredRow) -> None:
        ref = row.ref
        connection.execute(
            insert(RECOVERY_TABLE).values(
                reference=ref.reference,
                tenant_id=row.tenant_id,
                sha256=ref.sha256,
                ciphertext=row.ciphertext,
                optimizer=ref.optimizer,
                optimizer_version=ref.optimizer_version,
                compatibility_version=ref.compatibility_version,
                content_bytes=ref.content_bytes,
                expires_at=ref.expires_at,
            )
        )

    def _insert(self, row: StoredRow) -> None:
        with self._engine.begin() as connection:
            self._insert_in(connection, row)

    def _fetch(self, reference: str) -> StoredRow | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(RECOVERY_TABLE).where(
                        RECOVERY_TABLE.c.reference == reference
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return self._stored_row(row)

    @staticmethod
    def _stored_row(row: Any) -> StoredRow:
        ref = RecoveryRef(
            reference=str(row["reference"]),
            sha256=str(row["sha256"]),
            expires_at=float(row["expires_at"]),
            optimizer=str(row["optimizer"]),
            optimizer_version=str(row["optimizer_version"]),
            compatibility_version=str(row["compatibility_version"]),
            content_bytes=int(row["content_bytes"]),
        )
        ciphertext = bytes(row["ciphertext"])
        return StoredRow(tenant_id=str(row["tenant_id"]), ref=ref, ciphertext=ciphertext)

    def _remove(self, reference: str) -> bool:
        with self._engine.begin() as connection:
            result = connection.execute(
                delete(RECOVERY_TABLE).where(
                    RECOVERY_TABLE.c.reference == reference
                )
            )
        return bool(result.rowcount)

    def _remove_many(self, references: Any) -> int:
        refs = list(references)
        if not refs:
            return 0
        with self._engine.begin() as connection:
            result = connection.execute(
                delete(RECOVERY_TABLE).where(RECOVERY_TABLE.c.reference.in_(refs))
            )
        return int(result.rowcount or 0)

    @staticmethod
    def _rows_in(connection: Any) -> list[StoredRow]:
        rows = (
            connection.execute(select(RECOVERY_TABLE)).mappings().all()
        )
        return [PostgresRecoveryStore._stored_row(row) for row in rows]

    def _rows(self) -> list[StoredRow]:
        with self._engine.connect() as connection:
            return self._rows_in(connection)
