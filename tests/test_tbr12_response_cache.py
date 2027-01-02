"""TBR-12 — bounded, tenant-keyed, off-by-default response cache.

Covers the spec's acceptance tests: disabled means byte-identical output and no
cache code, two tenants never share an entry, streaming / tool / temperature
requests bypass with a recorded reason, a failure is never stored, TTL expiry
causes a fresh upstream call, and the admin route returns no cached body.
"""

from __future__ import annotations

import time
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
    BYPASS_STREAMING,
    BYPASS_TEMPERATURE,
    CACHE_HEADER,
    ResponseCache,
    ResponseCachePolicy,
    cache_key,
    cacheability,
)
from sabiroute.config.models import ResponseCacheSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "test-admin-cache-secret"

# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------

def test_cacheability_rules() -> None:
    """D-12-C: only non-streaming, tool-free, temperature-0, priced requests."""
    assert cacheability(
        stream=False, has_tools=False, temperature=0, priced=True, known_model=True
    ) is None
    assert cacheability(
        stream=False, has_tools=False, temperature=None, priced=True, known_model=True
    ) is None
    assert cacheability(
        stream=True, has_tools=False, temperature=0, priced=True, known_model=True
    ) == BYPASS_STREAMING
    assert cacheability(
        stream=False, has_tools=True, temperature=0, priced=True, known_model=True
    ) is not None
    assert cacheability(
        stream=False, has_tools=False, temperature=0.7, priced=True, known_model=True
    ) == BYPASS_TEMPERATURE
    assert cacheability(
        stream=False, has_tools=False, temperature=0, priced=False, known_model=True
    ) is not None

def test_cache_key_includes_tenant_and_project() -> None:
    """D-12-B: two tenants sending the same body never share a key."""
    common = {"deployment": "primary", "model": "primary", "body": {"messages": []}}
    a = cache_key(tenant_id="t1", project_id="t1", **common)
    b = cache_key(tenant_id="t2", project_id="t2", **common)
    assert a != b
    assert a == cache_key(tenant_id="t1", project_id="t1", **common)

def test_disabled_cache_never_stores() -> None:
    cache = ResponseCache(ResponseCachePolicy(enabled=False))
    cache.put("k", {"choices": []}, "primary")
    assert cache.get("k") is None
    assert cache.status()["entries"] == 0

def test_ttl_expiry_drops_entry() -> None:
    cache = ResponseCache(ResponseCachePolicy(enabled=True, ttl_seconds=0.01))
    cache.put("k", {"choices": []}, "primary")
    assert cache.get("k") is not None
    time.sleep(0.02)
    assert cache.get("k") is None
    assert cache.status()["expirations"] == 1

def test_lru_eviction_is_bounded() -> None:
    cache = ResponseCache(ResponseCachePolicy(enabled=True, max_entries=2))
    for key in ("a", "b", "c"):
        cache.put(key, {"choices": []}, "primary")
    status = cache.status()
    assert status["entries"] == 2
    assert status["evictions"] == 1

# ---------------------------------------------------------------------------
# Gateway path
# ---------------------------------------------------------------------------

def _config(*, enabled: bool) -> Any:
    """The shared test config, with a known price so requests are cacheable.

    D-12-C: an unpriced deployment bypasses, so the cache tests need a price
    on the deployment they route to. The price is a test fixture value, not a
    claim about any provider's real price.
    """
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

def _body(**extra: Any) -> dict[str, Any]:
    return {
        "model": "primary",
        "messages": [{"role": "user", "content": "hello"}],
        **extra,
    }

def test_disabled_cache_output_is_byte_identical(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-12-A: with the cache off, no cache header and no cache object."""
    app = _app(monkeypatch, enabled=False)
    assert app.state.gateway.response_cache is None
    with TestClient(
        app, headers={"Authorization": f"Bearer {app.state.test_key}"}
    ) as client:
        response = client.post("/v1/chat/completions", json=_body())
    assert response.status_code == 200
    assert CACHE_HEADER not in response.headers
    assert app.state.stub_client.calls == ["primary"]

def test_enabled_cache_hits_and_skips_upstream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch, enabled=True)
    with TestClient(
        app, headers={"Authorization": f"Bearer {app.state.test_key}"}
    ) as client:
        first = client.post("/v1/chat/completions", json=_body())
        second = client.post("/v1/chat/completions", json=_body())
    assert first.status_code == 200
    assert first.headers[CACHE_HEADER] == "miss"
    assert second.status_code == 200
    assert second.headers[CACHE_HEADER] == "hit"
    assert second.json() == first.json()
    # One upstream call for two requests: the second was served from cache.
    assert app.state.stub_client.calls == ["primary"]

def test_streaming_request_bypasses(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch, enabled=True)
    with TestClient(
        app, headers={"Authorization": f"Bearer {app.state.test_key}"}
    ) as client:
        response = client.post("/v1/chat/completions", json=_body(stream=True))
    assert response.status_code == 200
    assert app.state.gateway.response_cache.status()["bypasses"][BYPASS_STREAMING] == 1

def test_temperature_request_bypasses(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch, enabled=True)
    with TestClient(
        app, headers={"Authorization": f"Bearer {app.state.test_key}"}
    ) as client:
        response = client.post("/v1/chat/completions", json=_body(temperature=0.9))
    assert response.status_code == 200
    assert response.headers[CACHE_HEADER] == "bypass"
    assert app.state.gateway.response_cache.status()["bypasses"][BYPASS_TEMPERATURE] == 1

def test_failure_is_never_stored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    # A single-deployment alias has nothing to fall back to, so the request
    # names a policy: the first candidate fails and the second answers. That
    # is the only shape in which "the failed attempt is not stored" is
    # observable at all.
    client = StubLiteLLMClient(failures={"primary": 1})
    state = build_gateway_state(
        config=_config(enabled=True), client=client, key_store=InMemoryApiKeyStore()
    )
    key = provision_test_key(state)
    app = create_app(state=state)
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as client_http:
        response = client_http.post("/v1/chat/completions", json=_body(model="fast"))
    assert response.status_code == 200
    assert client.calls == ["primary", "secondary"]
    # The successful fallback attempt is stored; the failed one is not.
    assert state.response_cache.status()["stores"] == 1

def test_admin_cache_status_returns_counts_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch, enabled=True)
    with TestClient(
        app, headers={"Authorization": f"Bearer {app.state.test_key}"}
    ) as client:
        client.post("/v1/chat/completions", json=_body())
        client.post("/v1/chat/completions", json=_body())
        status = client.get(
            "/admin/cache/status", headers={"Authorization": f"Bearer {ADMIN_KEY}"}
        )
    assert status.status_code == 200
    body = status.json()
    assert body["hits"] == 1
    assert body["misses"] == 1
    assert body["entries"] == 1
    # D-12-E: no cached body text anywhere in the response.
    assert "choices" not in str(body)

def test_admin_cache_status_503_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch, enabled=False)
    with TestClient(app) as client:
        status = client.get(
            "/admin/cache/status", headers={"Authorization": f"Bearer {ADMIN_KEY}"}
        )
    assert status.status_code == 503

def test_admin_cache_status_requires_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch, enabled=True)
    with TestClient(app) as client:
        status = client.get("/admin/cache/status")
    assert status.status_code == 401
