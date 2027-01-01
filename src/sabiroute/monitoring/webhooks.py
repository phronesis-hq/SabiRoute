"""Signed event webhooks (FS-002).

Three named events are emitted from existing observation points and
delivered off the request path: a bounded in-memory queue drains to
operator-configured HTTPS receivers in a background task.

Two properties are load-bearing and are asserted by tests:

* ``emit`` only appends to a deque. It never performs I/O, so a slow or
  broken receiver cannot slow a model request.
* Overflow drops the *oldest* undelivered event and counts the drop. A
  silent drop would make the console's count a lie.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from ..config.models import WebhookEndpointConfig, WebhooksConfig
from ..security.outbound import pinned_async_httpx_transport, validate_outbound_url

logger = logging.getLogger(__name__)

REQUEST_FAILED = "request.failed"
BUDGET_EXHAUSTED = "budget.exhausted"
DEPLOYMENT_COOLDOWN = "deployment.cooldown"

#: Attempt outcomes, in the failure vocabulary of CLAUDE.md §7. ``unknown``
#: is never terminal: an unclassified transport error is ``network``.
DELIVERED = "delivered"
RETRYING = "retrying"
DEAD = "dead"


class WebhookConfigError(ValueError):
    """Raised when a receiver cannot be constructed from configuration."""


def signature_header(secret: str, body: bytes) -> str:
    """Return the ``X-SabiRoute-Signature`` value for ``body``.

    HMAC-SHA256 over the exact bytes sent, hex encoded, with the same
    ``sha256=`` prefix GitHub uses so an operator's existing verification
    code is reusable.
    """

    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def classify_status(status: int) -> str:
    """Classify a non-2xx response into the shared failure vocabulary."""

    return "http_4xx" if 400 <= status < 500 else "http_5xx"


def classify_exception(exc: BaseException) -> str:
    """Classify a transport exception. Never returns an unknown class."""

    if isinstance(exc, (httpx.TimeoutException, asyncio.TimeoutError)):
        return "timeout"
    return "network"


@dataclass(slots=True)
class PendingEvent:
    """One queued event, before delivery."""

    event: str
    payload: dict[str, Any]
    at: datetime


@dataclass(slots=True)
class DeliveryState:
    """Last observed delivery outcome for one (endpoint, event) pair."""

    event: str
    endpoint: str
    status: str = "pending"
    attempts: int = 0
    error_class: str | None = None
    last_at: datetime | None = None


@dataclass
class WebhookDispatcher:
    """Bounded queue plus background delivery worker.

    Constructed from :class:`WebhooksConfig`. ``enabled: false`` builds a
    dispatcher that records nothing, so a test can assert the disabled
    case by observing an empty snapshot.
    """

    config: WebhooksConfig
    _resolve_secret: Callable[[str], str | None] = field(
        default=lambda name: os.environ.get(name)
    )
    _send: Callable[[str, bytes, Mapping[str, str]], Any] | None = None
    _queue: deque[PendingEvent] = field(default_factory=deque)
    _wake: asyncio.Event | None = None
    _task: asyncio.Task[None] | None = None
    _deliveries: dict[tuple[str, str], DeliveryState] = field(default_factory=dict)
    _emitted: dict[str, int] = field(default_factory=dict)
    _delivered: dict[str, int] = field(default_factory=dict)
    _dropped: int = 0
    _closed: bool = False
    endpoints: tuple[WebhookEndpointConfig, ...] = ()
    retry_backoff_seconds: float = 0.0

    def __post_init__(self) -> None:
        self.endpoints = tuple(self.config.endpoints)
        for endpoint in self.endpoints:
            if self._resolve_secret(endpoint.secret_env) is None:
                # Fail at construction: a receiver whose secret is missing
                # would otherwise fail every delivery at request-settle time.
                raise WebhookConfigError(
                    f"Webhook endpoint {endpoint.name!r} names "
                    f"{endpoint.secret_env}, which is not set."
                )
            for event in endpoint.events:
                self._deliveries[(endpoint.name, event)] = DeliveryState(
                    event=event, endpoint=endpoint.name
                )

    @property
    def enabled(self) -> bool:
        return bool(self.config.enabled) and bool(self.endpoints)

    # -- emit (never blocks) -------------------------------------------

    def emit(self, event: str, **fields: Any) -> None:
        """Queue one event. Performs no I/O and never raises on overflow."""

        if not self.enabled or self._closed:
            return

        if not any(event in endpoint.events for endpoint in self.endpoints):
            return

        self._emitted[event] = self._emitted.get(event, 0) + 1
        payload: dict[str, Any] = {"event": event, "at": _now().isoformat()}
        payload.update({key: value for key, value in fields.items() if value is not None})

        if len(self._queue) >= self.config.queue_capacity:
            dropped = self._queue.popleft()
            self._dropped += 1
            logger.warning(
                "Webhook queue full; dropped the oldest %s event", dropped.event
            )

        self._queue.append(PendingEvent(event=event, payload=payload, at=_now()))

        if self._wake is not None:
            self._wake.set()

    # -- delivery -------------------------------------------------------

    def start(self) -> None:
        """Start the background worker. Idempotent; a no-op when disabled."""

        if not self.enabled or self._task is not None:
            return
        self._wake = asyncio.Event()
        self._task = asyncio.create_task(self._run(), name="sabiroute-webhooks")

    async def stop(self) -> None:
        """Stop the worker without draining: in-flight events are lost."""

        self._closed = True
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    async def _run(self) -> None:
        assert self._wake is not None
        while not self._closed:
            await self._wake.wait()
            self._wake.clear()
            await self.drain()

    async def drain(self) -> int:
        """Deliver every queued event once. Returns the number processed.

        Tests call this directly: delivery order stays deterministic and no
        background task is needed.
        """

        processed = 0
        while self._queue:
            pending = self._queue.popleft()
            for endpoint in self.endpoints:
                if pending.event not in endpoint.events:
                    continue
                await self._deliver(endpoint, pending)
            processed += 1
        return processed

    async def _deliver(
        self, endpoint: WebhookEndpointConfig, pending: PendingEvent
    ) -> None:
        state = self._deliveries[(endpoint.name, pending.event)]
        secret = self._resolve_secret(endpoint.secret_env) or ""
        body = json.dumps(pending.payload, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        headers = {
            "Content-Type": "application/json",
            "X-SabiRoute-Event": pending.event,
            "X-SabiRoute-Signature": signature_header(secret, body),
        }

        for attempt in range(1, self.config.max_attempts + 1):
            state.attempts = attempt
            state.last_at = _now()
            try:
                status = await self._post(endpoint.url, body, headers)
            except Exception as exc:  # noqa: BLE001 — every failure is classified
                state.status = RETRYING
                state.error_class = classify_exception(exc)
            else:
                if 200 <= status < 300:
                    state.status = DELIVERED
                    state.error_class = None
                    self._delivered[pending.event] = (
                        self._delivered.get(pending.event, 0) + 1
                    )
                    return
                state.status = RETRYING
                state.error_class = classify_status(status)

            if attempt < self.config.max_attempts and self.retry_backoff_seconds > 0:
                await asyncio.sleep(
                    min(self.retry_backoff_seconds * (2 ** (attempt - 1)), 8.0)
                )

        state.status = DEAD
        logger.warning(
            "Webhook %s delivery to %r is dead after %d attempts (%s)",
            pending.event,
            endpoint.name,
            state.attempts,
            state.error_class,
        )

    async def _post(self, url: str, body: bytes, headers: Mapping[str, str]) -> int:
        if self._send is not None:
            result = self._send(url, body, headers)
            if asyncio.iscoroutine(result):
                result = await result
            return int(result)

        validate_outbound_url(url, allowed_schemes=("https",))
        transport = pinned_async_httpx_transport(
            verify=True,
            trust_env=False,
        )
        async with httpx.AsyncClient(
            timeout=self.config.timeout_seconds,
            transport=transport,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.post(url, content=body, headers=dict(headers))
            return response.status_code

    # -- read surface ---------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        """Read-only delivery state for the console."""

        return {
            "enabled": self.enabled,
            "queue_depth": len(self._queue),
            "dropped": self._dropped,
            "emitted": dict(sorted(self._emitted.items())),
            "delivered": dict(sorted(self._delivered.items())),
            "endpoints": [
                {
                    "name": endpoint.name,
                    # The URL is operator configuration, not a credential;
                    # the secret is never read here.
                    "url": endpoint.url,
                    "events": list(endpoint.events),
                    "deliveries": [
                        {
                            "event": state.event,
                            "status": state.status,
                            "attempts": state.attempts,
                            "error_class": state.error_class,
                            "last_at": (
                                state.last_at.isoformat() if state.last_at else None
                            ),
                        }
                        for (name, _event), state in sorted(self._deliveries.items())
                        if name == endpoint.name
                    ],
                }
                for endpoint in self.endpoints
            ],
        }


def disabled_dispatcher() -> WebhookDispatcher:
    """A dispatcher that never delivers. Used outside a configured gateway."""

    return WebhookDispatcher(config=WebhooksConfig())


def _now() -> datetime:
    return datetime.now(UTC)


__all__ = [
    "BUDGET_EXHAUSTED",
    "DEAD",
    "DELIVERED",
    "DEPLOYMENT_COOLDOWN",
    "DeliveryState",
    "PendingEvent",
    "REQUEST_FAILED",
    "RETRYING",
    "WebhookConfigError",
    "WebhookDispatcher",
    "classify_exception",
    "classify_status",
    "disabled_dispatcher",
    "signature_header",
]
