"""SCIE-05 (phase 68): compress-cache-retrieve and recovery store.

Covers the spec §9 SCIE-05 acceptance list: store + retrieve with hash
verification, cross-tenant access rejected and audited, expired references
rejected, storage failure blocking the lossy transform, lossless transforms
allowed with recovery disabled, no raw content in audit/logs/telemetry,
TTL clamping, opaque references, both cipher round-trips, and the
admin-authenticated recovery routes.
"""

from __future__ import annotations

import base64
import fcntl
import hashlib
import importlib.util
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from sabiroute.config.models import DeferredFeaturesSettings
from sabiroute.context_intelligence.compression import DiffCompactor, JsonCompactor
from sabiroute.context_intelligence.config import ContextIntelligenceSettings
from sabiroute.context_intelligence.contracts import OptimizationContext
from sabiroute.context_intelligence.recovery import (
    ACCESS_DENIED,
    CORRUPT,
    DELETED,
    EXPIRED,
    RETRIEVED,
    STORED,
    AesGcmCipher,
    FileRecoveryAuditSink,
    FileRecoveryStore,
    HmacCtrCipher,
    LocalRecoveryStore,
    PostgresRecoveryStore,
    RecoveryBackendUnavailable,
    RecoveryCorrupt,
    RecoveryExpired,
    RecoveryKeyMissing,
    RecoveryNotFound,
    RecoveryObjectTooLarge,
    RecoveryStorageError,
    RecoveryTenantMismatch,
    RecoveryTenantQuotaExceeded,
    RedisRecoveryAuditSink,
    RedisRecoveryStore,
    build_recovery_store,
    cipher_for_key,
    cipher_from_env,
    deletion_pass,
    load_recovery_key,
    parse_key,
    reference_digest,
    run_with_recovery,
)
from sabiroute.context_intelligence.recovery.redis_store import DEFAULT_PREFIX
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

KEY = b"k" * 32
ADMIN_KEY = "scie05-admin-key-0123456789abcdef"
HEADERS = {"Authorization": f"Bearer {ADMIN_KEY}"}
CANARY = "CANARY_RAW_DIFF_LINE_XYZ"

DIFF_TEXT = (
    "diff --git a/src/app.py b/src/app.py\n"
    "index 1111111..2222222 100644\n"
    "--- a/src/app.py\n"
    "+++ b/src/app.py\n"
    "@@ -10,2 +10,64 @@ def compute(x):\n"
    " total = 0\n"
    "+ total += x\n"
    f"+ {CANARY} marker\n"
    " return total\n"
    + "".join(f"+ line_{i} = {i}\n" for i in range(60))
)


def ctx(content_type: str = "diff", **metadata: Any) -> OptimizationContext:
    return OptimizationContext(
        tenant_id=None,
        request_id="req-68",
        provider=None,
        model=None,
        workload="test",
        query=None,
        token_budget=None,
        cache_sensitive=False,
        content_type=content_type,
        metadata=dict(metadata),
    )


def _store(
    *,
    cipher: Any | None = None,
    clock: Any | None = None,
    default_ttl_seconds: int = 86_400,
    max_ttl_seconds: int = 604_800,
    max_object_bytes: int = 33_554_432,
    max_entries: int = 1000,
    max_bytes: int = 8 * 1024 * 1024 * 1024,
    max_tenant_entries: int | None = None,
    max_tenant_bytes: int | None = None,
) -> LocalRecoveryStore:
    kwargs: dict[str, Any] = {
        "default_ttl_seconds": default_ttl_seconds,
        "max_ttl_seconds": max_ttl_seconds,
        "max_object_bytes": max_object_bytes,
        "max_entries": max_entries,
        "max_bytes": max_bytes,
        "max_tenant_entries": max_tenant_entries,
        "max_tenant_bytes": max_tenant_bytes,
    }
    if clock is not None:
        kwargs["clock"] = clock
    return LocalRecoveryStore(
        cipher or cipher_for_key(KEY, prefer="hmac"),
        **kwargs,
    )


def _put(store: LocalRecoveryStore, tenant: str, content: str, **kwargs: Any) -> Any:
    return store.put(
        tenant,
        content,
        optimizer="diffs",
        optimizer_version="1.0.0",
        compatibility_version="1.0.0",
        **kwargs,
    )


class _FailingStore:
    """A store whose every operation fails at the storage boundary."""

    def put(self, *args: Any, **kwargs: Any) -> Any:
        raise RecoveryStorageError("storage unavailable")

    def get(self, *args: Any, **kwargs: Any) -> Any:
        raise RecoveryStorageError("storage unavailable")

    def delete(self, *args: Any, **kwargs: Any) -> bool:
        return False

    def purge_expired(self, now: float | None = None) -> int:
        return 0

    def stats(self, now: float | None = None) -> dict[str, Any]:
        return {}


class _TamperingCipher:
    """Decrypts to different bytes: the store must detect the hash mismatch."""

    name = "tampering"

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def encrypt(self, plaintext: bytes, *, aad: bytes) -> bytes:
        return self._inner.encrypt(plaintext, aad=aad)

    def decrypt(self, blob: bytes, *, aad: bytes) -> bytes:
        self._inner.decrypt(blob, aad=aad)
        return b"different content"


# --- store round trip, opacity, hash verification --------------------------


def test_store_round_trip_verifies_hash_and_references_are_opaque():
    store = _store()
    content = f'{{"secret": "{CANARY}"}}'
    ref = _put(store, "tenant-a", content)
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()

    assert ref.reference.startswith("rec_")
    assert len(ref.reference) >= 24
    assert "tenant-a" not in ref.reference
    assert CANARY not in ref.reference
    assert ref.sha256 not in ref.reference
    assert ref.sha256 == digest
    assert ref.content_bytes == len(content.encode("utf-8"))
    assert ref.optimizer == "diffs"
    assert ref.compatibility_version == "1.0.0"

    fetched = store.get("tenant-a", ref.reference)
    assert fetched.content == content
    assert fetched.ref.sha256 == digest
    assert fetched.ref.reference == ref.reference

    second = _put(store, "tenant-a", content)
    assert second.reference != ref.reference
    assert store.stats()["live"] == 2
    assert store.stats()["cipher"] == "hmac-sha256-ctr"


def test_cross_tenant_retrieval_is_rejected_and_audited():
    store = _store()
    ref = _put(store, "tenant-a", "tenant-a private content")

    with pytest.raises(RecoveryTenantMismatch):
        store.get("tenant-b", ref.reference)

    # The object is untouched and still readable by its owner.
    assert store.get("tenant-a", ref.reference).content == "tenant-a private content"
    events = store.audit.events()
    denied = [e for e in events if e.event == ACCESS_DENIED]
    assert denied and denied[0].tenant_id == "tenant-b"
    assert any(e.event == RETRIEVED and e.tenant_id == "tenant-a" for e in events)
    assert not any(e.event == RETRIEVED and e.tenant_id == "tenant-b" for e in events)


