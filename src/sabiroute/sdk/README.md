# SabiRoute Python SDK (`sabiroute.sdk`)

Typed async client for the frozen SabiRoute HTTP wire contract. The SDK is a
client of the gateway, never a parallel router: it performs no local routing
decisions, no direct provider calls, and no fallback of its own.

## Install

The SDK ships inside the `sabiroute` wheel (see the PL12-T3 decision record in
`docs/planning/plugins/PL-12_PYTHON_SDK_BUILD_SPEC.md` §10):

```bash
pip install sabiroute
```

## Quick start

```python
import asyncio

from sabiroute.sdk import SabiRouteClient


async def main() -> None:
    async with SabiRouteClient() as client:  # key from SABIROUTE_API_KEY
        completion = await client.chat.completions.create(
            model="replace-with-a-gateway-model-id",
            messages=[{"role": "user", "content": "Hello"}],
            idempotency_key="unique-per-logical-request",  # enables safe POST retry
        )
        print(completion.content)

        async for chunk in client.chat.completions.stream(
            model="replace-with-a-gateway-model-id",
            messages=[{"role": "user", "content": "Hello"}],
        ):
            print(chunk.delta_text, end="")

        models = await client.models.list()
        quota = await client.quota.usage()


asyncio.run(main())
```

Configuration: `api_key=` / `SABIROUTE_API_KEY`, `base_url=` /
`SABIROUTE_BASE_URL` (default `http://127.0.0.1:8000`), `timeout=30.0`,
`max_retries=2`. The API key never appears in `repr()` output or error text.

## Retries and errors

- Chat POSTs are retried **only** when the caller supplies an
  `idempotency_key`; the gateway deduplicates replays (one provider execution
  per (tenant, key), TTL/size bounded — `src/sabiroute/idempotency.py`).
- GETs retry on retryable statuses (408, 409, 429, 500, 502, 503, 504),
  honouring `Retry-After`.
- Gateway denials surface as typed errors preserving the status category:
  `SabiRouteAuthenticationError`, `SabiRouteRateLimitError`,
  `SabiRouteAPIError`; transport failures are `SabiRouteTimeoutError` /
  `SabiRouteConnectionError` (both subclass `SabiRouteError`).

## Runnable example against a recorded fixture

The test suite exercises the full client surface against recorded gateway
fixtures with no live gateway or network:

```bash
python -m pytest tests/test_pl12_sdk_client.py \
    tests/test_pl12_t5_idempotency.py -q
```
