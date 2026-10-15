from __future__ import annotations

"""Rate limiting and backoff utilities for inference clients.

This module provides shared state and parsing logic to handle API rate limits,
including exponential backoff with jitter and parsing of provider-specific
retry headers and error messages.
"""

import random
import re
import threading
import time
from dataclasses import dataclass
from typing import Mapping


@dataclass
class _BackoffState:
    """Tracks the current attempt count for exponential backoff.

    Attributes:
        attempt: The number of failed attempts made so far.
    """
    attempt: int = 0

    def next_delay_seconds(self, base: float = 1.0, cap: float = 60.0) -> float:
        # full-jitter exponential backoff
        """Calculates the next delay using full-jitter exponential backoff.

        Args:
            base: The base delay in seconds. Defaults to 1.0.
            cap: The maximum allowable delay in seconds. Defaults to 60.0.

        Returns:
            A random float between 0 and the calculated exponential delay.
        """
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
        """Initializes the rate limiter with a lock and a reset timestamp.
        """
        self._lock = threading.Lock()
        self._blocked_until_monotonic = 0.0

    def wait(self) -> None:
        """Blocks the calling thread until the rate limit window has passed.

        This method polls the current monotonic time and sleeps in short
        increments until the block timestamp is reached.
        """
        while True:
            with self._lock:
                now = time.monotonic()
                remaining = self._blocked_until_monotonic - now
            if remaining <= 0:
                return
            time.sleep(min(remaining, 0.5))

    def defer_for(self, seconds: float) -> None:
        """Sets the block timestamp to a future time.

        Args:
            seconds: The duration from now to block requests.
        """
        if seconds <= 0:
            return
        with self._lock:
            self._blocked_until_monotonic = max(
                self._blocked_until_monotonic,
                time.monotonic() + seconds,
            )


def _coalesce_text(parts: list[str | None]) -> str:
    """Joins a list of strings, ignoring None values.

    Args:
        parts: A list of strings or None.

    Returns:
        The concatenated string.
    """
    return "".join(p for p in parts if p)


def _parse_retry_after_seconds(value: str | None) -> float | None:
    """Parses the 'Retry-After' header value into seconds.

    Args:
        value: The raw header value.

    Returns:
        The delay in seconds if it's a numeric value, otherwise None.
    """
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
    """Case-insensitively retrieves a value from the headers mapping.

    Args:
        headers: The mapping of headers.
        key: The header key to look for.

    Returns:
        The value associated with the key, or None if not found.
    """
    if not headers:
        return None
    for k, v in headers.items():
        if k.lower() == key.lower():
            return v
    return None