def test_unknown_reference_is_rejected_and_audited():
    store = _store()
    with pytest.raises(RecoveryNotFound):
        store.get("tenant-a", "rec_does_not_exist")
    assert any(e.event == ACCESS_DENIED for e in store.audit.events())


def test_expired_reference_is_rejected_and_purge_removes_it():
    now = [1000.0]
    store = _store(clock=lambda: now[0], default_ttl_seconds=60, max_ttl_seconds=120)
    ref = _put(store, "tenant-a", "short lived", ttl_seconds=30)
    assert ref.expires_at == 1030.0

    now[0] = 1031.0
    with pytest.raises(RecoveryExpired):
        store.get("tenant-a", ref.reference)
    assert any(e.event == EXPIRED for e in store.audit.events())
    assert store.stats()["live"] == 0
    # Detecting expiry deletes the object; it cannot be fetched again.
    assert store.stats()["entries"] == 0
    with pytest.raises(RecoveryNotFound):
        store.get("tenant-a", ref.reference)

    # The deletion pass sweeps objects that expired without being touched.
    sweeper = _put(store, "tenant-a", "sweep me", ttl_seconds=20)
    now[0] = 1060.0
    assert store.stats()["expired_pending"] == 1
    assert deletion_pass(store) == 1
    with pytest.raises(RecoveryNotFound):
        store.get("tenant-a", sweeper.reference)


def test_ttl_is_clamped_to_the_configured_maximum():
    store = _store(
        clock=lambda: 500.0, default_ttl_seconds=60, max_ttl_seconds=100
    )
    clamped = _put(store, "tenant-a", "clamped", ttl_seconds=10_000)
    assert clamped.expires_at == 600.0
    defaulted = _put(store, "tenant-a", "defaulted")
    assert defaulted.expires_at == 560.0
    with pytest.raises(ValueError):
        _put(store, "tenant-a", "bad ttl", ttl_seconds=0)


def test_object_over_the_configured_limit_is_rejected():
    store = _store(max_object_bytes=16)
    with pytest.raises(RecoveryObjectTooLarge):
        _put(store, "tenant-a", "x" * 17)
    assert store.stats()["entries"] == 0


# --- content never leaves the store through telemetry or audit -------------


def test_audit_and_telemetry_never_contain_raw_content():
    store = _store()
    ref = _put(store, "tenant-a", f"line with {CANARY} inside")
    fetched = store.get("tenant-a", ref.reference)

    surfaces = [
        json.dumps(fetched.as_telemetry()),
        json.dumps(store.stats()),
        json.dumps([event.as_dict() for event in store.audit.events()]),
        repr(store.audit.summarise()),
    ]
    for surface in surfaces:
        assert CANARY not in surface

    # Events carry only a non-reversible digest of the reference.
    assert any(e.event == STORED for e in store.audit.events())
    event = store.audit.events()[0]
    assert event.reference_digest == reference_digest(ref.reference)
    assert ref.reference not in json.dumps(event.as_dict())


# --- ciphers ----------------------------------------------------------------


def test_both_ciphers_round_trip_and_reject_tampering():
    ciphers: list[Any] = [HmacCtrCipher(KEY)]
    try:
        ciphers.append(AesGcmCipher(KEY))
    except ImportError:  # pragma: no cover - cryptography is installed here
        pass
    assert any(c.name == "hmac-sha256-ctr" for c in ciphers)

    for cipher in ciphers:
        aad = b"ref|tenant|sha"
        blob = cipher.encrypt(b"the original content", aad=aad)
        assert cipher.decrypt(blob, aad=aad) == b"the original content"
        # AAD binds the blob to its reference/tenant/hash.
        with pytest.raises(RecoveryCorrupt):
            cipher.decrypt(blob, aad=b"other|tenant|sha")
        tampered = blob[:-1] + bytes([blob[-1] ^ 0x01])
        with pytest.raises(RecoveryCorrupt):
            cipher.decrypt(tampered, aad=aad)


def test_store_detects_a_tampered_object_as_corrupt_and_hash_mismatch():
    store = _store(cipher=_TamperingCipher(cipher_for_key(KEY, prefer="hmac")))
    ref = _put(store, "tenant-a", "content that will not come back intact")
    with pytest.raises(RecoveryCorrupt):
        store.get("tenant-a", ref.reference)
    assert any(e.event == CORRUPT for e in store.audit.events())


def test_key_parsing_precedence_and_fail_closed_when_missing():
    hex_key = "ab" * 32
    assert parse_key(hex_key) == bytes.fromhex(hex_key)
    b64_key = base64.urlsafe_b64encode(KEY).decode("ascii").rstrip("=")
    assert parse_key(b64_key) == KEY
    with pytest.raises(RecoveryKeyMissing):
        parse_key("too-short")

    assert load_recovery_key({"SABIROUTE_RECOVERY_KEY": hex_key}) == bytes.fromhex(hex_key)
    derived = load_recovery_key({"SABIROUTE_ADMIN_KEY": ADMIN_KEY})
    assert derived is not None and len(derived) == 32
    assert load_recovery_key({}) is None

    with pytest.raises(RecoveryKeyMissing):
        cipher_from_env({})
    assert cipher_for_key(KEY, prefer="hmac").name == "hmac-sha256-ctr"
    assert cipher_for_key(KEY).name in ("aes-256-gcm", "hmac-sha256-ctr")


# --- run_with_recovery: the compress -> recover path -----------------------


def test_lossy_transform_is_blocked_when_recovery_is_disabled_or_failing():
    # Recovery disabled: lossy optimizer returns the original, untouched.
    disabled = run_with_recovery(
        DiffCompactor(), ctx("diff"), DIFF_TEXT, store=None, tenant_id="tenant-a"
    )
    assert disabled.applied is False
    assert disabled.content == DIFF_TEXT
    assert disabled.metadata["recovery_failure"] == "disabled"

    # Lossless optimizers still run with recovery disabled.
    padded_json = json.dumps({"a": 1, "b": [1, 2, 3], "text": "hello world"}, indent=8)
    lossless = run_with_recovery(
        JsonCompactor(), ctx("json"), padded_json, store=None, tenant_id=None
    )
    assert lossless.applied is True
    assert lossless.content != padded_json

    # Storage failure prevents the lossy transform: fail to original.
    failed = run_with_recovery(
        DiffCompactor(),
        ctx("diff"),
        DIFF_TEXT,
        store=_FailingStore(),
        tenant_id="tenant-a",
    )
    assert failed.applied is False
    assert failed.content == DIFF_TEXT
    assert failed.metadata["recovery_failure"] == "storage"
    assert failed.metadata["recovery_reason"] == RecoveryStorageError.code

    # Lossy without a tenant is refused: an untagged object cannot be isolated.
    store = _store()
    no_tenant = run_with_recovery(
        DiffCompactor(), ctx("diff"), DIFF_TEXT, store=store, tenant_id=None
    )
    assert no_tenant.applied is False
    assert no_tenant.content == DIFF_TEXT
    assert no_tenant.metadata["recovery_failure"] == "tenant_required"
    assert store.stats()["entries"] == 0

    # Non-string content is returned unchanged by the lossy path.
    payload = {"a": 1}
    non_text = run_with_recovery(
        DiffCompactor(), ctx("diff"), payload, store=store, tenant_id="tenant-a"
    )
    assert non_text.applied is False
    assert non_text.content is payload
    assert store.stats()["entries"] == 0


