"""Async ``SabiRouteClient`` over ``httpx`` (PL12-T1-01..04, T2, T5).

Boundaries honoured here:

* key from constructor or ``SABIROUTE_API_KEY`` env only; never in repr/logs;
* no direct provider calls, no local routing, no local fallback;
* chat POST is retried only when the caller supplies an idempotency key
  (PL12-T2-03); GETs retry on retryable statuses with ``Retry-After``;
* gateway denials surface as typed errors with the status category intact.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from .errors import (
    SabiRouteConnectionError,
    SabiRouteError,
    SabiRouteTimeoutError,
    error_for_status,
    redact,
)
from .models import ChatCompletion, ChatCompletionChunk, Model, QuotaUsage

_ENV_KEY = "SABIROUTE_API_KEY"
_ENV_BASE_URL = "SABIROUTE_BASE_URL"
_RETRYABLE_STATUSES = frozenset({408, 409, 429, 500, 502, 503, 504})


def _parse_retry_after(headers: httpx.Headers) -> float | None:
    raw = headers.get("retry-after")
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        return None
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _gateway_message(payload: Any) -> tuple[str, str | None]:
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            etype = error.get("type")
            return (
                message if isinstance(message, str) else "SabiRoute gateway error.",
                etype if isinstance(etype, str) else None,
            )
        detail = payload.get("detail")
        if isinstance(detail, str):
            return detail, None
    return "SabiRoute gateway error.", None


class _Completions:
    """``chat.completions.create/.stream`` — the frozen wire shape."""

    def __init__(self, client: SabiRouteClient) -> None:
        self._client = client

    async def create(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        stream: bool = False,
        idempotency_key: str | None = None,
        **extra: Any,
    ) -> ChatCompletion:
        if stream:
            raise ValueError(
                "create(stream=True) is not supported: use "
                "chat.completions.stream(...) to consume an SSE response."
            )
        payload: dict[str, Any] = {"model": model, "messages": messages, **extra}
        data = await self._client._request_json(
            "POST",
            "/v1/chat/completions",
            payload,
            idempotency_key=idempotency_key,
        )
        return ChatCompletion.from_wire(data)

    async def stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        idempotency_key: str | None = None,
        **extra: Any,
    ) -> AsyncIterator[ChatCompletionChunk]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            **extra,
        }
        chunks = self._client._stream_chunks(
            "/v1/chat/completions", payload, idempotency_key=idempotency_key
        )
        try:
            async for chunk in chunks:
                yield chunk
        finally:
            # PL12-T5-02: an abandoned/cancelled stream must close the
            # underlying response deterministically, not on GC.
            _aclose = getattr(chunks, "aclose", None)
            if _aclose is not None:
                await _aclose()


class _ChatNamespace:
    def __init__(self, client: SabiRouteClient) -> None:
        self.completions = _Completions(client)


class _Models:
    def __init__(self, client: SabiRouteClient) -> None:
        self._client = client

    async def list(self) -> list[Model]:
        data = await self._client._request_json("GET", "/v1/models", None)
        rows = data.get("data") if isinstance(data, dict) else None
        out: list[Model] = []
        for row in rows or []:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                out.append(
                    Model(
                        id=row["id"],
                        object=row.get("object", "model"),
                        owned_by=row.get("owned_by"),
                    )
                )
        return out


class _Quota:
    def __init__(self, client: SabiRouteClient) -> None:
        self._client = client

    async def usage(self, *, admin: bool = True) -> QuotaUsage:
        """Usage totals. ``/admin/usage`` requires the admin credential.

        ``admin=False`` is refused rather than silently downgraded: the
        gateway exposes usage only on the admin surface, so a non-admin
        read has no honest wire mapping.
        """
        if not admin:
            raise ValueError(
                "quota.usage(admin=False) is unsupported: usage is served "
                "only by the admin surface (/admin/usage)."
            )
        data = await self._client._request_json("GET", "/admin/usage", None)
        return QuotaUsage.from_wire(data)


class SabiRouteClient:
    """Typed async client for the frozen gateway wire contract."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 30.0,
        max_retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        key = api_key or os.environ.get(_ENV_KEY)
        if not key:
            raise ValueError(
                "SabiRouteClient requires an API key: pass api_key= or set "
                f"{_ENV_KEY}."
            )
        self._api_key = key
        resolved_base = base_url or os.environ.get(_ENV_BASE_URL) or "http://127.0.0.1:8000"
        self.base_url = resolved_base.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self._transport = transport
        self.chat = _ChatNamespace(self)
        self.models = _Models(self)
        self.quota = _Quota(self)

    def __repr__(self) -> str:
        return f"SabiRouteClient(base_url={self.base_url!r}, api_key='[redacted]')"

    async def __aenter__(self) -> SabiRouteClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    def _headers(self, idempotency_key: str | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _http_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            transport=self._transport,
        )

    def _sleep_for(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return float(min(retry_after, 30.0))
        return float(min(0.5 * (2**attempt) + random.uniform(0, 0.1), 30.0))

    async def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None,
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        # PL12-T2-03: a non-idempotent POST is never retried.
        may_retry = method == "GET" or idempotency_key is not None
        attempts = (self.max_retries + 1) if may_retry else 1
        last_error: SabiRouteError | None = None
        for attempt in range(attempts):
            try:
                async with self._http_client() as http:
                    response = await http.request(
                        method,
                        path,
                        json=payload,
                        headers=self._headers(idempotency_key),
                    )
            except httpx.TimeoutException as exc:
                last_error = SabiRouteTimeoutError(
                    redact(f"Request timed out: {exc}", self._api_key)
                )
                if attempt + 1 >= attempts:
                    raise last_error from None
                await asyncio.sleep(self._sleep_for(attempt, None))
                continue
            except httpx.ConnectError as exc:
                last_error = SabiRouteConnectionError(
                    redact(f"Could not reach gateway: {exc}", self._api_key)
                )
                if attempt + 1 >= attempts:
                    raise last_error from None
                await asyncio.sleep(self._sleep_for(attempt, None))
                continue
            if response.status_code == 200:
                try:
                    data = response.json()
                except ValueError:
                    raise SabiRouteError(
                        "Gateway returned a non-JSON 200 response.",
                        status_code=200,
                    ) from None
                return data if isinstance(data, dict) else {}
            retry_after = _parse_retry_after(response.headers)
            message, etype = _gateway_message(self._safe_json(response))
            error = error_for_status(
                response.status_code,
                redact(message, self._api_key),
                etype,
                retry_after,
            )
            last_error = error
            if (
                attempt + 1 >= attempts
                or response.status_code not in _RETRYABLE_STATUSES
            ):
                raise error
            await asyncio.sleep(self._sleep_for(attempt, retry_after))
        assert last_error is not None  # pragma: no cover
        raise last_error

    @staticmethod
    def _safe_json(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return None

    async def _stream_chunks(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> AsyncIterator[ChatCompletionChunk]:
        try:
            async with self._http_client() as http:
                async with http.stream(
                    "POST",
                    path,
                    json=payload,
                    headers=self._headers(idempotency_key),
                ) as response:
                    if response.status_code != 200:
                        body = await response.aread()
                        message, etype = _gateway_message(
                            self._safe_json(
                                httpx.Response(response.status_code, content=body)
                            )
                        )
                        raise error_for_status(
                            response.status_code,
                            redact(message, self._api_key),
                            etype,
                            _parse_retry_after(response.headers),
                        )
                    async for line in response.aiter_lines():
                        line = line.strip()
                        if not line or line == "data: [DONE]":
                            continue
                        if line.startswith("data:"):
                            line = line[5:].strip()
                        try:
                            parsed = json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(parsed, dict):
                            yield ChatCompletionChunk.from_wire(parsed)
        except httpx.TimeoutException as exc:
            raise SabiRouteTimeoutError(
                redact(f"Stream timed out: {exc}", self._api_key)
            ) from None
        except httpx.ConnectError as exc:
            raise SabiRouteConnectionError(
                redact(f"Could not reach gateway: {exc}", self._api_key)
            ) from None
