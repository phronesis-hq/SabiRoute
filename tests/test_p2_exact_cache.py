"""P-2 slice 1 (phase 51) — exact-match cache: inspectable and clearable.

The exact layer itself is TBR-12 (``tests/test_tbr12_response_cache.py``).
This file covers what P-2 adds on top of it, per
``docs/planning/parking-lot/P-2_semantic_caching.md`` §3 and §4:

* ``GET /admin/cache`` lists entries by key digest, deployment, hits and age,
  and never returns a cached body or a prompt.
* ``DELETE /admin/cache`` clears every entry, and the next request misses.
* A hit carries the original request id, so a cached answer is traceable to
  the request that produced it.
* The semantic layer does not exist yet: nothing here can produce a
  ``semantic`` hit, and the header vocabulary stays ``hit``/``miss``/``bypass``.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
    with_deferred_features,
)
from fastapi.testclient import TestClient

from sabiroute.cache.response_cache import (
    CACHE_HEADER,
    ResponseCache,
    ResponseCachePolicy,
)
from sabiroute.config.models import ResponseCacheSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "test-admin-p2-cache-secret"
ORIGINAL_REQUEST_HEADER = "X-SabiRoute-Cache-Original-Request"


# ---------------------------------------------------------------------------
# Cache object
# ---------------------------------------------------------------------------


def test_list_entries_reports_digest_hits_and_age_but_no_body() -> None:
    """§3: the index is inspectable; the stored response is the only payload."""
    cache = ResponseCache(ResponseCachePolicy(enabled=True))
    cache.put("a" * 64, {"choices": [{"message": {"content": "secret"}}]}, "primary")
    cache.get("a" * 64)
    cache.get("a" * 64)

    rows = cache.list_entries()
    assert len(rows) == 1
    row = rows[0]
    assert row["key"] == "a" * 12
    assert row["deployment"] == "primary"
    assert row["hits"] == 2
    assert row["age_seconds"] >= 0
    # No body, no prompt, no full key.
    assert "secret" not in repr(rows)
    assert "a" * 64 not in repr(rows)


def test_clear_drops_every_entry_and_reports_the_count() -> None:
    cache = ResponseCache(ResponseCachePolicy(enabled=True))
    for key in ("a", "b", "c"):
        cache.put(key, {"choices": []}, "primary")
    assert cache.clear() == 3
    assert cache.list_entries() == []
    assert cache.status()["entries"] == 0
    assert cache.get("a") is None


def test_clear_on_empty_cache_is_zero() -> None:
    cache = ResponseCache(ResponseCachePolicy(enabled=True))
    assert cache.clear() == 0


def test_disabled_cache_lists_nothing() -> None:
    cache = ResponseCache(ResponseCachePolicy(enabled=False))
    cache.put("k", {"choices": []}, "primary")
    assert cache.list_entries() == []


# ---------------------------------------------------------------------------
# Gateway path
# ---------------------------------------------------------------------------


def _config(*, enabled: bool) -> Any:
    config = make_config()
    priced = [
        entry.model_copy(
            update={
                "input_cost_per_million_tokens": Decimal("1"),
                "output_cost_per_million_tokens": Decimal("2"),
            }
        )
        for entry in config.model_list
    ]
    return with_deferred_features(
        config.model_copy(
            update={
                "model_list": priced,
                "response_cache": ResponseCacheSettings(enabled=enabled),
            }
        ),
        admin_extensions=True,
    )


def _app(monkeypatch: pytest.MonkeyPatch, *, enabled: bool) -> Any:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    client = StubLiteLLMClient()
    state = build_gateway_state(
        config=_config(enabled=enabled), client=client, key_store=InMemoryApiKeyStore()
    )
    key = provision_test_key(state)
    app = create_app(state=state)
    app.state.stub_client = client
    app.state.test_key = key
    return app


def _body() -> dict[str, Any]:
    return {
        "model": "primary",
        "messages": [{"role": "user", "content": "hello"}],
    }


def test_admin_lists_entries_after_a_miss(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        assert client.post("/v1/chat/completions", json=_body()).status_code == 200
        listed = client.get("/admin/cache", headers={"Authorization": f"Bearer {ADMIN_KEY}"})
    assert listed.status_code == 200
    entries = listed.json()["entries"]
    assert len(entries) == 1
    assert entries[0]["deployment"] == "primary"
    assert entries[0]["hits"] == 0
    assert entries[0]["request_id"]
    # The admin surface never returns a cached body.
    assert "hello" not in listed.text


def test_admin_clear_forces_the_next_request_to_miss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        first = client.post("/v1/chat/completions", json=_body())
        assert first.headers[CACHE_HEADER] == "miss"
        cleared = client.delete("/admin/cache", headers={"Authorization": f"Bearer {ADMIN_KEY}"})
        assert cleared.status_code == 200
        assert cleared.json()["cleared"] == 1
        after = client.post("/v1/chat/completions", json=_body())
    assert after.headers[CACHE_HEADER] == "miss"
    # Two upstream calls: the clear really dropped the entry.
    assert app.state.stub_client.calls == ["primary", "primary"]


def test_hit_carries_the_original_request_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """§4: a hit is traceable to the request that produced the stored answer."""
    app = _app(monkeypatch, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        first = client.post("/v1/chat/completions", json=_body())
        second = client.post("/v1/chat/completions", json=_body())
    assert first.headers[CACHE_HEADER] == "miss"
    assert second.headers[CACHE_HEADER] == "hit"
    original = second.headers[ORIGINAL_REQUEST_HEADER]
    assert original
    # The hit's own request id is different: the header names the original.
    assert second.headers.get("X-Request-Id") != original


def test_admin_cache_routes_require_the_admin_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        assert client.get("/admin/cache").status_code in (401, 403)
        assert client.delete("/admin/cache").status_code in (401, 403)


def test_admin_cache_is_503_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch, enabled=False)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        listed = client.get("/admin/cache", headers={"Authorization": f"Bearer {ADMIN_KEY}"})
    assert listed.status_code == 503
    assert listed.json()["detail"]["error"]["type"] == "cache_unavailable"


def test_no_semantic_hit_is_possible_in_slice_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """§2: the semantic layer is a separate flag and does not exist yet."""
    app = _app(monkeypatch, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        client.post("/v1/chat/completions", json=_body())
        near = client.post(
            "/v1/chat/completions",
            json={
                "model": "primary",
                "messages": [{"role": "user", "content": "hello!"}],
            },
        )
    # A near-identical prompt is a miss, never a semantic hit.
    assert near.headers[CACHE_HEADER] == "miss"
    assert app.state.stub_client.calls == ["primary", "primary"]
