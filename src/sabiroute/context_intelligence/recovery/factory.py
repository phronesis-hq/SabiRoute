"""Recovery store resolution by configured backend (spec §4.2, §6.5).

``settings.recovery.backend`` decides which backend serves recovery
objects. Unsupported or unconfigured backends fail closed with the named
``RecoveryBackendUnavailable`` error — resolution never silently falls back
to another backend (in particular never to the in-memory dev store).

* ``local`` — ``FileRecoveryStore``: encrypted files on the local
  filesystem with strict permissions, at ``recovery.local_path`` (or
  ``SABIROUTE_RECOVERY_DIR``, else a per-host temp directory). Dev / single
  node.
* ``postgres`` — ``PostgresRecoveryStore`` over the existing SQLAlchemy
  engine; durable production backend.
* ``redis`` — ``RedisRecoveryStore`` over an existing synchronous Redis
  client; requires Redis persistence (AOF/RDB).
* ``object_storage`` — not available in this build; named unavailable error.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..config import ContextIntelligenceSettings
from .crypto import RecoveryCipher, cipher_from_env
from .errors import RecoveryBackendUnavailable
from .file_store import FileRecoveryStore
from .postgres_store import PostgresRecoveryStore
from .redis_store import DEFAULT_PREFIX, RedisRecoveryStore
from .store import RecoveryStore


def local_directory(
    settings: ContextIntelligenceSettings,
    env: Mapping[str, str] | None = None,
) -> Path:
    environ = os.environ if env is None else env
    configured = settings.recovery.local_path or environ.get("SABIROUTE_RECOVERY_DIR")
    if configured:
        return Path(configured).expanduser()
    return Path(tempfile.gettempdir()) / "sabiroute-recovery"


def build_recovery_store(
    settings: ContextIntelligenceSettings,
    *,
    engine: Any | None = None,
    redis_client: Any | None = None,
    env: Mapping[str, str] | None = None,
    cipher: RecoveryCipher | None = None,
) -> RecoveryStore:
    """Build the store for ``settings.recovery.backend`` or fail closed."""

    recovery = settings.recovery
    backend = getattr(recovery.backend, "value", recovery.backend)
    resolved_cipher = cipher if cipher is not None else cipher_from_env(env)
    options: dict[str, Any] = {
        "default_ttl_seconds": recovery.default_ttl_seconds,
        "max_ttl_seconds": recovery.max_ttl_seconds,
        "max_object_bytes": settings.budgets.max_recovery_object_bytes,
        "max_entries": recovery.max_entries,
        "max_bytes": recovery.max_bytes,
        "max_tenant_entries": recovery.max_tenant_entries,
        "max_tenant_bytes": recovery.max_tenant_bytes,
    }
    if backend == "local":
        return FileRecoveryStore(
            local_directory(settings, env), resolved_cipher, **options
        )
    if backend == "postgres":
        if engine is None:
            raise RecoveryBackendUnavailable(
                "postgres recovery backend requires a database engine; "
                "configure the Postgres security store (DATABASE_URL) or set "
                "app.state.recovery_engine"
            )
        return PostgresRecoveryStore(engine, resolved_cipher, **options)
    if backend == "redis":
        if redis_client is None:
            raise RecoveryBackendUnavailable(
                "redis recovery backend requires a synchronous Redis client "
                "with persistence enabled; set app.state.recovery_redis_client"
            )
        prefix = recovery.redis_prefix
        if prefix != DEFAULT_PREFIX:
            options["prefix"] = prefix
        return RedisRecoveryStore(redis_client, resolved_cipher, **options)
    raise RecoveryBackendUnavailable(
        f"recovery backend {backend!r} is not available in this build; "
        "use 'local' (filesystem), 'postgres' or 'redis'"
    )
