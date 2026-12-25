"""Keeps a cloud model within the limits of its free plan.

The count of the day is kept in a file or in the database, so that a restart or a second process does
not start again from zero. A model question that cannot be asked now fails quickly, and the local model takes over.
"""

import asyncio
import fcntl
import json
import logging
import time
from collections import deque
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.agent.llm import LLMError
from app.services import usage

logger = logging.getLogger(__name__)
_MINUTE = 61  # seconds; one more than a minute, because clocks differ


class LimitReached(LLMError):
    """Our own limit, or the provider's for the day. Nothing was sent."""

    def __init__(self, message: str, whole_day: bool = True) -> None:
        super().__init__(message)
        self.whole_day = whole_day


class CloudLimits:
    def __init__(self, per_minute: int, tokens_per_minute: int, per_day: int, max_wait: float, file: Path | None) -> None:
        """Without a file, the database counts."""
        self._per_minute, self._tokens, self._per_day = per_minute, tokens_per_minute, per_day
        self.max_wait, self._file = max_wait, file
        self._recent: deque[list[float]] = deque()  # [when, tokens]
        self._closed_day = ""  # the provider said that this day's quota is used up
        self._memory = {"day": "", "requests": 0}

    @staticmethod
    def _today() -> str:
        return usage.today().isoformat()

    async def _count_one(self) -> float:
        """Count a request, or raise if the day's are used up. If other processes have used up the
        minute, nothing is counted, and the result is the seconds to wait."""
        if self._closed_day == self._today():
            raise LimitReached("the provider's daily quota is used up")
        if self._file is not None:
            return self._count_in_file(self._file, self._today())
        try:
            allowed = await run_in_threadpool(usage.take, "gemini", self._per_day)
        except SQLAlchemyError as error:
            raise LimitReached("today's requests cannot be counted", whole_day=False) from error
        if not allowed:
            raise LimitReached("the daily limit of requests is reached")
        return 0

    def _count_in_file(self, path: Path, today: str) -> float:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a+") as file:
                fcntl.flock(file, fcntl.LOCK_EX)
                file.seek(0)
                try:
                    saved = json.loads(file.read() or "{}")
                    used = int(saved["requests"]) if saved.get("day") == today else 0
                    now = time.time()
                    recent = [float(at) for at in saved.get("recent", []) if now - _MINUTE < at <= now]
                except (ValueError, KeyError, TypeError, AttributeError):
                    # The number is lost. Assuming zero could go over the limit.
                    logger.error("%s cannot be read. Delete it to use the cloud model today.", path)
                    raise LimitReached("the count of today's requests cannot be read") from None
                if used >= self._per_day:
                    raise LimitReached("the daily limit of requests is reached")
                if len(recent) >= self._per_minute:
                    return recent[-self._per_minute] + _MINUTE - now
                file.seek(0)
                file.truncate()
                file.write(json.dumps({"day": today, "requests": used + 1, "recent": [*recent, now]}))
        except OSError as error:
            logger.warning("Cannot save the count of cloud requests: %s", error)
            used = self._memory["requests"] if self._memory["day"] == today else 0
            if used >= self._per_day:
                raise LimitReached("the daily limit of requests is reached") from error
            self._memory = {"day": today, "requests": used + 1}
        return 0

    async def enter(self, tokens: int, until: float) -> list[float]:
        """Wait for room, but not beyond the time `until`. The result is for `used`."""
        while True:
            now = time.monotonic()
            while self._recent and self._recent[0][0] <= now - _MINUTE:
                self._recent.popleft()
            total = sum(row[1] for row in self._recent)
            if len(self._recent) < self._per_minute and (not self._recent or total + tokens <= self._tokens):
                row = [now, tokens]
                self._recent.append(row)  # before the count, which may let others in
                try:
                    wait = await self._count_one()
                except LimitReached:
                    self._recent.remove(row)
                    raise
                if not wait:
                    return row
                self._recent.remove(row)
                free = now + wait
            else:
                free = self._recent[0][0] + _MINUTE
            if free > until:
                raise LimitReached("the limit of requests in a minute is reached", whole_day=False)
            await asyncio.sleep(max(free - now, 0.01))

    @staticmethod
    def used(row: list[float], tokens: int) -> None:
        """Replace the estimate by the real number."""
        row[1] = tokens

    def close_day(self) -> None:
        self._closed_day = self._today()
