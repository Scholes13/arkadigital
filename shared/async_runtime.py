from __future__ import annotations

import asyncio
from concurrent.futures import Future
from threading import Event, Lock, Thread
from typing import Coroutine, TypeVar

T = TypeVar("T")

_loop: asyncio.AbstractEventLoop | None = None
_loop_thread: Thread | None = None
_loop_lock = Lock()
_loop_ready = Event()


def _bootstrap_loop() -> None:
    global _loop

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    _loop = loop
    _loop_ready.set()
    loop.run_forever()


def _ensure_background_loop() -> asyncio.AbstractEventLoop:
    global _loop_thread

    with _loop_lock:
        if _loop is not None and _loop.is_running():
            return _loop

        _loop_ready.clear()
        _loop_thread = Thread(
            target=_bootstrap_loop,
            name="arka-async-runtime",
            daemon=True,
        )
        _loop_thread.start()

    _loop_ready.wait()

    if _loop is None:
        raise RuntimeError("Async runtime loop failed to start")

    return _loop


def run_async(awaitable: asyncio.Future[T] | Coroutine[object, object, T]) -> T:
    """Run a coroutine on a long-lived background loop for sync worker entrypoints."""
    loop = _ensure_background_loop()
    future: Future[T] = asyncio.run_coroutine_threadsafe(awaitable, loop)
    return future.result()
