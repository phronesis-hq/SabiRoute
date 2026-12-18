"""Postgres recovery store — durable production backend (§6.5).

Uses the existing SQLAlchemy engine (the same engine that backs the
Postgres security store); no new dependency. Each row holds the reference,
tenant, encrypted ciphertext (BYTEA / BLOB), hash and TTL metadata — never
plaintext. The table is created idempotently on construction.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import (
    Column,
    Float,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    and_,
    delete,
    insert,
    select,
)

from .crypto import RecoveryCipher
from .store import RecoveryRef, RecoveryStoreBase, StoredRow

RECOVERY_TABLE_NAME = "sabiroute_recovery_objects"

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
        **kwargs: Any,
    ) -> None:
        super().__init__(cipher, **kwargs)
        self._engine = engine
        if create_table:
            _METADATA.create_all(self._engine, tables=[RECOVERY_TABLE], checkfirst=True)

    @property
    def engine(self) -> Any:
        return self._engine

    def _insert(self, row: StoredRow) -> None:
        ref = row.ref
        with self._engine.begin() as connection:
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

    def _fetch(self, reference: str) -> StoredRow | None:
        with self._engine.connect() as connection:
            row = connection.execute(
                select(RECOVERY_TABLE).where(RECOVERY_TABLE.c.reference == reference)
            ).mappings().first()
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
                delete(RECOVERY_TABLE).where(RECOVERY_TABLE.c.reference == reference)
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

    def _rows(self) -> list[StoredRow]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(RECOVERY_TABLE).where(
                        and_(RECOVERY_TABLE.c.reference.is_not(None))
                    )
                )
                .mappings()
                .all()
            )
        return [self._stored_row(row) for row in rows]
