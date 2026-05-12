from __future__ import annotations

import random
import re
import threading
import time
from dataclasses import dataclass
from typing import Mapping


@dataclass
class _BackoffState:
    attempt: int = 0

    def next_delay_seconds(self, base: float = 1.0, cap: float = 60.0) -> float:
        # full-jitter exponential backoff
        delay = min(cap, base * (2 ** self.attempt))
        self.attempt += 1
        return random.uniform(0.0, delay)


class _SharedRateLimiter:
    """
    Small process-local limiter shared by one client instance.

    It does not know provider quotas by itself.
    It only stores a 'don't call before' timestamp updated from:
    - Retry-After
    - OpenAI x-ratelimit-reset-* headers
    - parsed provider error messages
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._blocked_until_monotonic = 0.0

    def wait(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                remaining = self._blocked_until_monotonic - now
            if remaining <= 0:
                return
            time.sleep(min(remaining, 0.5))

    def defer_for(self, seconds: float) -> None:
        if seconds <= 0:
            return
        with self._lock:
            self._blocked_until_monotonic = max(
                self._blocked_until_monotonic,
                time.monotonic() + seconds,
            )


def _coalesce_text(parts: list[str | None]) -> str:
    return "".join(p for p in parts if p)


def _parse_retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None

    value = value.strip()
    # plain delta-seconds
    try:
        return max(0.0, float(value))
    except ValueError:
        pass

    # not implementing HTTP-date parsing here; add if you need it
    return None


def _parse_openai_reset_duration_seconds(value: str | None) -> float | None:
    """
    OpenAI reset headers are durations such as:
      '17ms'
      '1s'
      '6m12s'
      '1h2m3s'
    """
    if not value:
        return None

    value = value.strip().lower()
    pattern = re.compile(r"(?:(?P<h>\d+)h)?(?:(?P<m>\d+)m)?(?:(?P<s>\d+)s)?(?:(?P<ms>\d+)ms)?$")
    match = pattern.fullmatch(value)
    if not match:
        return None

    hours = int(match.group("h") or 0)
    minutes = int(match.group("m") or 0)
    seconds = int(match.group("s") or 0)
    millis = int(match.group("ms") or 0)

    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


def _parse_google_retry_seconds_from_message(message: str | None) -> float | None:
    """
    Handles messages like:
      'retry in 12 seconds'
      'Please try again in 8.5s'
      'Please try again later'
    """
    if not message:
        return None

    patterns = [
        r"retry\s+in\s+(\d+(?:\.\d+)?)\s*seconds?",
        r"try again in\s+(\d+(?:\.\d+)?)\s*seconds?",
        r"try again in\s+(\d+(?:\.\d+)?)\s*s\b",
    ]
    lowered = message.lower()
    for pattern in patterns:
        match = re.search(pattern, lowered)
        if match:
            return float(match.group(1))
    return None


def _safe_header_get(headers: Mapping[str, str] | None, key: str) -> str | None:
    if not headers:
        return None
    for k, v in headers.items():
        if k.lower() == key.lower():
            return v
    return None