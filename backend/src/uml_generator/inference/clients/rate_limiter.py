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
        """Calculates the next delay using full-jitter exponential backoff.

        Args:
            base: The base delay in seconds. Defaults to 1.0.
            cap: The maximum allowable delay in seconds. Defaults to 60.0.

        Returns:
            A random float between 0 and the calculated exponential delay.
        """
        # full-jitter exponential backoff
        delay = min(cap, base * (2 ** self.attempt))
        self.attempt += 1
        return random.uniform(0.0, delay)


class _SharedRateLimiter:
    """Small process-local limiter shared by one client instance.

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
    """Parses OpenAI's x-ratelimit-reset duration strings.

    Expected format: 'HH:MM:SS.mmm'

    Args:
        value: The raw duration string from the header.

    Returns:
        The duration in total seconds, or None if parsing fails.
    """
    if not value:
        return None
    match = re.fullmatch(r"(\d+):(\d+):(\d+)\.(\d+)", value)
    if not match:
        return None
    hours, minutes, seconds, millis = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


def _parse_google_retry_seconds_from_message(message: str | None) -> float | None:
    """Extracts retry seconds from a Google API error message.

    Looks for patterns like 'retry after X seconds'.

    Args:
        message: The error message string.

    Returns:
        The extracted seconds as a float, or None if no pattern is found.
    """
    if not message:
        return None
    match = re.search(r"retry after (\d+(?:\.\d+)?) seconds", message, re.IGNORECASE)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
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
