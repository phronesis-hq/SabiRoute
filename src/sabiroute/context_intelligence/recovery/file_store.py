"""Filesystem recovery store — the configured ``local`` backend (§6.5).

Spec §6.5 storage options: local development uses a filesystem with strict
permissions, encrypted. Objects survive process restarts on the same host.

Layout: one JSON document per object, ``<directory>/<reference>.json``,
containing the row metadata and the base64 ciphertext (never plaintext).
The directory is created ``0o700`` and every file is written atomically at
``0o600``.

Sharing: every worker pointing at the same directory shares objects and
audit. Quota check + insert run under an advisory ``flock`` on
``<directory>/.lock`` so concurrent processes/instances cannot exceed the
per-tenant or global bounds; audit events are appended to
``<directory>/audit.jsonl`` by :class:`FileRecoveryAuditSink`.
"""

from __future__ import annotations

import base64
import binascii
import fcntl
import json
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .audit import FileRecoveryAuditSink, RecoveryAuditSink
from .crypto import RecoveryCipher
from .errors import RecoveryStorageError
from .store import RecoveryRef, RecoveryStoreBase, StoredRow


class FileRecoveryStore(RecoveryStoreBase):
    """Persistent local-filesystem backend for recovery objects."""

    backend_name = "filesystem"

    def __init__(
        self,
        directory: str | os.PathLike[str],
        cipher: RecoveryCipher,
        *,
        audit: RecoveryAuditSink | None = None,
        **kwargs: Any,
    ) -> None:
        self._directory = Path(directory)
        resolved_audit = (
            audit if audit is not None else FileRecoveryAuditSink(self._directory)
        )
        super().__init__(cipher, audit=resolved_audit, **kwargs)
        self._ensure_directory()

    @property
    def directory(self) -> Path:
        return self._directory

    def _ensure_directory(self) -> None:
        self._directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self._directory, 0o700)

    def _path(self, reference: str) -> Path:
        # References are generated as rec_<urlsafe>; refuse anything that
        # could escape the directory.
        if not reference.startswith("rec_") or any(
            ch in reference for ch in ("/", "\\", "\x00", "..")
        ):
            raise RecoveryStorageError("invalid recovery reference")
        return self._directory / f"{reference}.json"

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
        """Quota check + insert under an advisory file lock (cross-process)."""

        self._ensure_directory()
        lock_path = self._directory / ".lock"
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            os.chmod(lock_path, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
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
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def _insert(self, row: StoredRow) -> None:
        self._ensure_directory()
        target = self._path(row.ref.reference)
        document = {
            "row_version": 1,
            "tenant_id": row.tenant_id,
            "ref": row.ref.as_dict(),
            "ciphertext": base64.b64encode(row.ciphertext).decode("ascii"),
        }
        payload = json.dumps(document, separators=(",", ":"), sort_keys=True).encode(
            "utf-8"
        )
        fd, temp_name = tempfile.mkstemp(
            prefix=".tmp-", suffix=".json", dir=str(self._directory)
        )
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, target)
            os.chmod(target, 0o600)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise

    def _fetch(self, reference: str) -> StoredRow | None:
        path = self._path(reference)
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return None
        document = json.loads(raw.decode("utf-8"))
        try:
            ref = RecoveryRef.from_dict(document["ref"])
            ciphertext = base64.b64decode(document["ciphertext"], validate=True)
            tenant_id = str(document["tenant_id"])
        except (KeyError, TypeError, ValueError, binascii.Error) as exc:
            raise RecoveryStorageError("recovery object file is malformed") from exc
        return StoredRow(tenant_id=tenant_id, ref=ref, ciphertext=ciphertext)

    def _remove(self, reference: str) -> bool:
        path = self._path(reference)
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return False

    def _remove_many(self, references: Sequence[str]) -> int:
        removed = 0
        for reference in references:
            try:
                if self._remove(reference):
                    removed += 1
            except FileNotFoundError:
                continue
        return removed

    def _rows(self) -> list[StoredRow]:
        if not self._directory.exists():
            return []
        rows: list[StoredRow] = []
        for path in sorted(self._directory.glob("rec_*.json")):
            row = self._fetch(path.stem)
            if row is not None:
                rows.append(row)
        return rows
