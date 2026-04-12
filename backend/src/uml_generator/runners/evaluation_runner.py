from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from uml_generator.domains.evaluation_models import EvaluationResult
from uml_generator.domains.models import Experiment
from uml_generator.storage.evaluation_store import (
    append_evaluation_plan_event,
    create_evaluations_root,
    evaluation_exists,
    evaluation_plan_key,
    load_planned_evaluation_keys,
    write_evaluation_result,
)
from uml_generator.storage.experiment_store import load_all_experiments


def _evaluator_name(method: Callable[[Experiment], Any]) -> str:
    name = getattr(method, "__name__", None)
    if isinstance(name, str) and name:
        return name
    return method.__class__.__name__


def add_planned_evaluations(
    eval_root_dir: Path,
    jobs: list[tuple[Experiment, Experiment, str]],
) -> None:
    existing = load_planned_evaluation_keys(eval_root_dir)

    for source_experiment, prepared_experiment, evaluator_name in jobs:
        key = evaluation_plan_key(
            experiment=prepared_experiment,
            evaluator_name=evaluator_name,
        )
        if key in existing:
            continue

        append_evaluation_plan_event(
            root_dir=eval_root_dir,
            event="planned",
            experiment=prepared_experiment,
            source_experiment=source_experiment,
            evaluator_name=evaluator_name,
        )
        existing.add(key)


def run_evaluation(
    experiment_root_dir: Path,
    eval_root_dir: Path,
    filter: Callable[[Experiment], bool],
    eval_parameters: Callable[[Experiment], Experiment],
    eval_methods: list[Callable[[Experiment], Any]],
    *,
    skip_completed: bool = True,
) -> None:
    experiments = load_all_experiments(experiment_root_dir)
    create_evaluations_root(eval_root_dir)

    jobs = create_and_save_jobs(eval_methods, eval_parameters, eval_root_dir, experiments, filter)

    for source_experiment, prepared_experiment, evaluator_name, eval_method in jobs:
        print(
            f"[group={prepared_experiment.group_id}] "
            f"[run={prepared_experiment.run_id}] "
            f"[evaluator={evaluator_name}]"
        )

        if skip_completed and evaluation_exists(
            eval_root_dir,
            experiment=prepared_experiment,
            evaluator_name=evaluator_name,
        ):
            print(
                f"Skipping completed evaluation: "
                f"[group={prepared_experiment.group_id}] "
                f"[run={prepared_experiment.run_id}] "
                f"[evaluator={evaluator_name}]"
            )
            append_evaluation_plan_event(
                root_dir=eval_root_dir,
                event="skipped",
                experiment=prepared_experiment,
                source_experiment=source_experiment,
                evaluator_name=evaluator_name,
                message="completed evaluation already exists",
            )
            continue

        try:
            result = eval_method(prepared_experiment)

            evaluation_result = EvaluationResult(
                experiment_run_id=prepared_experiment.run_id,
                experiment_group_id=prepared_experiment.group_id,
                evaluator_name=evaluator_name,
                evaluated_at=datetime.now(),
                result=result,
                experiment=prepared_experiment,
            )

            evaluation_dir = write_evaluation_result(
                root_dir=eval_root_dir,
                evaluation_result=evaluation_result,
            )

            append_evaluation_plan_event(
                root_dir=eval_root_dir,
                event="completed",
                experiment=prepared_experiment,
                source_experiment=source_experiment,
                evaluator_name=evaluator_name,
                result_path=str(evaluation_dir),
            )
        except Exception as e:
            append_evaluation_plan_event(
                root_dir=eval_root_dir,
                event="failed",
                experiment=prepared_experiment,
                source_experiment=source_experiment,
                evaluator_name=evaluator_name,
                message=str(e),
            )
            raise


def create_and_save_jobs(eval_methods, eval_parameters, eval_root_dir, experiments, filter):
    jobs: list[tuple[Experiment, Experiment, str, Callable[[Experiment], Any]]] = []
    for experiment in experiments:
        if not filter(experiment):
            continue

        prepared_experiment = eval_parameters(experiment)

        for eval_method in eval_methods:
            evaluator_name = _evaluator_name(eval_method)
            jobs.append(
                (
                    experiment,
                    prepared_experiment,
                    evaluator_name,
                    eval_method,
                )
            )
    add_planned_evaluations(
        eval_root_dir=eval_root_dir,
        jobs=[
            (source_experiment, prepared_experiment, evaluator_name)
            for source_experiment, prepared_experiment, evaluator_name, _ in jobs
        ],
    )
    return jobs