def test_lossy_transform_stores_the_recoverable_original():
    store = _store()
    result = run_with_recovery(
        DiffCompactor(),
        ctx("diff"),
        DIFF_TEXT,
        store=store,
        tenant_id="tenant-a",
        ttl_seconds=600,
    )
    assert result.applied is True
    assert CANARY not in result.content
    recovery = result.metadata["recovery"]
    assert recovery["reference"].startswith("rec_")
    assert recovery["sha256"] == hashlib.sha256(DIFF_TEXT.encode("utf-8")).hexdigest()
    assert recovery["content_bytes"] == len(DIFF_TEXT.encode("utf-8"))
    assert recovery["compatibility_version"] == DiffCompactor.recovery_compatibility_version

    stored = store.get("tenant-a", recovery["reference"])
    assert stored.content == DIFF_TEXT
    assert hashlib.sha256(stored.content.encode("utf-8")).hexdigest() == recovery["sha256"]
    # Another tenant cannot fetch it.
    with pytest.raises(RecoveryTenantMismatch):
        store.get("tenant-b", recovery["reference"])
    # The object is visible in stats, but its content never is.
    stats = store.stats()
    assert stats["live"] == 1
    assert stats["bytes_live"] == recovery["content_bytes"]
    assert CANARY not in json.dumps(stats)
    assert CANARY not in json.dumps(stored.as_telemetry())


def test_lossy_transform_declined_deletes_the_unreferenced_object():
    store = _store()
    prose = "this is not a diff at all"
    result = run_with_recovery(
        DiffCompactor(), ctx("diff"), prose, store=store, tenant_id="tenant-a"
    )
    assert result.applied is False
    assert result.content == prose
    assert result.metadata["recovery_failure"] == "not_applied"
    assert store.stats()["entries"] == 0


# --- admin-authenticated routes --------------------------------------------


