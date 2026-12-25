"""Sliding-window rate limits, held in memory.

Each server process counts separately and a restart clears the counts. Running
several processes would need a shared store.
"""

import time
from collections import deque
from collections.abc import Callable
from threading import Lock


class RateLimiter:
    def __init__(
        self,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 10_000,
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def __len__(self) -> int:
        return len(self._hits)

    def allow(self, key: str) -> bool:
        """Record an attempt, and return False if the key is over its limit."""
        with self._lock:
            now = self._clock()
            if key not in self._hits and len(self._hits) >= self._max_keys:
                self._drop_expired(now)
            hits = self._hits.setdefault(key, deque(maxlen=self._limit))
            if len(hits) == self._limit and now - hits[0] < self._window:
                return False
            hits.append(now)
            return True

    def has_room(self, key: str) -> bool:
        """Whether an attempt would be allowed, without recording one."""
        with self._lock:
            hits = self._hits.get(key)
            return not (
                hits and len(hits) == self._limit and self._clock() - hits[0] < self._window
            )

    def clear(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)

    def _drop_expired(self, now: float) -> None:
        self._hits = {
            key: hits for key, hits in self._hits.items() if now - hits[-1] < self._window
        }


login_attempts = RateLimiter(limit=10, window_seconds=15 * 60)
# Across all emails, so that one address cannot try one password on many accounts.
login_addresses = RateLimiter(limit=50, window_seconds=15 * 60)
signups = RateLimiter(limit=20, window_seconds=60)
# Generous, so that automated evaluation runs are not blocked.
eval_tokens = RateLimiter(limit=120, window_seconds=60)

# For each user, because every message may use the language model.
chat_messages = RateLimiter(limit=30, window_seconds=60)


def reset_all() -> None:
    for limiter in (login_attempts, login_addresses, signups, eval_tokens, chat_messages):
        limiter.clear()
