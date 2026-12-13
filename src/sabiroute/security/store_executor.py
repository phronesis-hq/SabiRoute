"""Bounded off-thread execution for synchronous store operations."""

from __future__ import annotations

import asyncio
import collections
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")

DEFAULT_MAX_STORE_CONCURRENCY = 32


class _LoopSemaphore:
    """Fair counting semaphore usable from multiple event loops.

    Slot accounting lives behind a threading lock; waiters are woken via
    their own loop's ``call_soon_threadsafe``. New arrivals never barge
    ahead of queued waiters. Waiter entries are removed on grant or on
    cancellation, so no per-loop state accumulates: sharing one executor
    across test harnesses (or any loop topology) stays correct, and in a
    single-loop deployment it behaves exactly like a bounded semaphore.
    """

    def __init__(self, value: int) -> None:
        self._guard = threading.Lock()
        self._slots = value
        self._waiters: collections.deque[
            tuple[asyncio.AbstractEventLoop, asyncio.Future[None]]
        ] = collections.deque()

    async def acquire(self) -> None:
        loop = asyncio.get_running_loop()
        with self._guard:
            if self._slots > 0 and not self._waiters:
                self._slots -= 1
                return
            future: asyncio.Future[None] = loop.create_future()
            self._waiters.append((loop, future))
        try:
            await future
        except BaseException:
            # Cancelled (or failed) while queued: withdraw so the slot can
            # never be granted to a waiter that already left. If _wake already
            # granted the slot via set_result(None) before this task observed
            # cancellation, forward the slot so capacity is never lost.
            slot_granted = future.done() and not future.cancelled()
            with self._guard:
                for entry in list(self._waiters):
                    if entry[1] is future:
                        self._waiters.remove(entry)
                        break
            if slot_granted:
                self.release()
            raise

    def release(self) -> None:
        while True:
            with self._guard:
                while self._waiters:
                    waiter_loop, waiter_future = self._waiters.popleft()
                    if not waiter_future.done() and not waiter_loop.is_closed():
                        break
                else:
                    self._slots += 1
                    return

            def _wake(
                target_future: asyncio.Future[None] = waiter_future,
            ) -> None:
                if target_future.done():
                    # Left between pop and wake: pass the slot to the next
                    # eligible waiter or return it to available capacity.
                    self.release()
                    return
                try:
                    target_future.set_result(None)
                except asyncio.InvalidStateError:
                    self.release()

            try:
                waiter_loop.call_soon_threadsafe(_wake)
                return
            except RuntimeError:
                # Owning loop closed between the guard check and scheduling;
                # continue scanning for the next eligible waiter.
                continue


class BoundedStoreExecutor:
    """Run blocking store callables on worker threads with bounded concurrency.

    Capacity accounting tracks started-but-unfinished worker operations:

    - Waiting for capacity is cancellable and starts nothing.
    - Cancelling while waiting never starts the operation.
    - Cancelling while the worker runs does NOT free the slot early; the
      slot releases only when the worker function actually returns. The
      worker keeps running to completion: cancellation is not preemption,
      and a timed-out caller must not imply the database work stopped.
    - Results and worker exceptions propagate to the waiter that is still
      awaiting. A waiter that already left observes its own cancellation.

    At most ``max_concurrency`` worker operations are active at once, served
    by a fixed thread pool reused across calls. SQLAlchemy sessions/connections
    must stay inside a single worker call: the current store methods open
    short-lived ``engine.begin()`` blocks, which satisfies this constraint.
    """

    def __init__(self, max_concurrency: int = DEFAULT_MAX_STORE_CONCURRENCY) -> None:
        if max_concurrency < 1:
            raise ValueError("Store executor concurrency must be positive.")
        self._max_concurrency = max_concurrency
        self._semaphore = _LoopSemaphore(max_concurrency)
        self._in_use = 0
        self._pool = ThreadPoolExecutor(
            max_workers=max_concurrency,
            thread_name_prefix="sabiroute-store",
        )

    @property
    def max_concurrency(self) -> int:
        return self._max_concurrency

    @property
    def in_use_count(self) -> int:
        """Worker operations currently holding capacity (test seam)."""
        return self._in_use

    async def run(self, func: Callable[P, R], /, *args: P.args, **kwargs: P.kwargs) -> R:
        await self._semaphore.acquire()
        with self._semaphore._guard:
            self._in_use += 1
        loop = asyncio.get_running_loop()
        finished: asyncio.Future[R] = loop.create_future()
        released = False

        def _release_capacity() -> None:
            nonlocal released
            with self._semaphore._guard:
                if released:
                    return
                released = True
                self._in_use -= 1
            self._semaphore.release()

        def _settle(outcome: tuple[str, Any]) -> None:
            try:
                if finished.cancelled():
                    # The waiter already left (cancelled/timed out). Do not
                    # deliver into it; still release the slot below.
                    return
                kind, value = outcome
                if kind == "ok":
                    finished.set_result(value)
                else:
                    finished.set_exception(value)
            finally:
                # Released only when the worker actually finished, even if
                # the waiter is long gone.
                _release_capacity()

        def _invoke() -> tuple[str, Any]:
            try:
                return ("ok", func(*args, **kwargs))
            except BaseException as exc:
                return ("err", exc)

        def _deliver(future: Future[tuple[str, Any]]) -> None:
            try:
                loop.call_soon_threadsafe(_settle, future.result())
            except RuntimeError:
                # The originating loop closed before the worker completed.
                _release_capacity()

        try:
            self._pool.submit(_invoke).add_done_callback(_deliver)
        except RuntimeError:
            _release_capacity()
            raise
        on_spawned = getattr(func, "_on_worker_spawned", None)
        if callable(on_spawned):
            on_spawned()
        return await finished

    def shutdown(self, *, wait: bool = False) -> None:
        """Stop accepting work; optionally wait for running operations."""
        self._pool.shutdown(wait=wait)