def _app_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    store: Any | None = None,
    settings: ContextIntelligenceSettings | None = None,
) -> TestClient:
    config = make_config()
    context_settings = settings or config.context_intelligence.model_copy(
        update={"enabled": True}
    )
    config = config.model_copy(
        update={
            "deferred_features": DeferredFeaturesSettings(scie=True),
            "context_intelligence": context_settings,
        }
    )
    state = build_gateway_state(
        config=config, client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    app = create_app(state=state)
    if store is not None:
        app.state.recovery_store = store
    return TestClient(app)


def test_recovery_routes_require_admin_auth(monkeypatch):
    store = _store()
    ref = _put(store, "tenant-a", "protected content")
    with _app_client(monkeypatch, store=store) as client:
        assert client.get("/internal/context/recovery/stats").status_code == 401
        assert (
            client.post(
                "/internal/context/recovery/retrieve",
                json={"reference": ref.reference, "tenant_id": "tenant-a"},
            ).status_code
            == 401
        )
        assert client.post("/internal/context/recovery/purge").status_code == 401
        assert (
            client.delete(
                f"/internal/context/recovery/{ref.reference}", params={"tenant_id": "tenant-a"}
            ).status_code
            == 401
        )


def test_recovery_routes_retrieve_stats_purge_and_delete(monkeypatch):
    now = [1000.0]
    store = _store(clock=lambda: now[0], default_ttl_seconds=60, max_ttl_seconds=120)
    ref = _put(store, "tenant-a", f"recover me {CANARY}")
    with _app_client(monkeypatch, store=store) as client:
        stats = client.get("/internal/context/recovery/stats", headers=HEADERS)
        assert stats.status_code == 200
        body = stats.json()
        assert body["stats"]["live"] == 1
        assert body["config"] is not None
        assert body["audit"] is not None
        assert CANARY not in stats.text

        retrieved = client.post(
            "/internal/context/recovery/retrieve",
            json={"reference": ref.reference, "tenant_id": "tenant-a"},
            headers=HEADERS,
        )
        assert retrieved.status_code == 200
        payload = retrieved.json()
        assert payload["content"] == f"recover me {CANARY}"
        assert payload["reference"] == ref.reference
        assert payload["sha256"] == ref.sha256

        cross = client.post(
            "/internal/context/recovery/retrieve",
            json={"reference": ref.reference, "tenant_id": "tenant-b"},
            headers=HEADERS,
        )
        assert cross.status_code == 403
        assert cross.json() == {"error": "scie_recovery_tenant_mismatch"}

        missing = client.post(
            "/internal/context/recovery/retrieve",
            json={"reference": "rec_unknown", "tenant_id": "tenant-a"},
            headers=HEADERS,
        )
        assert missing.status_code == 404
        assert missing.json() == {"error": "scie_recovery_not_found"}

        extra = client.post(
            "/internal/context/recovery/retrieve",
            json={"reference": ref.reference, "tenant_id": "tenant-a", "bogus": 1},
            headers=HEADERS,
        )
        assert extra.status_code == 422

        deleted = client.delete(
            f"/internal/context/recovery/{ref.reference}",
            params={"tenant_id": "tenant-a"},
            headers=HEADERS,
        )
        assert deleted.status_code == 200
        assert deleted.json() == {"deleted": True}

        expired_ref = _put(store, "tenant-a", "expires soon", ttl_seconds=10)
        now[0] = 2000.0
        purged = client.post("/internal/context/recovery/purge", headers=HEADERS)
        assert purged.status_code == 200
        assert purged.json() == {"removed": 1}
        after = client.post(
            "/internal/context/recovery/retrieve",
            json={"reference": expired_ref.reference, "tenant_id": "tenant-a"},
            headers=HEADERS,
        )
        assert after.status_code == 404


def test_recovery_routes_report_503_when_disabled(monkeypatch):
    settings = ContextIntelligenceSettings.model_validate(
        {"enabled": True, "mode": "observe", "recovery": {"enabled": False}}
    )
    with _app_client(monkeypatch, settings=settings) as client:
        response = client.get("/internal/context/recovery/stats", headers=HEADERS)
    assert response.status_code == 503
    assert response.json() == {"error": "scie_recovery_disabled"}


# --- PR #290 review fixes: persistent backends, disabled gating, quotas -----


class _FakePipeline:
    """Buffered MULTI/EXEC pipeline: all commands apply or none do."""

    def __init__(self, client: _FakeRedis) -> None:
        self._client = client
        self._ops: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def hset(self, *args: Any, **kwargs: Any) -> _FakePipeline:
        self._ops.append(("hset", args, kwargs))
        return self

    def sadd(self, *args: Any, **kwargs: Any) -> _FakePipeline:
        self._ops.append(("sadd", args, kwargs))
        return self

    def execute(self) -> list[bool]:
        client = self._client
        with client._lock:
            for name, _, _ in self._ops:
                client._fail_if_configured(name)
            for name, args, kwargs in self._ops:
                getattr(client, name)(*args, **kwargs)
            self._ops = []
        return [True]


class _FakeRedis:
    """Thread-safe synchronous subset of redis.Redis used by the tests.

    Supports keys with PX expiry, hashes, sets, lists, strings, a
    MULTI/EXEC pipeline, the three EVAL scripts used by ``RedisRecoveryStore``
    (release, renew, guarded insert) and one-shot per-command stalls/failures
    for deterministic concurrency tests.
    """

    pipeline_enabled = True

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.hashes: dict[str, dict[str, str]] = {}
        self.sets: dict[str, set[str]] = {}
        self.lists: dict[str, list[str]] = {}
        self.strings: dict[str, str] = {}
        self.expiries: dict[str, float] = {}
        self.fail_on: set[str] = set()
        self.stall: dict[str, tuple[float, threading.Event | None]] = {}

    def _fail_if_configured(self, name: str) -> None:
        if name in self.fail_on:
            raise ConnectionError(f"redis {name} failed")

    def _maybe_stall(self, name: str) -> None:
        entry = self.stall.pop(name, None)
        if entry is None:
            return
        seconds, started = entry
        if started is not None:
            started.set()
        time.sleep(seconds)

    def _live_get(self, key: str) -> str | None:
        """Caller holds ``_lock``."""

        deadline = self.expiries.get(key)
        if deadline is not None and time.monotonic() >= deadline:
            self.strings.pop(key, None)
            self.expiries.pop(key, None)
            return None
        return self.strings.get(key)

    def hset(self, key: str, mapping: dict[str, str] | None = None) -> None:
        self._fail_if_configured("hset")
        with self._lock:
            self.hashes[key] = dict(mapping or {})

    def hgetall(self, key: str) -> dict[str, str]:
        with self._lock:
            return dict(self.hashes.get(key, {}))

    def sadd(self, key: str, value: str) -> None:
        self._fail_if_configured("sadd")
        with self._lock:
            self.sets.setdefault(key, set()).add(value)

    def srem(self, key: str, value: str) -> None:
        with self._lock:
            self.sets.get(key, set()).discard(value)

    def smembers(self, key: str) -> set[str]:
        self._maybe_stall("smembers")
        with self._lock:
            return set(self.sets.get(key, set()))

    def delete(self, *keys: str) -> int:
        removed = 0
        with self._lock:
            for key in keys:
                hit = False
                if key in self.hashes:
                    del self.hashes[key]
                    hit = True
                if key in self.sets:
                    del self.sets[key]
                    hit = True
                if key in self.lists:
                    del self.lists[key]
                    hit = True
                if key in self.strings:
                    del self.strings[key]
                    hit = True
                if key in self.expiries:
                    del self.expiries[key]
                    hit = True
                if hit:
                    removed += 1
        return removed

    def set(
        self, key: str, value: str, nx: bool = False, px: int | None = None
    ) -> bool | None:
        self._fail_if_configured("set")
        with self._lock:
            if nx and self._live_get(key) is not None:
                return None
            self.strings[key] = value
            if px is not None:
                self.expiries[key] = time.monotonic() + px / 1000.0
            else:
                self.expiries.pop(key, None)
            return True

    def get(self, key: str) -> str | None:
        with self._lock:
            return self._live_get(key)

    def pexpire(self, key: str, milliseconds: int) -> bool:
        with self._lock:
            if self._live_get(key) is None:
                return False
            self.expiries[key] = time.monotonic() + milliseconds / 1000.0
            return True

    def lpush(self, key: str, value: str) -> int:
        self._fail_if_configured("lpush")
        with self._lock:
            self.lists.setdefault(key, []).insert(0, value)
            return len(self.lists[key])

    def ltrim(self, key: str, start: int, stop: int) -> bool:
        with self._lock:
            items = self.lists.get(key, [])
            self.lists[key] = (
                items[start : stop + 1] if stop >= 0 else items[start:]
            )
            return True

    def lrange(self, key: str, start: int, stop: int) -> list[str]:
        with self._lock:
            items = self.lists.get(key, [])
            return list(items[start : stop + 1]) if stop >= 0 else list(items[start:])

    def pipeline(self, transaction: bool = True) -> _FakePipeline | None:
        del transaction
        if not self.pipeline_enabled:
            return None
        return _FakePipeline(self)

    def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> Any:
        keys = list(keys_and_args[:numkeys])
        args = list(keys_and_args[numkeys:])
        if "PEXPIRE" in script:
            token, ttl = str(args[0]), int(args[1])
            with self._lock:
                if self._live_get(keys[0]) != token:
                    return 0
                self.expiries[keys[0]] = time.monotonic() + ttl / 1000.0
                return 1
        if "SADD" in script and "HSET" in script:
            # Guards: lock key, index key, object key; args: token, ref, pairs.
            token, reference = str(args[0]), str(args[1])
            self._maybe_stall("guarded_insert")
            with self._lock:
                if self._live_get(keys[0]) != token:
                    return 0
            self.sadd(keys[1], reference)
            mapping = {
                str(args[index]): str(args[index + 1])
                for index in range(2, len(args), 2)
            }
            self.hset(keys[2], mapping=mapping)
            return 1
        if "DEL" in script:
            token = str(args[0])
            with self._lock:
                if self._live_get(keys[0]) != token:
                    return 0
                self.strings.pop(keys[0], None)
                self.expiries.pop(keys[0], None)
                return 1
        raise NotImplementedError(script)


class _NoPipelineRedis(_FakeRedis):
    """Client without MULTI/EXEC or EVAL: exercises the rollback fallback."""

    pipeline_enabled = False
    eval = None  # type: ignore[assignment]


def test_file_store_persists_objects_with_strict_permissions(tmp_path):
    directory = tmp_path / "recovery"
    cipher = cipher_for_key(KEY, prefer="hmac")
    store = FileRecoveryStore(directory, cipher)
    content = f"persisted locally {CANARY}"
    ref = _put(store, "tenant-a", content)

    assert store.stats()["backend"] == "filesystem"
    assert directory.stat().st_mode & 0o777 == 0o700
    files = list(directory.glob("rec_*.json"))
    assert len(files) == 1
    assert files[0].stat().st_mode & 0o777 == 0o600
    # Encrypted at rest: the file never contains the plaintext.
    assert CANARY not in files[0].read_text(encoding="utf-8")

    # "Restart": a fresh instance over the same directory finds the object.
    reopened = FileRecoveryStore(directory, cipher_for_key(KEY, prefer="hmac"))
    fetched = reopened.get("tenant-a", ref.reference)
    assert fetched.content == content
    with pytest.raises(RecoveryTenantMismatch):
        reopened.get("tenant-b", ref.reference)
    assert reopened.delete("tenant-a", ref.reference) is True
    assert list(directory.glob("rec_*.json")) == []

    # Expiry persists too: a reopened store sweeps the expired object.
    now = [1000.0]
    timed = FileRecoveryStore(directory, cipher, clock=lambda: now[0])
    expired_ref = _put(timed, "tenant-a", "expires", ttl_seconds=10)
    now[0] = 1020.0
    re_reopened = FileRecoveryStore(directory, cipher, clock=lambda: now[0])
    assert re_reopened.stats()["expired_pending"] == 1
    assert deletion_pass(re_reopened) == 1
    with pytest.raises(RecoveryNotFound):
        re_reopened.get("tenant-a", expired_ref.reference)


def test_postgres_store_survives_restart_and_enforces_tenancy(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'recovery.db'}")
    first = PostgresRecoveryStore(engine, cipher_for_key(KEY, prefer="hmac"))
    content = f"durable content {CANARY}"
    ref = _put(first, "tenant-a", content)
    assert first.stats()["backend"] == "postgres"

    # "Restart": a brand-new store instance over the same database file and
    # a fresh cipher object still returns the original.
    second = PostgresRecoveryStore(engine, cipher_for_key(KEY, prefer="hmac"))
    assert second.stats()["live"] == 1
    assert second.get("tenant-a", ref.reference).content == content
    with pytest.raises(RecoveryTenantMismatch):
        second.get("tenant-b", ref.reference)

    # The database holds ciphertext, never the plaintext; the in-memory
    # backend shares nothing with it.
    with engine.connect() as connection:
        raw = connection.execute(
            text("select ciphertext from sabiroute_recovery_objects")
        ).scalar_one()
    assert CANARY.encode("utf-8") not in bytes(raw)
    assert LocalRecoveryStore(cipher_for_key(KEY, prefer="hmac")).stats()["live"] == 0

    # TTL and deletion pass are enforced by the durable store as well.
    now = [1000.0]
    timed = PostgresRecoveryStore(
        engine, cipher_for_key(KEY, prefer="hmac"), clock=lambda: now[0]
    )
    short = _put(timed, "tenant-a", "short lived", ttl_seconds=10)
    now[0] = 1020.0
    assert deletion_pass(timed) == 1
    with pytest.raises(RecoveryNotFound):
        timed.get("tenant-a", short.reference)
    assert second.delete("tenant-a", ref.reference) is True
    assert second.stats()["entries"] == 0


def test_redis_store_persists_objects_across_instances():
    client = _FakeRedis()
    cipher = cipher_for_key(KEY, prefer="hmac")
    store = RedisRecoveryStore(client, cipher)
    content = f"durable in redis {CANARY}"
    ref = _put(store, "tenant-a", content)
    assert store.stats()["backend"] == "redis"
    # Ciphertext only in Redis.
    assert CANARY not in json.dumps(client.hashes)

    # "Restart": a fresh store instance sharing the Redis connection reads it.
    reopened = RedisRecoveryStore(client, cipher_for_key(KEY, prefer="hmac"))
    assert reopened.get("tenant-a", ref.reference).content == content
    with pytest.raises(RecoveryTenantMismatch):
        reopened.get("tenant-b", ref.reference)

    now = [1000.0]
    timed = RedisRecoveryStore(
        client, cipher_for_key(KEY, prefer="hmac"), clock=lambda: now[0]
    )
    expiring = _put(timed, "tenant-a", "short lived", ttl_seconds=10)
    now[0] = 1020.0
    assert timed.stats()["expired_pending"] == 1
    assert deletion_pass(timed) == 1
    with pytest.raises(RecoveryNotFound):
        timed.get("tenant-a", expiring.reference)

    assert reopened.delete("tenant-a", ref.reference) is True
    assert reopened.stats()["entries"] == 0


def _settings_with_recovery(backend: str, directory: Any | None = None) -> Any:
    recovery: dict[str, Any] = {"enabled": True, "backend": backend}
    if directory is not None:
        recovery["local_path"] = str(directory)
    return ContextIntelligenceSettings.model_validate(
        {"enabled": True, "mode": "observe", "recovery": recovery}
    )


def test_recovery_store_resolves_configured_backend_and_fails_closed(tmp_path):
    env = {"SABIROUTE_RECOVERY_KEY": "ab" * 32}
    engine = create_engine(f"sqlite:///{tmp_path / 'factory.db'}")

    postgres = build_recovery_store(
        _settings_with_recovery("postgres"), engine=engine, env=env
    )
    assert isinstance(postgres, PostgresRecoveryStore)
    assert postgres.stats()["backend"] == "postgres"

    local_dir = tmp_path / "local-recovery"
    local = build_recovery_store(
        _settings_with_recovery("local", local_dir), env=env
    )
    assert isinstance(local, FileRecoveryStore)
    assert local.directory == local_dir
    assert local.stats()["backend"] == "filesystem"

    client = _FakeRedis()
    redis_store = build_recovery_store(
        _settings_with_recovery("redis"), redis_client=client, env=env
    )
    assert isinstance(redis_store, RedisRecoveryStore)
    assert redis_store.stats()["backend"] == "redis"

    # Fail closed: never silently a different backend, never in-memory local.
    with pytest.raises(RecoveryBackendUnavailable):
        build_recovery_store(_settings_with_recovery("postgres"), env=env)
    with pytest.raises(RecoveryBackendUnavailable):
        build_recovery_store(_settings_with_recovery("redis"), env=env)
    with pytest.raises(RecoveryBackendUnavailable):
        build_recovery_store(_settings_with_recovery("object_storage"), env=env)
    # Missing key fails before any backend is built.
    with pytest.raises(RecoveryKeyMissing):
        build_recovery_store(_settings_with_recovery("local", local_dir), env={})


def test_recovery_routes_resolve_configured_backend_and_fail_closed(
    monkeypatch, tmp_path
):
    engine = create_engine(f"sqlite:///{tmp_path / 'routes.db'}")
    monkeypatch.setenv("SABIROUTE_RECOVERY_KEY", "cd" * 32)

    pg_settings = _settings_with_recovery("postgres")
    with _app_client(monkeypatch, settings=pg_settings) as client:
        client.app.state.recovery_engine = engine
        response = client.get("/internal/context/recovery/stats", headers=HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["stats"]["backend"] == "postgres"
    assert body["config"]["backend"] == "postgres"

    # postgres configured but no engine available -> named unavailable, not local.
    with _app_client(monkeypatch, settings=_settings_with_recovery("postgres")) as c:
        missing_engine = c.get("/internal/context/recovery/stats", headers=HEADERS)
    assert missing_engine.status_code == 503
    assert missing_engine.json() == {"error": "scie_recovery_backend_unavailable"}

    # object_storage is not available in this build.
    with _app_client(monkeypatch, settings=_settings_with_recovery("object_storage")) as c:
        unavailable = c.get("/internal/context/recovery/stats", headers=HEADERS)
    assert unavailable.status_code == 503
    assert unavailable.json() == {"error": "scie_recovery_backend_unavailable"}

    # redis configured but no client wired.
    with _app_client(monkeypatch, settings=_settings_with_recovery("redis")) as c:
        no_redis = c.get("/internal/context/recovery/stats", headers=HEADERS)
    assert no_redis.status_code == 503
    assert no_redis.json() == {"error": "scie_recovery_backend_unavailable"}


def test_disabled_recovery_rejects_explicit_and_cached_stores(monkeypatch):
    store = _store()
    ref = _put(store, "tenant-a", "protected content")
    disabled = _settings_with_recovery("local")
    disabled = ContextIntelligenceSettings.model_validate(
        {
            "enabled": True,
            "mode": "observe",
            "recovery": {"enabled": False, "backend": "local"},
        }
    )
    with _app_client(monkeypatch, store=store, settings=disabled) as client:
        # Even with stores bolted onto app.state, disabled means disabled.
        client.app.state._scie_recovery_store = store
        stats = client.get("/internal/context/recovery/stats", headers=HEADERS)
        assert stats.status_code == 503
        assert stats.json() == {"error": "scie_recovery_disabled"}
        retrieve = client.post(
            "/internal/context/recovery/retrieve",
            json={"reference": ref.reference, "tenant_id": "tenant-a"},
            headers=HEADERS,
        )
        assert retrieve.status_code == 503
        assert retrieve.json() == {"error": "scie_recovery_disabled"}
        purge = client.post("/internal/context/recovery/purge", headers=HEADERS)
        assert purge.status_code == 503
        delete = client.delete(
            f"/internal/context/recovery/{ref.reference}",
            params={"tenant_id": "tenant-a"},
            headers=HEADERS,
        )
        assert delete.status_code == 503
    # The explicit store still holds the object untouched.
    assert store.get("tenant-a", ref.reference).content == "protected content"

    # When recovery IS enabled the explicit store is honoured.
    enabled = _settings_with_recovery("local")
    with _app_client(monkeypatch, store=store, settings=enabled) as client:
        ok = client.get("/internal/context/recovery/stats", headers=HEADERS)
    assert ok.status_code == 200
    assert ok.json()["stats"]["backend"] == "local"


def test_per_tenant_quota_keeps_one_tenant_from_blocking_another():
    # Global cap of 2 entries; the default per-tenant quota is 2 // 4 -> 1.
    store = _store(max_entries=2)
    first = _put(store, "tenant-a", "a-one")
    with pytest.raises(RecoveryTenantQuotaExceeded):
        _put(store, "tenant-a", "a-two")
    # Tenant A filling its quota does not deny tenant B's first store.
    second = _put(store, "tenant-b", "b-one")
    assert store.get("tenant-a", first.reference).content == "a-one"
    assert store.get("tenant-b", second.reference).content == "b-one"
    assert store.stats()["max_tenant_entries"] == 1
    assert any(
        event.as_dict().get("reason") == "tenant_quota_entries"
        and event.as_dict().get("outcome") == "rejected"
        for event in store.audit.events()
    )

    # Explicit per-tenant byte quota: A cannot consume more than its share.
    tight = _store(
        max_entries=10, max_bytes=100_000, max_tenant_entries=10, max_tenant_bytes=64
    )
    _put(tight, "tenant-a", "x" * 40)
    with pytest.raises(RecoveryTenantQuotaExceeded):
        _put(tight, "tenant-a", "y" * 25)
    _put(tight, "tenant-b", "y" * 60)
    assert tight.stats()["live"] == 2


# --- PR #290 re-review: atomic redis, shared quotas, cipher ring, durable audit


def test_redis_put_is_atomic_and_never_leaves_an_unindexed_object():
    for client in (_FakeRedis(), _NoPipelineRedis()):
        store = RedisRecoveryStore(client, cipher_for_key(KEY, prefer="hmac"))
        client.fail_on = {"sadd"}
        with pytest.raises(RecoveryStorageError):
            _put(store, "tenant-a", f"atomic {CANARY}")
        client.fail_on = set()
        # Neither the object hash nor an index entry survives the failed put.
        assert not any(
            key.startswith(f"{DEFAULT_PREFIX}obj:") for key in client.hashes
        )
        assert client.smembers(f"{DEFAULT_PREFIX}index") == set()
        assert store.stats()["entries"] == 0
        assert store.purge_expired() == 0
        # A later put succeeds and is indexed, visible to stats and purge.
        ref = _put(store, "tenant-a", "after the failed put", ttl_seconds=10)
        assert store.stats()["entries"] == 1
        assert store.get("tenant-a", ref.reference).content == "after the failed put"


def test_shared_file_store_instances_cannot_exceed_tenant_quota(tmp_path):
    directory = tmp_path / "recovery"
    cipher = cipher_for_key(KEY, prefer="hmac")
    options = {"max_entries": 100, "max_tenant_entries": 2}
    stores = [FileRecoveryStore(directory, cipher, **options) for _ in range(4)]
    barrier = threading.Barrier(4)
    successes: list[int] = []
    rejections: list[int] = []
    lock = threading.Lock()

    def attempt(index: int) -> None:
        barrier.wait()
        try:
            stores[index].put(
                "tenant-a",
                f"shared-file-{index}",
                optimizer="diffs",
                optimizer_version="1.0.0",
                compatibility_version="1.0.0",
            )
        except RecoveryTenantQuotaExceeded:
            with lock:
                rejections.append(index)
        else:
            with lock:
                successes.append(index)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(attempt, index) for index in range(4)]
        for future in futures:
            future.result()
    assert len(successes) == 2
    assert len(rejections) == 2
    fresh = FileRecoveryStore(directory, cipher, **options)
    assert fresh.stats()["live"] == 2
    # Tenant B is unaffected by tenant A's quota.
    _put(fresh, "tenant-b", "b-content")
    assert fresh.stats()["live"] == 3


def test_shared_postgres_store_instances_cannot_exceed_tenant_quota(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'shared.db'}")
    options = {"max_entries": 100, "max_tenant_entries": 2}
    stores = [
        PostgresRecoveryStore(engine, cipher_for_key(KEY, prefer="hmac"), **options)
        for _ in range(3)
    ]
    barrier = threading.Barrier(4)
    successes: list[str] = []
    rejections: list[int] = []
    lock = threading.Lock()

    def attempt(index: int) -> None:
        barrier.wait()
        try:
            ref = stores[index % 3].put(
                "tenant-a",
                f"shared-pg-{index}",
                optimizer="diffs",
                optimizer_version="1.0.0",
                compatibility_version="1.0.0",
            )
        except RecoveryTenantQuotaExceeded:
            with lock:
                rejections.append(index)
        else:
            with lock:
                successes.append(ref.reference)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(attempt, index) for index in range(4)]
        for future in futures:
            future.result()
    assert len(successes) == 2
    assert len(rejections) == 2
    fresh = PostgresRecoveryStore(engine, cipher_for_key(KEY, prefer="hmac"))
    assert fresh.stats()["live"] == 2
    # Audit history is durable and shared: a fresh instance after a restart
    # sees the events recorded by every store instance.
    events = fresh.audit.events()
    assert sum(
        1 for e in events if e.event == STORED and e.outcome == "ok"
    ) == 2
    assert sum(
        1 for e in events if e.event == STORED and e.outcome == "rejected"
    ) == 2
    assert stores[1].audit.summarise()["by_event"][STORED] == 4
    assert fresh.get("tenant-a", successes[0]).content.startswith("shared-pg-")
    assert any(e.event == RETRIEVED for e in fresh.audit.events())


