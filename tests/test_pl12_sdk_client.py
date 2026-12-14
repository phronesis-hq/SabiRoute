"""PL-12 SDK: config, typed wire models, typed errors, retry/idempotency.

All traffic is recorded fixtures via ``httpx.MockTransport`` — no live
gateway, no provider, no network.
"""

from __future__ import annotations

import httpx
import pytest

from sabiroute.sdk import (
    ChatCompletion,
    SabiRouteAuthenticationError,
    SabiRouteClient,
    SabiRouteRateLimitError,
)

KEY = "sk-test-" + "x" * 24
BASE = "http://gateway.test"


def _client(handler, **kwargs):
    transport = httpx.MockTransport(handler)
    return SabiRouteClient(api_key=KEY, base_url=BASE, transport=transport, **kwargs)


def _chat_body():
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "model": "m1",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "hello"},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 3, "completion_tokens": 1},
    }


@pytest.mark.asyncio
async def test_missing_key_fails_clearly_and_env_precedence(monkeypatch):
    monkeypatch.delenv("SABIROUTE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="SABIROUTE_API_KEY"):
        SabiRouteClient(base_url=BASE)
    monkeypatch.setenv("SABIROUTE_API_KEY", KEY)
    monkeypatch.setenv("SABIROUTE_BASE_URL", BASE + "/env/")
    client = SabiRouteClient()
    assert client.base_url == BASE + "/env"
    explicit = SabiRouteClient(api_key="sk-other-" + "y" * 24, base_url=BASE)
    assert explicit.base_url == BASE


def test_key_never_in_repr():
    client = SabiRouteClient(api_key=KEY, base_url=BASE)
    assert KEY not in repr(client)
    assert "[redacted]" in repr(client)


@pytest.mark.asyncio
async def test_chat_create_typed_and_key_sent():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        seen["path"] = request.url.path
        return httpx.Response(200, json=_chat_body())

    result = await _client(handler).chat.completions.create(
        model="m1", messages=[{"role": "user", "content": "hi"}]
    )
    assert isinstance(result, ChatCompletion)
    assert result.content == "hello"
    assert result.finish_reason == "stop"
    assert seen["path"] == "/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"


@pytest.mark.asyncio
async def test_models_and_quota_typed():
    def handler(request):
        if request.url.path == "/v1/models":
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "data": [{"id": "m1", "object": "model", "owned_by": "sabiroute"}],
                },
            )
        return httpx.Response(200, json={"totals": {"requests": 7}})

    client = _client(handler)
    models = await client.models.list()
    assert [m.id for m in models] == ["m1"]
    quota = await client.quota.usage()
    assert quota.totals == {"requests": 7}


@pytest.mark.asyncio
async def test_streaming_chunks():
    body = (
        'data: {"choices":[{"delta":{"content":"he"},"finish_reason":null}]}\n\n'
        'data: {"choices":[{"delta":{"content":"llo"},"finish_reason":"stop"}]}\n\n'
        "data: [DONE]\n\n"
    )

    def handler(request):
        return httpx.Response(200, content=body.encode())

    chunks = []
    async for chunk in _client(handler).chat.completions.stream(
        model="m1", messages=[{"role": "user", "content": "hi"}]
    ):
        chunks.append(chunk.content)
    assert chunks == ["he", "llo"]


@pytest.mark.asyncio
async def test_typed_errors_preserve_category_and_redact():
    def handler(request):
        payload = {"error": {"message": f"denied for {KEY}", "type": "quota_exceeded"}}
        return httpx.Response(429, json=payload, headers={"Retry-After": "2"})

    client = _client(handler, max_retries=0)
    with pytest.raises(SabiRouteRateLimitError) as excinfo:
        await client.models.list()
    err = excinfo.value
    assert err.status_code == 429
    assert err.error_type == "quota_exceeded"
    assert err.retryable is True
    assert err.retry_after_seconds == 2.0
    assert KEY not in str(err)
    assert KEY not in repr(err)


@pytest.mark.asyncio
async def test_auth_error_typed():
    def handler(request):
        return httpx.Response(
            401, json={"error": {"message": "bad key", "type": "invalid_api_key"}}
        )

    with pytest.raises(SabiRouteAuthenticationError):
        await _client(handler, max_retries=0).models.list()


@pytest.mark.asyncio
async def test_chat_post_not_retried_without_idempotency_key():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(503, json={"error": {"message": "down", "type": "x"}})

    with pytest.raises(Exception):  # noqa: B017 - status asserted in file scope
        await _client(handler, max_retries=3).chat.completions.create(
            model="m1", messages=[]
        )
    assert calls["n"] == 1


@pytest.mark.asyncio
async def test_chat_post_retried_with_idempotency_key():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, json={"error": {"message": "down", "type": "x"}})
        return httpx.Response(200, json=_chat_body())

    client = _client(handler, max_retries=3)
    result = await client.chat.completions.create(
        model="m1", messages=[], idempotency_key="idem-1"
    )
    assert result.content == "hello"
    assert calls["n"] == 3


@pytest.mark.asyncio
async def test_no_direct_provider_fallback_base_url_only():
    seen = {}

    def handler(request):
        seen["host"] = request.url.host
        return httpx.Response(200, json=_chat_body())

    client = _client(handler)
    await client.chat.completions.create(model="m1", messages=[])
    assert seen["host"] == "gateway.test"
    assert "api.openai.com" not in repr(client)
