"""Tells open browser tabs that a user's orders changed, so that nobody has to keep asking.

A signal carries no data: whoever is woken reads the order from the database. With several server
processes a signal reaches only its own process, and the others notice at their next regular look.
"""

import asyncio
import uuid
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

MAX_STREAMS_PER_USER = 6


class OrderFeed:
    def __init__(self) -> None:
        self._waiting: dict[uuid.UUID, dict[asyncio.Event, asyncio.AbstractEventLoop]] = defaultdict(dict)
        self._lock = Lock()
        self.closing = False

    def has_room(self, user_id: uuid.UUID) -> bool:
        with self._lock:
            return len(self._waiting.get(user_id, ())) < MAX_STREAMS_PER_USER

    @contextmanager
    def watching(self, user_id: uuid.UUID) -> Iterator[asyncio.Event]:
        event = asyncio.Event()
        with self._lock:
            self._waiting[user_id][event] = asyncio.get_running_loop()
        try:
            yield event
        finally:
            with self._lock:
                self._waiting[user_id].pop(event, None)
                if not self._waiting[user_id]:
                    del self._waiting[user_id]

    def changed(self, user_id: uuid.UUID) -> None:
        """Call after the commit, from any thread."""
        with self._lock:
            self._wake(self._waiting.get(user_id, {}))

    def close(self) -> None:
        """End every stream, because a server waits for open connections before it stops."""
        self.closing = True
        # Without the lock: this runs in a signal handler, which must never wait for its own thread.
        for events in list(self._waiting.values()):
            self._wake(dict(events))

    @staticmethod
    def _wake(events: dict[asyncio.Event, asyncio.AbstractEventLoop]) -> None:
        for event, loop in events.items():
            if not loop.is_closed():
                loop.call_soon_threadsafe(event.set)


order_feed = OrderFeed()