def test_shared_redis_store_instances_cannot_exceed_tenant_quota():
    client = _FakeRedis()
    cipher = cipher_for_key(KEY, prefer="hmac")
    options = {"max_entries": 100, "max_tenant_entries": 2}
    stores = [RedisRecoveryStore(client, cipher, **options) for _ in range(4)]
    barrier = threading.Barrier(4)
    successes: list[int] = []
    rejections: list[int] = []
    lock = threading.Lock()

    def attempt(index: int) -> None:
        barrier.wait()
        try:
            stores[index].put(
                "tenant-a",
                f"shared-redis-{index}",
                optimizer="diffs",
                optimizer_version="1.0.0",
                compatibility_version="1.0.0",
            )
        except RecoveryTenantQuotaExceeded:
            with lock:
                rejections.append(index)
        else:
            with lock:
                successes.append(index)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(attempt, index) for index in range(4)]
        for future in futures:
            future.result()
    assert len(successes) == 2
    assert len(rejections) == 2
    assert stores[0].stats()["live"] == 2
    # The cross-instance lock is released after each put.
    assert f"{DEFAULT_PREFIX}putlock" not in client.strings
    _put(stores[3], "tenant-b", "b-content")
    assert stores[1].stats()["live"] == 3


def test_persistent_backends_share_durable_audit_history(tmp_path):
    cipher = cipher_for_key(KEY, prefer="hmac")
    # Filesystem: restart and sibling instance both see the audit log.
    directory = tmp_path / "recovery"
    writer = FileRecoveryStore(directory, cipher)
    ref = _put(writer, "tenant-a", f"audit file {CANARY}")
    assert writer.get("tenant-a", ref.reference).content == f"audit file {CANARY}"
    restarted = FileRecoveryStore(directory, cipher_for_key(KEY, prefer="hmac"))
    assert [e.event for e in restarted.audit.events()] == [STORED, RETRIEVED]
    assert writer.audit.events() == restarted.audit.events()
    audit_path = directory / "audit.jsonl"
    assert audit_path.stat().st_mode & 0o777 == 0o600
    assert CANARY not in audit_path.read_text(encoding="utf-8")
    restarted.delete("tenant-a", ref.reference)
    assert any(e.event == DELETED for e in writer.audit.events())

    # Redis: sibling instance and a fresh instance see the same history.
    client = _FakeRedis()
    first = RedisRecoveryStore(client, cipher)
    redis_ref = _put(first, "tenant-a", "audit redis")
    first.get("tenant-a", redis_ref.reference)
    sibling = RedisRecoveryStore(client, cipher_for_key(KEY, prefer="hmac"))
    assert [e.event for e in sibling.audit.events()] == [STORED, RETRIEVED]
    assert first.audit.summarise() == sibling.audit.summarise()
    bounded = RedisRecoveryStore(
        client,
        cipher,
        audit=RedisRecoveryAuditSink(client, prefix="bounded:", max_events=3),
    )
    for index in range(5):
        _put(bounded, "tenant-a", f"bounded {index}")
    assert len(bounded.audit.events()) == 3

    # Local in-memory store keeps its audit in memory only.
    local = LocalRecoveryStore(cipher)
    _put(local, "tenant-a", "local only")
    assert len(local.audit.events()) == 1
    other_local = LocalRecoveryStore(cipher)
    assert other_local.audit.events() == ()


