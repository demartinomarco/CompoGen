from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field


def format_duration(seconds: float) -> str:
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
    total: int
    window_size: int = 10
    started_at: float = field(default_factory=time.monotonic)
    completed_jobs: int = 0
    recent_job_durations: deque[float] = field(init=False)

    def __post_init__(self) -> None:
        self.recent_job_durations = deque(maxlen=self.window_size)

    def prefix(self, index: int) -> str:
        return f"[{index}/{self.total}]"

    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.started_at

    def average_seconds(self) -> float | None:
        if not self.recent_job_durations:
            return None
        return sum(self.recent_job_durations) / len(self.recent_job_durations)

    def eta_seconds(self) -> float | None:
        avg = self.average_seconds()
        if avg is None:
            return None
        remaining_jobs = self.total - self.completed_jobs
        return avg * remaining_jobs

    def status_line(self, index: int, **labels: str) -> str:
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
        self.completed_jobs += 1
        self.recent_job_durations.append(duration_seconds)


class JobTimer:
    def __init__(self) -> None:
        self.started_at = time.monotonic()

    @property
    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.started_at