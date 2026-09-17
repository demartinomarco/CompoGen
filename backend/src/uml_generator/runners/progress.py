from __future__ import annotations

"""Progress tracking utilities for UML generation runners.

This module provides classes and functions to track the progress of jobs,
calculate estimated time of arrival (ETA), and format duration strings.
"""

import time
from collections import deque
from dataclasses import dataclass, field


def format_duration(seconds: float) -> str:
    """Formats a duration in seconds into a human-readable string.

    Args:
        seconds: The duration in seconds to format.

    Returns:
        A string representation of the duration (e.g., "1h 5m 30s", "10m 5s", "15s").
    """
    seconds = int(round(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)

    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    if minutes > 0:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


@dataclass
class ProgressTracker:
    """Tracks the progress of a batch of jobs.

    Attributes:
        total: Total number of jobs to be completed.
        window_size: The size of the sliding window used to calculate the average job duration.
        started_at: The monotonic time when the tracker was initialized.
        completed_jobs: The number of jobs that have been completed.
        recent_job_durations: A deque containing the durations of the most recent jobs.
    """
    total: int
    window_size: int = 10
    started_at: float = field(default_factory=time.monotonic)
    completed_jobs: int = 0
    recent_job_durations: deque[float] = field(init=False)

    def __post_init__(self) -> None:
        """Initializes the sliding window for job durations."""
        self.recent_job_durations = deque(maxlen=self.window_size)

    def prefix(self, index: int) -> str:
        """Generates a progress prefix string.

        Args:
            index: The current job index.

        Returns:
            A formatted string showing the current index relative to the total.
        """
        return f"[{index}/{self.total}]"

    def elapsed_seconds(self) -> float:
        """Calculates the total time elapsed since the tracker started.

        Returns:
            The elapsed time in seconds.
        """
        return time.monotonic() - self.started_at

    def average_seconds(self) -> float | None:
        """Calculates the average duration of recent jobs.

        Returns:
            The average duration in seconds, or None if no jobs have been recorded.
        """
        if not self.recent_job_durations:
            return None
        return sum(self.recent_job_durations) / len(self.recent_job_durations)

    def eta_seconds(self) -> float | None:
        """Estimates the time remaining until all jobs are completed.

        Returns:
            The estimated remaining time in seconds, or None if average duration is unknown.
        """
        avg = self.average_seconds()
        if avg is None:
            return None
        remaining_jobs = self.total - self.completed_jobs
        return avg * remaining_jobs

    def status_line(self, index: int, **labels: str) -> str:
        """Generates a formatted status line for progress reporting.

        Args:
            index: The current job index.
            **labels: Arbitrary key-value pairs to include in the status line.

        Returns:
            A complete status string including progress, labels, elapsed time, 
            average duration, and ETA.
        """
        parts = [self.prefix(index)]

        for key, value in labels.items():
            parts.append(f"[{key}={value}]")

        parts.append(f"[elapsed={format_duration(self.elapsed_seconds())}]")

        avg = self.average_seconds()
        eta = self.eta_seconds()

        parts.append(
            f"[avg/job={format_duration(avg) if avg is not None else 'unknown'}]"
        )
        parts.append(
            f"[eta={format_duration(eta) if eta is not None else 'unknown'}]"
        )

        return " ".join(parts)

    def record_job(self, duration_seconds: float) -> None:
        """Records the completion of a job and its duration.

        Args:
            duration_seconds: The time taken to complete the job in seconds.
        """
        self.completed_jobs += 1
        self.recent_job_durations.append(duration_seconds)


class JobTimer:
    """A simple timer to measure the duration of a single job.

    Attributes:
        started_at: The monotonic time when the timer started.
    """
    def __init__(self) -> None:
        """Initializes the timer and records the start time."""
        self.started_at = time.monotonic()

    @property
    def elapsed_seconds(self) -> float:
        """Calculates the time elapsed since the timer started.

        Returns:
            The elapsed time in seconds.
        """
        return time.monotonic() - self.started_at
