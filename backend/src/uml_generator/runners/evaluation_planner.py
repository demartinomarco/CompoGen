from __future__ import annotations

"""Module for planning and tracking evaluation events in the UML generator.

This module provides functionality to record evaluation events, maintain a plan
of execution, and check for the existence of completed evaluations to avoid
redundant computation.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pydantic import TypeAdapter

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.evalutation.units import EvaluationUnit
from uml_generator.storage.evaluation_store import generate_eval_id
from uml_generator.storage.json_io import (
    json_default,
    stable_json,
)


@dataclass
class EvaluationPlanEvent:
    """Represents a single event in the evaluation plan.

    Attributes:
        event: The type of event (e.g., 'started', 'completed').
        time: ISO 8601 formatted timestamp of the event.
        eval_id: Unique identifier for the evaluation.
        group_id: Identifier for the group of evaluation units.
        run_id: Identifier for the specific run of the evaluation unit.
        evaluator: Name of the evaluator used.
        eval_config: Configuration used for the evaluation.
        message: Optional descriptive message.
        result_path: Optional path to the resulting evaluation data.
    """
    event: str
    time: str
    eval_id: str
    group_id: str
    run_id: str
    evaluator: str
    eval_config: EvaluationConfig
    message: str | None = None
    result_path: str | None = None


_EVALUATION_PLAN_EVENT_ADAPTER = TypeAdapter(EvaluationPlanEvent)
_PLAN_CACHE: list["EvaluationPlanEvent"] = []
_COMPLETED_EVALUATION_CACHE: dict[tuple[str, str], datetime] | None = None


def _plan_path(root_dir: Path) -> Path:
    """Returns the path to the plan.jsonl file.

    Args:
        root_dir: The root directory of the evaluation output.

    Returns:
        The Path to the plan.jsonl file.
    """
    return root_dir / "plan.jsonl"


def _load_plan_events(root_dir: Path) -> list[EvaluationPlanEvent]:
    """Loads evaluation plan events from the plan file into the cache.

    Args:
        root_dir: The root directory of the evaluation output.

    Returns:
        A list of loaded EvaluationPlanEvent objects.
    """
    if _PLAN_CACHE:
        return _PLAN_CACHE

    plan_path = _plan_path(root_dir)
    if not plan_path.exists():
        return _PLAN_CACHE

    with plan_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            try:
                payload = json.loads(line)
                _PLAN_CACHE.append(
                    _EVALUATION_PLAN_EVENT_ADAPTER.validate_python(payload)
                )
            except Exception:
                continue

    return _PLAN_CACHE


def append_evaluation_plan_event(
    root_dir: Path,
    *,
    event: str,
    evaluator_name: str,
    eval_config: EvaluationConfig,
    eval_unit: EvaluationUnit,
    message: str | None = None,
    result_path: str | None = None,
) -> None:
    """Appends a new event to the evaluation plan and updates the cache.

    Args:
        root_dir: The root directory of the evaluation output.
        event: The type of event to record.
        evaluator_name: Name of the evaluator.
        eval_config: Configuration for the evaluation.
        eval_unit: The evaluation unit being processed.
        message: Optional descriptive message.
        result_path: Optional path to the resulting evaluation data.
    """
    plan_path = _plan_path(root_dir)
    plan_path.parent.mkdir(parents=True, exist_ok=True)

    plan_event = EvaluationPlanEvent(
        event=event,
        time=datetime.now().isoformat(),
        eval_id=generate_eval_id(evaluator_name, eval_unit),
        group_id=eval_unit.group_id(),
        run_id=eval_unit.run_id(),
        evaluator=evaluator_name,
        eval_config=eval_config,
        message=message,
        result_path=result_path,
    )

    _PLAN_CACHE.append(plan_event)

    global _COMPLETED_EVALUATION_CACHE
    if event == "completed" and _COMPLETED_EVALUATION_CACHE is not None:
        key = (plan_event.eval_id, stable_json(plan_event.eval_config))
        completed_at = datetime.fromisoformat(plan_event.time)
        previous = _COMPLETED_EVALUATION_CACHE.get(key)
        if previous is None or completed_at > previous:
            _COMPLETED_EVALUATION_CACHE[key] = completed_at

    with plan_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(plan_event, ensure_ascii=False, default=json_default))
        f.write("\n")


def _completed_evaluation_times(root_dir: Path) -> dict[tuple[str, str], datetime]:
    """(eval_id, eval_config) -> time of the most recent completed evaluation."""
    global _COMPLETED_EVALUATION_CACHE

    if _COMPLETED_EVALUATION_CACHE is not None:
        return _COMPLETED_EVALUATION_CACHE

    _COMPLETED_EVALUATION_CACHE = {}
    for plan_event in _load_plan_events(root_dir):
        if plan_event.event != "completed":
            continue
        key = (plan_event.eval_id, stable_json(plan_event.eval_config))
        completed_at = datetime.fromisoformat(plan_event.time)
        previous = _COMPLETED_EVALUATION_CACHE.get(key)
        if previous is None or completed_at > previous:
            _COMPLETED_EVALUATION_CACHE[key] = completed_at

    return _COMPLETED_EVALUATION_CACHE


def _newest_experiment_date(eval_unit: EvaluationUnit) -> datetime | None:
    experiments = getattr(eval_unit, "experiments", None)
    if experiments is None:
        experiment = getattr(eval_unit, "experiment", None)
        experiments = [experiment] if experiment is not None else []
    return max((e.date for e in experiments), default=None)


def evaluation_exists(
    root_dir: Path,
    *,
    evaluator_name: str,
    eval_unit: EvaluationUnit,
    eval_config: EvaluationConfig,
) -> bool:
    """Checks if a specific evaluation has already been completed.

    Args:
        root_dir: The root directory of the evaluation output.
        evaluator_name: Name of the evaluator.
        eval_unit: The evaluation unit to check.
        eval_config: The configuration to check against.

    Returns:
        True if the evaluation exists and was completed, False otherwise.
    """
    key = (generate_eval_id(evaluator_name, eval_unit), stable_json(eval_config))
    completed_at = _completed_evaluation_times(root_dir).get(key)
    if completed_at is None:
        return False

    # Evaluation ids only name the group and run, not the generation attempt: an evaluation
    # completed before the (latest) generated diagram was written scored an older diagram.
    newest_experiment = _newest_experiment_date(eval_unit)
    return newest_experiment is None or completed_at >= newest_experiment
