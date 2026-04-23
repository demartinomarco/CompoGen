from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from uml_generator.domains.evaluation_models import EvaluationResult
from uml_generator.evalutation.units import EvaluationUnit
from uml_generator.storage.json_io import (
    dump_json,
    load_json,
    timestamp_slug,
)

_EVALUATION_RESULT_ADAPTER = TypeAdapter(EvaluationResult)


def evaluation_result_from_dict(data: dict[str, Any]) -> EvaluationResult:
    return _EVALUATION_RESULT_ADAPTER.validate_python(data)


def create_evaluations_root(root_dir: Path) -> Path:
    root_dir.mkdir(parents=True, exist_ok=True)
    return root_dir


def create_evaluation_group(
    root_dir: Path,
    evaluator_name: str,
    group_id: str,
) -> Path:
    group_dir = root_dir / evaluator_name / "groups" / group_id
    group_dir.mkdir(parents=True, exist_ok=True)
    (group_dir / "runs").mkdir(exist_ok=True)
    return group_dir


def _evaluation_attempt_dir(root_dir: Path, *, eval_result: EvaluationResult) -> Path:
    return (
        root_dir
        / eval_result.evaluator_name
        / "groups"
        / eval_result.experiment_group_id
        / "runs"
        / eval_result.experiment_run_id
        / timestamp_slug(eval_result.evaluated_at)
    )


def write_evaluation_result(
    root_dir: Path, evaluation_result: EvaluationResult
) -> Path:
    _ = create_evaluation_group(
        root_dir,
        evaluation_result.evaluator_name,
        evaluation_result.experiment_group_id,
    )

    evaluation_dir = _evaluation_attempt_dir(root_dir, eval_result=evaluation_result)
    evaluation_dir.mkdir(parents=True, exist_ok=True)

    dump_json(
        evaluation_dir / "evaluation.json",
        evaluation_result,
    )

    dump_json(
        evaluation_dir / "status.json",
        {
            "state": "complete",
            "completed_at": evaluation_result.evaluated_at,
        },
    )

    return evaluation_dir


def _load_complete_evaluation(attempt_dir: Path) -> EvaluationResult | None:
    status_path = attempt_dir / "status.json"
    evaluation_path = attempt_dir / "evaluation.json"

    if not status_path.exists() or not evaluation_path.exists():
        return None

    try:
        status = load_json(status_path)
    except Exception:
        return None

    if status.get("state") != "complete":
        return None

    try:
        payload = load_json(evaluation_path)
        return _EVALUATION_RESULT_ADAPTER.validate_python(payload)
    except Exception:
        return None


def load_all_evaluations(root_dir: Path) -> list[EvaluationResult]:
    if not root_dir.exists():
        return []

    latest_results: dict[tuple[str, str, str], EvaluationResult] = {}

    for evaluator_dir in root_dir.iterdir():
        if not evaluator_dir.is_dir():
            continue

        groups_root = evaluator_dir / "groups"
        if not groups_root.exists():
            continue

        for group_dir in groups_root.iterdir():
            if not group_dir.is_dir():
                continue

            runs_dir = group_dir / "runs"
            if not runs_dir.exists():
                continue

            for run_dir in runs_dir.iterdir():
                if not run_dir.is_dir():
                    continue

                latest_complete: EvaluationResult | None = None

                for attempt_dir in run_dir.iterdir():
                    if not attempt_dir.is_dir():
                        continue

                    stored = _load_complete_evaluation(attempt_dir)
                    if stored is None:
                        continue

                    if (
                        latest_complete is None
                        or stored.evaluated_at > latest_complete.evaluated_at
                    ):
                        latest_complete = stored

                if latest_complete is None:
                    continue

                key = (
                    latest_complete.experiment_group_id,
                    latest_complete.experiment_run_id,
                    latest_complete.evaluator_name,
                )

                existing = latest_results.get(key)
                if (
                    existing is None
                    or latest_complete.evaluated_at > existing.evaluated_at
                ):
                    latest_results[key] = latest_complete

    return list(latest_results.values())


def generate_eval_id(evaluator_name: str, eval_unit: EvaluationUnit) -> str:
    return f"{evaluator_name}__{eval_unit.group_id()}__{eval_unit.run_id()}"
