from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from uml_generator.domains.evaluation_models import EvaluationResult
from uml_generator.domains.models import Experiment


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "value"):  # Enum
        return value.value
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _dump_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, default=_json_default),
        encoding="utf-8",
    )


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _timestamp_slug(dt: datetime | None = None) -> str:
    dt = dt or datetime.now()
    return dt.strftime("%Y-%m-%dT%H-%M-%S")


def _to_jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, default=_json_default))


def _stable_json(value: Any) -> str:
    return json.dumps(_to_jsonable(value), ensure_ascii=False, sort_keys=True)


_EXPERIMENT_ADAPTER = TypeAdapter(Experiment)
_EVALUATION_RESULT_ADAPTER = TypeAdapter(EvaluationResult)


def experiment_from_dict(data: dict[str, Any]) -> Experiment:
    return _EXPERIMENT_ADAPTER.validate_python(data)


def evaluation_result_from_dict(data: dict[str, Any]) -> EvaluationResult:
    return _EVALUATION_RESULT_ADAPTER.validate_python(data)


def create_evaluations_root(root_dir: Path) -> Path:
    evaluations_dir = root_dir / "groups"
    evaluations_dir.mkdir(parents=True, exist_ok=True)
    return evaluations_dir


def create_evaluation_group(root_dir: Path, group_id: str) -> Path:
    group_dir = root_dir / "groups" / group_id
    group_dir.mkdir(parents=True, exist_ok=True)
    (group_dir / "runs").mkdir(exist_ok=True)
    return group_dir


def _evaluation_attempt_dir(
        root_dir: Path,
        *,
        experiment: Experiment,
        evaluator_name: str,
        evaluated_at: datetime,
) -> Path:
    return (
            root_dir
            / "groups"
            / experiment.group_id
            / "runs"
            / experiment.run_id
            / "evaluators"
            / evaluator_name
            / _timestamp_slug(evaluated_at)
    )


def write_evaluation_result(
        root_dir: Path,
        evaluation_result: EvaluationResult,
) -> Path:
    create_evaluation_group(root_dir, evaluation_result.experiment_group_id)

    evaluation_dir = _evaluation_attempt_dir(
        root_dir,
        experiment=evaluation_result.experiment,
        evaluator_name=evaluation_result.evaluator_name,
        evaluated_at=evaluation_result.evaluated_at,
    )
    evaluation_dir.mkdir(parents=True, exist_ok=True)

    _dump_json(evaluation_dir / "evaluation.json", evaluation_result)

    _dump_json(
        evaluation_dir / "status.json",
        {
            "state": "complete",
            "completed_at": evaluation_result.evaluated_at,
        },
    )

    return evaluation_dir


def _plan_path(root_dir: Path) -> Path:
    return root_dir / "plan.jsonl"


def _planned_evaluation_key(
        *,
        experiment: Experiment,
        evaluator_name: str,
) -> tuple[str, str, str, str]:
    return (
        experiment.group_id,
        experiment.run_id,
        evaluator_name,
        _stable_json(experiment),
    )


def evaluation_plan_key(
        *,
        experiment: Experiment,
        evaluator_name: str,
) -> tuple[str, str, str, str]:
    return _planned_evaluation_key(
        experiment=experiment,
        evaluator_name=evaluator_name,
    )


def load_planned_evaluation_keys(root_dir: Path) -> set[tuple[str, str, str, str]]:
    plan_path = _plan_path(root_dir)
    if not plan_path.exists():
        return set()

    planned: set[tuple[str, str, str, str]] = set()

    with plan_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            try:
                payload = json.loads(line)
            except Exception:
                continue

            if payload.get("event") != "planned":
                continue

            group_id = payload.get("group_id")
            run_id = payload.get("run_id")
            evaluator_name = payload.get("evaluator")
            eval_config = payload.get("eval_config")

            if not all(isinstance(value, str) and value for value in (group_id, run_id, evaluator_name)):
                continue

            planned.add(
                (
                    group_id,
                    run_id,
                    evaluator_name,
                    _stable_json(eval_config),
                )
            )

    return planned


