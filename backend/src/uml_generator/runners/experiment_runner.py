import time
from collections import deque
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


def format_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)

    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    if minutes > 0:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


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

    total = len(jobs)
    started_at = time.monotonic()
    completed_jobs = 0
    total_job_seconds = 0.0

    window_size = 10
    recent_job_durations = deque(maxlen=window_size)

    for index, (group_id, run_id, config) in enumerate(jobs, start=1):
        progress = f"[{index}/{total}]"
        elapsed_total = time.monotonic() - started_at

        if recent_job_durations:
            avg_job_seconds = sum(recent_job_durations) / len(recent_job_durations)
            remaining_jobs = total - completed_jobs
            eta_seconds = avg_job_seconds * remaining_jobs

            avg_text = format_duration(avg_job_seconds)
            eta_text = format_duration(eta_seconds)
        else:
            avg_text = "unknown"
            eta_text = "unknown"

        print(
            f"{progress} [group={group_id}] [run={run_id}] "
            f"[elapsed={format_duration(elapsed_total)}] "
            f"[avg/job={avg_text}] [eta={eta_text}]"
        )

        create_experiment_group(
            root_dir=root_dir,
            config=config,
            build_group_id=group_id_fn,
        )

        job_started_at = time.monotonic()

        if skip_completed and experiment_exists(root_dir, group_id, run_id):
            job_duration = time.monotonic() - job_started_at
            completed_jobs += 1
            total_job_seconds += job_duration

            print(
                f"{progress} Skipping existing completed experiment: {run_id} "
                f"[job took {format_duration(job_duration)}]"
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
            print(f"{progress} Starting diagram generator")
            diagram, prompt = executor(config)
            print(f"{progress} Diagram generator finished")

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

            job_duration = time.monotonic() - job_started_at
            completed_jobs += 1
            total_job_seconds += job_duration
            recent_job_durations.append(job_duration)

            elapsed_total = time.monotonic() - started_at
            avg_job_seconds = total_job_seconds / completed_jobs
            remaining_jobs = total - completed_jobs
            eta_seconds = avg_job_seconds * remaining_jobs

            print(
                f"{progress} Completed [job took {format_duration(job_duration)}] "
                f"[elapsed={format_duration(elapsed_total)}] "
                f"[eta={format_duration(eta_seconds)}]"
            )

        except Exception as e:
            job_duration = time.monotonic() - job_started_at
            print(f"{progress} Failed after {format_duration(job_duration)}: {e}")

            append_plan_event(
                root_dir=root_dir,
                event="failed",
                group_id=group_id,
                run_id=run_id,
                config=config,
                message=str(e),
            )
            raise
