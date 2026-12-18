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
import hashlib
import json
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.context_intelligence.compression import DiffCompactor, JsonCompactor
from sabiroute.context_intelligence.config import ContextIntelligenceSettings
from sabiroute.context_intelligence.contracts import OptimizationContext
from sabiroute.context_intelligence.recovery import (
    ACCESS_DENIED,
    CORRUPT,
    EXPIRED,
    RETRIEVED,
    STORED,
    AesGcmCipher,
    HmacCtrCipher,
    LocalRecoveryStore,
    RecoveryCorrupt,
    RecoveryExpired,
    RecoveryKeyMissing,
    RecoveryNotFound,
    RecoveryObjectTooLarge,
    RecoveryStorageError,
    RecoveryTenantMismatch,
    cipher_for_key,
    cipher_from_env,
    deletion_pass,
    load_recovery_key,
    parse_key,
    reference_digest,
    run_with_recovery,
)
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
) -> LocalRecoveryStore:
    kwargs: dict[str, Any] = {
        "default_ttl_seconds": default_ttl_seconds,
        "max_ttl_seconds": max_ttl_seconds,
        "max_object_bytes": max_object_bytes,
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
    if settings is not None:
        config = config.model_copy(update={"context_intelligence": settings})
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
        {"enabled": False, "mode": "observe", "recovery": {"enabled": False}}
    )
    with _app_client(monkeypatch, settings=settings) as client:
        response = client.get("/internal/context/recovery/stats", headers=HEADERS)
    assert response.status_code == 503
    assert response.json() == {"error": "scie_recovery_disabled"}