def evaluation_exists(
        root_dir: Path,
        *,
        experiment: Experiment,
        evaluator_name: str,
) -> bool:
    plan_path = _plan_path(root_dir)
    if not plan_path.exists():
        return False

    expected_key = evaluation_plan_key(
        experiment=experiment,
        evaluator_name=evaluator_name,
    )

    with plan_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            try:
                payload = json.loads(line)
            except Exception:
                continue

            if payload.get("event") != "completed":
                continue

            group_id = payload.get("group_id")
            run_id = payload.get("run_id")
            completed_evaluator = payload.get("evaluator")
            eval_config = payload.get("eval_config")

            if not all(
                    isinstance(value, str) and value
                    for value in (group_id, run_id, completed_evaluator)
            ):
                continue

            candidate_key = (
                group_id,
                run_id,
                completed_evaluator,
                _stable_json(eval_config),
            )
            if candidate_key == expected_key:
                return True

    return False


def _load_complete_evaluation(attempt_dir: Path) -> EvaluationResult | None:
    status_path = attempt_dir / "status.json"
    evaluation_path = attempt_dir / "evaluation.json"

    if not status_path.exists() or not evaluation_path.exists():
        return None

    try:
        status = _load_json(status_path)
    except Exception:
        return None

    if status.get("state") != "complete":
        return None

    try:
        payload = _load_json(evaluation_path)
        return evaluation_result_from_dict(payload)
    except Exception:
        return None


def load_all_evaluations(root_dir: Path) -> list[EvaluationResult]:
    groups_root = root_dir / "groups"
    if not groups_root.exists():
        return []

    latest_results: dict[tuple[str, str, str], EvaluationResult] = {}

    for group_dir in groups_root.iterdir():
        if not group_dir.is_dir():
            continue

        runs_dir = group_dir / "runs"
        if not runs_dir.exists():
            continue

        for run_dir in runs_dir.iterdir():
            if not run_dir.is_dir():
                continue

            evaluators_dir = run_dir / "evaluators"
            if not evaluators_dir.exists():
                continue

            for evaluator_dir in evaluators_dir.iterdir():
                if not evaluator_dir.is_dir():
                    continue

                latest_complete: EvaluationResult | None = None

                for attempt_dir in evaluator_dir.iterdir():
                    if not attempt_dir.is_dir():
                        continue

                    evaluation = _load_complete_evaluation(attempt_dir)
                    if evaluation is None:
                        continue

                    if (
                            latest_complete is None
                            or evaluation.evaluated_at > latest_complete.evaluated_at
                    ):
                        latest_complete = evaluation

                if latest_complete is not None:
                    key = (
                        latest_complete.experiment_group_id,
                        latest_complete.experiment_run_id,
                        latest_complete.evaluator_name,
                    )
                    latest_results[key] = latest_complete

    return list(latest_results.values())


def append_evaluation_plan_event(
        root_dir: Path,
        *,
        event: str,
        experiment: Experiment,
        evaluator_name: str,
        source_experiment: Experiment | None = None,
        message: str | None = None,
        result_path: str | None = None,
) -> None:
    plan_path = _plan_path(root_dir)
    plan_path.parent.mkdir(parents=True, exist_ok=True)

    payload: dict[str, Any] = {
        "event": event,
        "time": datetime.now().isoformat(),
        "group_id": experiment.group_id,
        "run_id": experiment.run_id,
        "evaluator": evaluator_name,
        "eval_config": experiment,
        "experiment": source_experiment or experiment,
    }

    if message is not None:
        payload["message"] = message

    if result_path is not None:
        payload["result_path"] = result_path

    with plan_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False, default=_json_default))
        f.write("\n")