def test_objects_stay_readable_when_cipher_selection_changes(tmp_path, monkeypatch):
    stored_text = f"cipher independent {CANARY}"
    default_cipher = cipher_for_key(KEY)
    fallback_cipher = cipher_for_key(KEY, prefer="hmac")
    assert fallback_cipher.name == "hmac-sha256-ctr"

    # Written by a default worker, read by a worker on the stdlib fallback.
    directory = tmp_path / "default-written"
    writer = FileRecoveryStore(directory, default_cipher)
    ref = _put(writer, "tenant-a", stored_text)
    reader = FileRecoveryStore(directory, fallback_cipher)
    assert reader.get("tenant-a", ref.reference).content == stored_text

    # Written by the fallback cipher, read by a default worker.
    directory2 = tmp_path / "fallback-written"
    writer2 = FileRecoveryStore(directory2, fallback_cipher)
    ref2 = _put(writer2, "tenant-a", stored_text)
    reader2 = FileRecoveryStore(directory2, cipher_for_key(KEY))
    assert reader2.get("tenant-a", ref2.reference).content == stored_text

    # Same cross-selection read through the Postgres and Redis backends.
    engine = create_engine(f"sqlite:///{tmp_path / 'cipher.db'}")
    pg_ref = _put(PostgresRecoveryStore(engine, default_cipher), "tenant-a", stored_text)
    pg_reader = PostgresRecoveryStore(engine, fallback_cipher)
    assert pg_reader.get("tenant-a", pg_ref.reference).content == stored_text
    client = _FakeRedis()
    redis_ref = _put(RedisRecoveryStore(client, default_cipher), "tenant-a", stored_text)
    redis_reader = RedisRecoveryStore(client, fallback_cipher)
    assert redis_reader.get("tenant-a", redis_ref.reference).content == stored_text

    # A blob whose algorithm is unavailable fails clearly, naming it.
    if importlib.util.find_spec("cryptography") is not None:
        aes_blob = AesGcmCipher(KEY).encrypt(b"aes-only content", aad=b"aad")
        import sabiroute.context_intelligence.recovery.crypto as crypto_module

        class _UnavailableAes:
            version_byte = 1

            def __init__(self, *args: Any, **kwargs: Any) -> None:
                raise ImportError("cryptography is not installed")

        monkeypatch.setattr(crypto_module, "AesGcmCipher", _UnavailableAes)
        disabled = cipher_for_key(KEY, prefer="hmac")
        with pytest.raises(RecoveryCorrupt) as excinfo:
            disabled.decrypt(aes_blob, aad=b"aad")
        assert "aes-256-gcm" in str(excinfo.value)


