from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from uml_generator.domains.models import Experiment
from uml_generator.storage.evaluation_store import (
    append_evaluation_plan_event,
    evaluation_plan_key,
    load_planned_evaluation_keys,
)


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


def create_and_save_jobs(
    eval_methods, eval_parameters, eval_root_dir, experiments, filter
):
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


def _evaluator_name(method: Callable[[Experiment], Any]) -> str:
    name = getattr(method, "__name__", None)
    if isinstance(name, str) and name:
        return name
    return method.__class__.__name__
