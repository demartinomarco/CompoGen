from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict


@dataclass(frozen=True)
class JobRow:
    job_id: str
    model_host: str
    llama_mode: str
    llama_model_path: str
    params: Dict[str, Any]


@dataclass(frozen=True)
class LatestRun:
    job_id: str
    run_dir: Path
    job: JobRow