def _slow_put_race(
    client: _FakeRedis, store_a: Any, store_b: Any
) -> dict[str, Any]:
    """A's quota read stalls past the lease; B starts once A is stalled."""

    started = threading.Event()
    client.stall["smembers"] = (0.15, started)
    results: dict[str, Any] = {}

    def run(name: str, store: Any) -> None:
        try:
            results[name] = store.put(
                "tenant-a",
                f"payload-{name}",
                optimizer="diffs",
                optimizer_version="1.0.0",
                compatibility_version="1.0.0",
            )
        except Exception as exc:  # noqa: BLE001 - recorded for assertions
            results[name] = exc

    def run_b() -> None:
        started.wait(2.0)
        time.sleep(0.02)
        run("b", store_b)

    thread_a = threading.Thread(target=run, args=("a", store_a))
    thread_b = threading.Thread(target=run_b)
    thread_a.start()
    thread_b.start()
    thread_a.join(5.0)
    thread_b.join(5.0)
    assert not thread_a.is_alive() and not thread_b.is_alive()
    return results


def test_redis_put_lease_is_renewed_while_a_slow_put_is_in_flight():
    client = _FakeRedis()
    cipher = cipher_for_key(KEY, prefer="hmac")
    options = {"max_entries": 100, "max_tenant_entries": 1, "put_lock_ttl_ms": 50}
    store_a = RedisRecoveryStore(client, cipher, **options)
    store_b = RedisRecoveryStore(client, cipher, **options)

    results = _slow_put_race(client, store_a, store_b)

    # A's 50 ms lease was renewed across its 150 ms stall, so B waited and
    # was refused by the quota: exactly one object exists.
    assert not isinstance(results.get("a"), Exception)
    assert isinstance(results.get("b"), RecoveryTenantQuotaExceeded)
    assert store_a.stats()["live"] == 1
    assert f"{DEFAULT_PREFIX}putlock" not in client.strings


