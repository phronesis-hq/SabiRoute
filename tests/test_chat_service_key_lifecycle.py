"""The process-scoped SabiChat service key is revoked during shutdown."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

from sabiroute.api.chat import SabiChatService


class _Store:
    def __init__(self) -> None:
        self.created: list[Any] = []
        self.revoked: list[str] = []
        self.fail_revoke = False

    def create(self, record: Any) -> None:
        self.created.append(record)

    def revoke(self, key_id: str, _at: Any) -> bool:
        if self.fail_revoke:
            raise RuntimeError("store unavailable")
        self.revoked.append(key_id)
        return True


class _Executor:
    async def run(self, func: Any, *args: Any, **kwargs: Any) -> Any:
        return func(*args, **kwargs)


def _service(store: _Store) -> tuple[SabiChatService, SimpleNamespace]:
    state = SimpleNamespace(
        key_store=store,
        store_executor=_Executor(),
        sabichat_service_key_id=None,
    )
    return SabiChatService(state), state


def test_shutdown_revokes_the_process_service_key() -> None:
    store = _Store()
    service, state = _service(store)

    headers = asyncio.run(service.service_headers())
    key_id = state.sabichat_service_key_id
    assert headers["Authorization"].startswith("Bearer sr_live_")
    assert key_id == store.created[0].key_id

    asyncio.run(service.aclose())

    assert store.revoked == [key_id]
    assert service._service_plaintext is None
    assert state.sabichat_service_key_id is None


def test_shutdown_before_first_use_revokes_nothing() -> None:
    store = _Store()
    service, _state = _service(store)

    asyncio.run(service.aclose())

    assert store.revoked == []


def test_shutdown_clears_the_in_memory_key_when_revoke_fails() -> None:
    store = _Store()
    store.fail_revoke = True
    service, state = _service(store)

    asyncio.run(service.service_headers())
    asyncio.run(service.aclose())

    assert service._service_plaintext is None
    assert state.sabichat_service_key_id is None
