from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path

from uml_generator.domains.models import Experiment, ModelConfig
from uml_generator.storage.experiment_store import (
    create_experiment_group,
    write_experiment_result,
)
from uml_generator.storage.plan_registry import (
    append_plan_event,
    experiment_exists,
    load_planned_job_keys,
)


def add_planned_jobs(
    root_dir: Path,
    jobs: Iterable[tuple[str, str, ModelConfig]],
) -> None:
    existing = load_planned_job_keys(root_dir)

    for group_id, run_id, config in jobs:
        key = (group_id, run_id)
        if key in existing:
            continue

        append_plan_event(
            root_dir=root_dir,
            event="planned",
            group_id=group_id,
            run_id=run_id,
            config=config,
        )
        existing.add(key)


def run_experiments(
    root_dir: Path,
    config_generator: Callable[[], Iterable[ModelConfig]],
    run_id_fn: Callable[[ModelConfig], str],
    group_id_fn: Callable[[ModelConfig], str],
    executor: Callable[[ModelConfig], tuple[str, str]],
    skip_completed: bool,
) -> None:
    configs = list(config_generator())

    jobs: list[tuple[str, str, ModelConfig]] = []
    for config in configs:
        group_id = group_id_fn(config)
        run_id = run_id_fn(config)
        jobs.append((group_id, run_id, config))

    add_planned_jobs(root_dir=root_dir, jobs=jobs)

    for group_id, run_id, config in jobs:
        print(f"[group={group_id}] [run={run_id}]")

        create_experiment_group(
            root_dir=root_dir,
            config=config,
            build_group_id=group_id_fn,
        )

        if skip_completed and experiment_exists(root_dir, group_id, run_id):
            print(f"Skipping existing completed experiment: {run_id}")
            append_plan_event(
                root_dir=root_dir,
                event="skipped",
                group_id=group_id,
                run_id=run_id,
                config=config,
                message="completed experiment already exists",
            )
            continue

        try:
            diagram, prompt = executor(config)

            experiment = Experiment(
                run_id=run_id,
                group_id=group_id,
                reference_name=config.dataset_item,
                generated_diagram=diagram,
                date=datetime.now(),
                model_config=config,
            )

            experiment_dir = write_experiment_result(
                root_dir=root_dir,
                experiment=experiment,
                prompt=prompt,
            )

            append_plan_event(
                root_dir=root_dir,
                event="completed",
                group_id=group_id,
                run_id=run_id,
                config=config,
                experiment_path=str(experiment_dir),
            )

        except Exception as e:
            append_plan_event(
                root_dir=root_dir,
                event="failed",
                group_id=group_id,
                run_id=run_id,
                config=config,
                message=str(e),
            )
            raise
