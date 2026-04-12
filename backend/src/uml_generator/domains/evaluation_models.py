from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from uml_generator.domains.models import Experiment


@dataclass(frozen=True)
class EvaluationResult:
    experiment_run_id: str
    experiment_group_id: str
    evaluator_name: str
    evaluated_at: datetime
    result: Any
    experiment: Experiment