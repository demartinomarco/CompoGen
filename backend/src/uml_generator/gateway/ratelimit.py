"""Rate limiting with the ``limits`` library (the engine behind slowapi).

slowapi's decorators key requests before authentication runs, so the gateway calls ``limits`` directly
from a FastAPI dependency instead: it knows the principal, keys anonymous and unauthorized users by
client IP and authorized users by user id, and exempts admins. Storage is Redis when ``REDIS_URL`` is
set (shared between API replicas), in-memory otherwise.

Limits are strings like ``"20/minute;200/day"`` (``limits.parse_many`` syntax). Each route group
(``generate``, ``evaluate``, ``search``, ``suggest-name``, ``auth``) has its own counters.
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass

from limits import RateLimitItem, parse_many
from limits.storage import MemoryStorage, Storage, storage_from_string
from limits.strategies import MovingWindowRateLimiter

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RateLimitExceeded(Exception):
    limit: str
    retry_after: int


class RateLimiter:
    def __init__(self, storage_uri: str | None = None, *, enabled: bool = True):
        self.enabled = enabled
        self.storage: Storage = storage_from_string(storage_uri) if storage_uri else MemoryStorage()
        self._limiter = MovingWindowRateLimiter(self.storage)
        self._parsed: dict[str, list[RateLimitItem]] = {}

    def _items(self, limits: str) -> list[RateLimitItem]:
        if limits not in self._parsed:
            self._parsed[limits] = parse_many(limits)
        return self._parsed[limits]

    def hit(self, limits: str, *identifiers: str) -> None:
        """Count one request against every limit in ``limits``; raise ``RateLimitExceeded`` if any is full.

        Nothing is counted when a limit is already exhausted.
        """
        if not self.enabled or not limits:
            return
        items = self._items(limits)
        for item in items:
            if not self._limiter.test(item, *identifiers):
                raise RateLimitExceeded(limit=str(item), retry_after=self._retry_after(item, identifiers))
        for item in items:
            if not self._limiter.hit(item, *identifiers):
                raise RateLimitExceeded(limit=str(item), retry_after=self._retry_after(item, identifiers))

    def _retry_after(self, item: RateLimitItem, identifiers: tuple[str, ...]) -> int:
        try:
            reset_time, _remaining = self._limiter.get_window_stats(item, *identifiers)
            return max(1, math.ceil(reset_time - time.time()))
        except Exception:  # pragma: no cover - storage hiccup: fall back to the window length
            return item.get_expiry()

    def reset(self) -> None:
        self.storage.reset()

    def check_storage(self) -> bool:
        try:
            return bool(self.storage.check())
        except Exception:  # pragma: no cover
            logger.warning("Rate-limit storage is unreachable.")
            return False
