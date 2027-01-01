"""TBR-15 slice 1 — the A2A server surface.

A2A is a *server* protocol: another agent asks this gateway to do work. That
makes every rule here an inbound one.

* **Off by default** (D-15-A). ``enabled: false`` registers no route, so an
  unconfigured gateway has no A2A surface at all rather than a disabled one.
* **The calling key's allowlist still applies** (D-15-B). A2A is a second
  door into the same routing table, not a way around it: a model outside the
  key's allowlist is a 403 ``model_not_allowed``, exactly as on
  ``/v1/chat/completions``.
* **The task store is bounded** (D-15-C). A 257th task evicts the oldest, and
  a task past its TTL is gone. An unbounded store is a memory leak with a
  protocol name.
* **The agent card advertises only what is configured** (D-15-D). It is built
  from the live registry, so it cannot claim a capability the gateway lacks.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..security.auth import require_client_key

#: Task states, in the order a task moves through them.
STATE_SUBMITTED = "submitted"
STATE_WORKING = "working"
STATE_COMPLETED = "completed"
STATE_FAILED = "failed"


class A2APeer(BaseModel):
    """SC-T8-10: one allowlisted outbound peer. URL is config, never input."""

    name: str
    base_url: str
    model_config = ConfigDict(extra="forbid", frozen=True)

class A2ASettings(BaseModel):
    """TBR-15 A2A config. Disabled by default (D-15-A).

    SC-T8-10 adds the outbound delegation allowlist: ``peers`` names
    the external agents a seat may delegate to. Same posture as ACP
    (D-15-E/F): the name is the only thing a caller supplies, the URL
    comes from config, and non-loopback/non-private peers are refused
    at startup (see :func:`validate_a2a_peers`).
    """

    enabled: bool = False
    max_tasks: int = Field(default=256, ge=1, le=10_000)
    task_ttl_seconds: float = Field(default=3600.0, gt=0)
    peers: list[A2APeer] = Field(default_factory=list)
    model_config = ConfigDict(extra="forbid", frozen=True)

def validate_a2a_peers(settings: A2ASettings) -> None:
    """Refuse a peer we would dial somewhere public (mirrors ACP D-15-F)."""
    from urllib.parse import urlparse

    from .acp import _is_private_host

    for peer in settings.peers:
        parsed = urlparse(peer.base_url)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError(
                f"A2A peer {peer.name!r} must be http or https, not "
                f"{parsed.scheme or 'empty'!r}."
            )
        host = parsed.hostname or ""
        if not _is_private_host(host):
            raise ValueError(
                f"Refusing A2A peer {peer.name!r} at {peer.base_url!r}: peers "
                "must be loopback or a private tailnet address."
            )


@dataclass
class A2ATask:
    """One task; ownerless legacy entries are never exposed by the HTTP API."""

    id: str
    state: str
    model: str
    created_at: float
    owner_key_id: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


@dataclass
class TaskStore:
    """A bounded LRU with TTL. Thread-safe (D-15-C)."""

    max_tasks: int = 256
    ttl_seconds: float = 3600.0
    _tasks: OrderedDict[str, A2ATask] = field(default_factory=OrderedDict)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    evictions: int = 0
    expirations: int = 0

    def put(self, task: A2ATask) -> None:
        with self._lock:
            self._tasks[task.id] = task
            self._tasks.move_to_end(task.id)
            while len(self._tasks) > self.max_tasks:
                self._tasks.popitem(last=False)
                self.evictions += 1

    def get(self, task_id: str, *, owner_key_id: str) -> A2ATask | None:
        if not owner_key_id:
            return None
        now = time.monotonic()
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return None
            if now - task.created_at > self.ttl_seconds:
                self._tasks.pop(task_id, None)
                self.expirations += 1
                return None
            if getattr(task, "owner_key_id", None) != owner_key_id:
                return None
            self._tasks.move_to_end(task_id)
            return task

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "tasks": len(self._tasks),
                "max_tasks": self.max_tasks,
                "ttl_seconds": self.ttl_seconds,
                "evictions": self.evictions,
                "expirations": self.expirations,
            }


class A2ATaskRequest(BaseModel):
    """The subset of an A2A task this slice accepts."""

    model: str
    input: dict[str, Any] = Field(default_factory=dict)
    model_config = ConfigDict(extra="forbid")


def agent_card(state: Any) -> dict[str, Any]:
    """The card, built from the live registry (D-15-D).

    A card that lists a model the gateway cannot route is a lie told to
    another agent, so this reads the registry rather than a static file.
    """
    registry = getattr(state, "registry", None)
    models = sorted(d.name for d in registry) if registry is not None else []
    return {
        "name": "sabiroute",
        "description": "SabiRoute gateway, exposed as an A2A agent.",
        "version": "1",
        "capabilities": {"streaming": False, "pushNotifications": False},
        "skills": [
            {
                "id": "chat",
                "name": "Chat completion",
                "description": "Route a chat completion through the gateway.",
                "models": models,
            }
        ],
    }


async def _settle(
    request: Request, task: A2ATask, payload: A2ATaskRequest
) -> None:
    """Route the task through the gateway and record how it ended.

    The call is in-process (ASGI transport) and carries the caller's own
    ``Authorization`` header, so the task is subject to exactly the policy,
    budget and allowlist the key would meet on ``/v1/chat/completions``. A
    task that fails is ``failed`` with the reason, never left ``working``.
    """
    messages = payload.input.get("messages")
    if not isinstance(messages, list) or not messages:
        prompt = payload.input.get("prompt") or payload.input.get("text") or ""
        messages = [{"role": "user", "content": str(prompt)}]
    headers: dict[str, str] = {}
    authorization = request.headers.get("authorization")
    if authorization:
        headers["Authorization"] = authorization
    transport = httpx.ASGITransport(app=request.app)
    try:
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://a2a-internal",
            timeout=httpx.Timeout(120.0),
        ) as client:
            response = await client.post(
                "/v1/chat/completions",
                json={"model": payload.model, "messages": messages},
                headers=headers,
            )
    except httpx.HTTPError as exc:
        task.state = STATE_FAILED
        task.error = f"gateway transport error: {exc}"
        return
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code == 200 and isinstance(body, dict):
        task.state = STATE_COMPLETED
        task.result = body
        return
    task.state = STATE_FAILED
    detail = body.get("detail") if isinstance(body, dict) else None
    task.error = str(detail or f"gateway returned {response.status_code}")


def build_router(state: Any, settings: A2ASettings) -> APIRouter:
    """The A2A routes. Only called when the feature is enabled."""
    router = APIRouter(tags=["a2a"])
    store = TaskStore(
        max_tasks=settings.max_tasks, ttl_seconds=settings.task_ttl_seconds
    )
    state.a2a_tasks = store

    @router.get("/.well-known/agent.json")
    def well_known() -> dict[str, Any]:
        return agent_card(state)

    @router.post("/a2a/tasks", dependencies=[Depends(require_client_key)])
    async def submit_task(
        payload: A2ATaskRequest,
        request: Request,
    ) -> dict[str, Any]:
        identity = getattr(request.state, "api_identity", None)
        owner_key_id = getattr(identity, "key_id", None)
        if not isinstance(owner_key_id, str) or not owner_key_id.strip():
            raise HTTPException(
                status_code=401,
                detail="authenticated API key identity required",
            )
        allowed = getattr(identity, "allowed_models", None)
        if allowed is not None and payload.model not in allowed:
            raise HTTPException(
                status_code=403,
                detail={
                    "error": {
                        "message": f"This key may not use model {payload.model!r}.",
                        "type": "model_not_allowed",
                        "allowed_models": sorted(allowed),
                    }
                },
            )
        task = A2ATask(
            id=uuid.uuid4().hex,
            state=STATE_SUBMITTED,
            model=payload.model,
            created_at=time.monotonic(),
            owner_key_id=owner_key_id,
        )
        store.put(task)
        # The task settles before the response: a peer that submits and polls
        # must never find a task parked in ``submitted`` forever. Routing goes
        # through the gateway's own completions path with the caller's key, so
        # policy, budgets and usage accounting apply unchanged and the task
        # shows up in /admin/requests with its true cost.
        task.state = STATE_WORKING
        await _settle(request, task, payload)
        return {"id": task.id, "state": task.state, "model": task.model}

    @router.get("/a2a/tasks/{task_id}", dependencies=[Depends(require_client_key)])
    def get_task(task_id: str, request: Request) -> dict[str, Any]:
        identity = getattr(request.state, "api_identity", None)
        owner_key_id = getattr(identity, "key_id", None)
        if not isinstance(owner_key_id, str) or not owner_key_id.strip():
            raise HTTPException(status_code=404, detail="task not found")
        task = store.get(task_id, owner_key_id=owner_key_id)
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        return {
            "id": task.id,
            "state": task.state,
            "model": task.model,
            "result": task.result,
            "error": task.error,
        }

    return router


__all__ = [
    "A2APeer",
    "A2ASettings",
    "A2ATask",
    "A2ATaskRequest",
    "STATE_COMPLETED",
    "STATE_FAILED",
    "STATE_SUBMITTED",
    "STATE_WORKING",
    "TaskStore",
    "agent_card",
    "build_router",
]