def test_redis_put_fences_a_holder_whose_lease_expired():
    client = _FakeRedis()
    cipher = cipher_for_key(KEY, prefer="hmac")
    store_a = RedisRecoveryStore(
        client,
        cipher,
        max_entries=100,
        max_tenant_entries=1,
        put_lock_ttl_ms=50,
        put_lock_renew=False,
    )
    store_b = RedisRecoveryStore(
        client, cipher, max_entries=100, max_tenant_entries=1
    )

    results = _slow_put_race(client, store_a, store_b)

    # B took over A's expired lease and legitimately inserted; A's stale
    # lease cannot insert behind it (fenced), re-checks the quota and is
    # refused. Exactly one object exists and it is B's.
    assert not isinstance(results.get("b"), Exception)
    assert isinstance(results.get("a"), RecoveryTenantQuotaExceeded)
    stats = store_b.stats()
    assert stats["live"] == 1
    rows = store_b._rows()
    assert len(rows) == 1
    assert store_b.get("tenant-a", rows[0].ref.reference).content == "payload-b"
    assert f"{DEFAULT_PREFIX}putlock" not in client.strings


def test_file_audit_sink_serializes_append_and_trim_across_instances(tmp_path):
    directory = tmp_path / "recovery"
    sink_a = FileRecoveryAuditSink(directory, max_events=2)
    sink_b = FileRecoveryAuditSink(directory, max_events=2)
    # Prefill past the trim threshold so the next record trims.
    for index in range(6):
        sink_a.record(STORED, tenant_id=f"prefill-{index}", outcome="ok")
    assert len(sink_a.events()) == 2

    # Simulate another worker being mid-append+trim by holding the shared
    # audit lock: a sibling instance's record must block, not lose its event.
    lock_fd = os.open(directory / ".audit.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        done = threading.Event()
        recorded: list[Any] = []

        def sibling_record() -> None:
            recorded.append(
                sink_b.record(STORED, tenant_id="sibling-concurrent", outcome="ok")
            )
            done.set()

        thread = threading.Thread(target=sibling_record)
        thread.start()
        time.sleep(0.15)
        assert not done.is_set()  # blocked on the cross-process audit lock
        # Reading the file directly (not via the sink, which would block on
        # the lock this test is holding) shows the sibling event is not yet
        # appended.
        raw = (directory / "audit.jsonl").read_text(encoding="utf-8")
        assert "sibling-concurrent" not in raw
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
    finally:
        os.close(lock_fd)
    thread.join(2.0)
    assert done.is_set()
    sink_a.record(STORED, tenant_id="after-trim", outcome="ok")
    final = sink_b.events()
    assert [e.tenant_id for e in final] == ["sibling-concurrent", "after-trim"]
    assert recorded[0].tenant_id == "sibling-concurrent"


def test_file_audit_sink_concurrent_records_are_never_lost_in_trim(tmp_path):
    directory = tmp_path / "recovery"
    sinks = [FileRecoveryAuditSink(directory, max_events=4) for _ in range(4)]
    acknowledged: list[Any] = []
    lock = threading.Lock()
    errors: list[BaseException] = []

    def worker(worker_id: int) -> None:
        sink = sinks[worker_id % 4]
        try:
            for index in range(12):
                entry = sink.record(
                    STORED,
                    tenant_id=f"w{worker_id}-{index}",
                    outcome="ok",
                )
                with lock:
                    acknowledged.append(entry)
        except BaseException as exc:  # noqa: BLE001 - surfaced below
            with lock:
                errors.append(exc)

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(worker, worker_id) for worker_id in range(8)]
        for future in futures:
            future.result()
    assert not errors
    assert len(acknowledged) == 96
    final = sinks[0].events()
    assert len(final) == 4
    assert len({e.tenant_id for e in final}) == 4
    known = {(e.tenant_id, e.recorded_at) for e in acknowledged}
    assert all((e.tenant_id, e.recorded_at) in known for e in final)
    # Records made after the concurrent phase are never lost by a late trim:
    # the newest max_events (4) are exactly the four sequential final records.
    sinks[1].record(STORED, tenant_id="final-0", outcome="ok")
    sinks[2].record(STORED, tenant_id="final-1", outcome="ok")
    sinks[0].record(STORED, tenant_id="final-2", outcome="ok")
    sinks[3].record(STORED, tenant_id="final-3", outcome="ok")
    assert [e.tenant_id for e in sinks[3].events()] == [
        "final-0",
        "final-1",
        "final-2",
        "final-3",
    ]
