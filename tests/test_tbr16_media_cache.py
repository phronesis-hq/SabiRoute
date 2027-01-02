"""TBR-16 — content-addressed, tenant-scoped, off-by-default media cache.

Covers the spec's acceptance list: off by default, inline base64 only, a hit
re-verified against its digest, tenant isolation, both caps evicting, and an
admin surface that carries counts and never content.
"""

from __future__ import annotations

import base64
import time
from typing import Any

from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
    with_deferred_features,
)
from fastapi.testclient import TestClient

from sabiroute.cache.media_cache import (
    BYPASS_NO_MEDIA,
    BYPASS_TOO_LARGE,
    MediaCache,
    MediaCachePolicy,
    iter_inline_media,
    media_digest,
)
from sabiroute.config.models import MediaCacheSettings, ResponseCacheSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "test-admin-media-cache-secret"

#: A tiny, valid PNG header. Not a real image; the cache never decodes media,
#: it only hashes bytes, so the payload's meaning is irrelevant to every rule.
PNG = b"\x89PNG\r\n\x1a\n" + b"tbr16-fixture"


def _data_uri(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------


def test_disabled_cache_never_stores() -> None:
    """D-16-A: off by default means nothing is kept and nothing is served."""
    cache = MediaCache(MediaCachePolicy(enabled=False))
    assert cache.put(tenant_id="t1", project_id="t1", data=PNG) is None
    assert cache.get(tenant_id="t1", project_id="t1", digest=media_digest(PNG)) is None
    assert cache.status()["entries"] == 0


def test_same_tenant_same_bytes_is_one_entry() -> None:
    """Acceptance: same tenant, same bytes twice -> one stored asset."""
    cache = MediaCache(MediaCachePolicy(enabled=True))
    digest = cache.put(tenant_id="t1", project_id="t1", data=PNG)
    assert digest == media_digest(PNG)
    assert cache.get(tenant_id="t1", project_id="t1", digest=digest) == PNG
    assert cache.status()["entries"] == 1


def test_second_tenant_gets_its_own_entry() -> None:
    """D-16-C: identical bytes under another tenant are a separate entry."""
    cache = MediaCache(MediaCachePolicy(enabled=True))
    digest = cache.put(tenant_id="t1", project_id="t1", data=PNG)
    assert cache.get(tenant_id="t2", project_id="t2", digest=digest) is None
    cache.put(tenant_id="t2", project_id="t2", data=PNG)
    assert cache.status()["entries"] == 2


def test_tampered_entry_is_a_miss_never_served() -> None:
    """D-16-C: a hit must return bytes whose digest equals the key."""
    cache = MediaCache(MediaCachePolicy(enabled=True))
    digest = cache.put(tenant_id="t1", project_id="t1", data=PNG)
    # Reach into the store the way a corrupted or tampered entry would.
    key = next(iter(cache._entries))
    cache._entries[key] = type(cache._entries[key])(
        data=b"tampered", stored_at=cache._entries[key].stored_at
    )
    assert cache.get(tenant_id="t1", project_id="t1", digest=digest) is None
    assert cache.status()["entries"] == 0


def test_ttl_expiry_drops_entry() -> None:
    cache = MediaCache(MediaCachePolicy(enabled=True, ttl_seconds=0.01))
    digest = cache.put(tenant_id="t1", project_id="t1", data=PNG)
    assert cache.get(tenant_id="t1", project_id="t1", digest=digest) == PNG
    time.sleep(0.02)
    assert cache.get(tenant_id="t1", project_id="t1", digest=digest) is None
    assert cache.status()["expirations"] == 1


def test_entry_cap_evicts_oldest() -> None:
    cache = MediaCache(MediaCachePolicy(enabled=True, max_entries=2))
    for i in range(3):
        cache.put(tenant_id="t1", project_id="t1", data=PNG + bytes([i]))
    status = cache.status()
    assert status["entries"] == 2
    assert status["evictions"] == 1


def test_byte_cap_evicts_oldest() -> None:
    """Both caps evict; the byte cap is not advisory."""
    cache = MediaCache(
        MediaCachePolicy(enabled=True, max_entries=100, max_bytes_total=len(PNG) * 2)
    )
    for i in range(3):
        cache.put(tenant_id="t1", project_id="t1", data=PNG + bytes([i]))
    status = cache.status()
    assert status["bytes"] <= len(PNG) * 2
    assert status["evictions"] >= 1


def test_oversized_asset_is_a_bypass_not_a_store() -> None:
    cache = MediaCache(
        MediaCachePolicy(enabled=True, max_bytes_per_entry=len(PNG) - 1)
    )
    assert cache.put(tenant_id="t1", project_id="t1", data=PNG) is None
    assert cache.status()["bypasses"][BYPASS_TOO_LARGE] == 1


def test_status_carries_no_content_and_no_digest() -> None:
    """D-16-E: counts and ages only."""
    cache = MediaCache(MediaCachePolicy(enabled=True))
    digest = cache.put(tenant_id="t1", project_id="t1", data=PNG)
    status = cache.status()
    assert digest not in repr(status)
    assert base64.b64encode(PNG).decode("ascii") not in repr(status)
    assert "data" not in status


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


def test_only_inline_base64_is_extracted() -> None:
    """D-16-B: a hosted URL is never fetched, so it is never a candidate."""
    body = {
        "choices": [
            {
                "message": {
                    "content": [
                        {"type": "image_url", "image_url": {"url": _data_uri(PNG)}},
                        {
                            "type": "image_url",
                            "image_url": {"url": "https://example.test/a.png"},
                        },
                    ]
                }
            }
        ]
    }
    assert iter_inline_media(body) == [PNG]


def test_malformed_payload_is_skipped_not_raised() -> None:
    body = {"x": "data:image/png;base64,!!!not-base64!!!"}
    assert iter_inline_media(body) == []


def test_body_without_media_yields_nothing() -> None:
    assert iter_inline_media({"choices": [{"message": {"content": "hi"}}]}) == []


# ---------------------------------------------------------------------------
# Gateway and admin surface
# ---------------------------------------------------------------------------


def _config(*, enabled: bool) -> Any:
    """The text cache is on so ``/admin/cache/status`` answers 200.

    With the text cache off that route is a 503 by design (TBR-12), which
    would hide the media block this file is here to check.
    """
    config = make_config()
    return with_deferred_features(
        config.model_copy(
            update={
                "media_cache": MediaCacheSettings(enabled=enabled),
                "response_cache": ResponseCacheSettings(enabled=True),
            }
        ),
        admin_extensions=True,
    )


def _state(*, enabled: bool) -> Any:
    return build_gateway_state(
        config=_config(enabled=enabled),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )


def _app(monkeypatch: Any, *, enabled: bool) -> Any:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    state = _state(enabled=enabled)
    provision_test_key(state)
    return create_app(state=state)


def test_gateway_constructs_no_cache_when_disabled() -> None:
    assert _state(enabled=False).media_cache is None


def test_gateway_constructs_cache_when_enabled() -> None:
    cache = _state(enabled=True).media_cache
    assert cache is not None
    assert cache.enabled is True


def test_admin_status_reports_media_off_as_null(
    monkeypatch: Any,
) -> None:
    app = _app(monkeypatch, enabled=False)
    with TestClient(app) as client:
        body = client.get(
            "/admin/cache/status", headers={"Authorization": f"Bearer {ADMIN_KEY}"}
        ).json()
    assert body["media"] is None


def test_admin_status_reports_media_counts_only(
    monkeypatch: Any,
) -> None:
    app = _app(monkeypatch, enabled=True)
    with TestClient(app) as client:
        body = client.get(
            "/admin/cache/status", headers={"Authorization": f"Bearer {ADMIN_KEY}"}
        ).json()
    media = body["media"]
    assert media["enabled"] is True
    assert media["entries"] == 0
    assert "data" not in media
    assert base64.b64encode(PNG).decode("ascii") not in repr(media)


def test_no_media_response_records_a_bypass() -> None:
    """A response with no inline media is a bypass, not a miss."""
    cache = MediaCache(MediaCachePolicy(enabled=True))
    cache.record_bypass(BYPASS_NO_MEDIA)
    assert cache.status()["bypasses"][BYPASS_NO_MEDIA] == 1
