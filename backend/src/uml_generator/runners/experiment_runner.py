"""Module for running sets of UML generation experiments.

This module provides functionality to plan and execute a series of experiments
by generating model configurations and running a specified executor for each.
Results are stored in the filesystem and progress is tracked.
"""

from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from uml_generator.domains.models import Experiment, ModelConfig
from uml_generator.runners.progress import JobTimer, ProgressTracker, format_duration
from uml_generator.storage.experiment_store import (
    create_experiment_group,
    has_complete_experiment,
    write_experiment_result,
)
from uml_generator.storage.plan_registry import (
    append_plan_event,
    load_planned_job_keys,
)

# An executor returns (diagram, prompt), optionally followed by generation info from the
# inference client (e.g. which model file was actually loaded).
ExecutorResult = tuple[str, str] | tuple[str, str, dict[str, Any] | None]


def add_planned_jobs(
    root_dir: Path,
    jobs: Iterable[tuple[str, str, ModelConfig]],
) -> None:
    """Registers a set of jobs as 'planned' in the experiment registry.

    Args:
        root_dir: The root directory for experiment storage.
        jobs: An iterable of tuples containing (group_id, run_id, config).
    """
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
    executor: Callable[[ModelConfig], ExecutorResult],
    skip_completed: bool,
) -> None:
    """Executes a batch of UML generation experiments.

    Generates model configurations, registers them as planned jobs, and then
    executes each job using the provided executor. Results are written to
    the root directory.

    Args:
        root_dir: The root directory for experiment storage.
        config_generator: A callable that returns an iterable of ModelConfig.
        run_id_fn: A callable that generates a unique run ID for a config.
        group_id_fn: A callable that generates a group ID for a config.
        executor: A callable that takes a ModelConfig and returns (diagram, prompt).
        skip_completed: If True, skips experiments that already have a result.

    Raises:
        Exception: Propagates any exception raised by the executor.
    """
    configs = list(config_generator())

    jobs: list[tuple[str, str, ModelConfig]] = []
    for config in configs:
        group_id = group_id_fn(config)
        run_id = run_id_fn(config)
        jobs.append((group_id, run_id, config))

    add_planned_jobs(root_dir=root_dir, jobs=jobs)

    tracker = ProgressTracker(total=len(jobs), window_size=10)

    for index, (group_id, run_id, config) in enumerate(jobs, start=1):
        print(tracker.status_line(index, group=group_id, run=run_id))

        create_experiment_group(
            root_dir=root_dir,
            config=config,
            build_group_id=group_id_fn,
        )

        timer = JobTimer()

        # completed = a complete run exists on disk, so moving a run folder away makes it run again
        if skip_completed and has_complete_experiment(root_dir, group_id, run_id):
            duration = timer.elapsed_seconds
            print(
                f"{tracker.prefix(index)} "
                f"Skipping existing completed experiment: {run_id} "
                f"[job took {format_duration(duration)}]"
            )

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
            print(f"{tracker.prefix(index)} Starting diagram generator")
            result = executor(config)
            diagram, prompt = result[0], result[1]
            generation_info = result[2] if len(result) > 2 else None
            print(f"{tracker.prefix(index)} Diagram generator finished")

            experiment = Experiment(
                run_id=run_id,
                group_id=group_id,
                generated_diagram=diagram,
                date=datetime.now(),
                model_config=config,
                generation_info=generation_info,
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

            duration = timer.elapsed_seconds
            tracker.record_job(duration)

            print(
                f"{tracker.prefix(index)} Completed "
                f"[job took {format_duration(duration)}] "
                f"[elapsed={format_duration(tracker.elapsed_seconds())}] "
                f"[eta={format_duration(tracker.eta_seconds() or 0)}]"
            )

        except Exception as e:
            duration = timer.elapsed_seconds
            print(f"{tracker.prefix(index)} Failed after {format_duration(duration)}: {e}")

            append_plan_event(
                root_dir=root_dir,
                event="failed",
                group_id=group_id,
                run_id=run_id,
                config=config,
                message=str(e),
            )
            raise