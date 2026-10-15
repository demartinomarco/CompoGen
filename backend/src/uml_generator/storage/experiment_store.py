from __future__ import annotations

"""
Module for managing the storage and retrieval of UML generation experiments.

This module provides functionality to organize experiments into groups based on
model configurations, persist experiment results (including prompts and diagrams),
and load the most recent complete experiments from the filesystem.
"""

import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from pydantic import TypeAdapter

from uml_generator.domains.models import Experiment, ModelConfig
from uml_generator.storage.json_io import dump_json, load_json, timestamp_slug

_MODEL_CONFIG_ADAPTER = TypeAdapter(ModelConfig)


def model_config_from_dict(data: dict[str, Any]) -> ModelConfig:
    """
    Validates and converts a dictionary into a ModelConfig instance.

    Args:
        data: A dictionary containing model configuration data.

    Returns:
        A validated ModelConfig instance.
    """
    return _MODEL_CONFIG_ADAPTER.validate_python(data)


_EXPERIMENT_ADAPTER = TypeAdapter(Experiment)


def experiment_from_dict(data: dict[str, Any]) -> Experiment:
    """
    Validates and converts a dictionary into an Experiment instance.

    Args:
        data: A dictionary containing experiment data.

    Returns:
        A validated Experiment instance.
    """
    return _EXPERIMENT_ADAPTER.validate_python(data)


def _copy_settings_dir(
    destination_dir: Path, settings_source: Path = Path("./settings")
) -> None:
    """
    Copies the settings directory to a destination directory.

    Args:
        destination_dir: The directory where settings should be copied.
        settings_source: The source directory of the settings. Defaults to "./settings".
    """
    if not settings_source.exists():
        return
    shutil.copytree(settings_source, destination_dir / "settings", dirs_exist_ok=True)


def create_experiment_group(
    root_dir: Path,
    config: ModelConfig,
    build_group_id: Callable[[ModelConfig], str],
) -> Path:
    """
    Creates a directory structure for an experiment group.

    Args:
        root_dir: The root directory for storing all experiments.
        config: The model configuration for the group.
        build_group_id: A callable that generates a group ID from a ModelConfig.

    Returns:
        The path to the created group directory.
    """
    group_id = build_group_id(config)
    group_dir = root_dir / "groups" / group_id
    group_dir.mkdir(parents=True, exist_ok=True)

    dump_json(
        group_dir / "group_config.json",
        {
            "group_id": group_id,
            "model_config": config,
            "created_at": datetime.now(),
        },
    )

    _copy_settings_dir(group_dir)
    (group_dir / "runs").mkdir(exist_ok=True)

    return group_dir


def write_experiment_result(
    root_dir: Path,
    experiment: Experiment,
    prompt: str,
) -> Path:
    """
    Persists the result of an experiment to the filesystem.

    Saves the experiment metadata, the prompt used, the generated PlantUML diagram,
    and a status file marking the run as complete.

    Args:
        root_dir: The root directory for storing all experiments.
        experiment: The experiment data to persist.
        prompt: The prompt used to generate the diagram.

    Returns:
        The path to the directory where the result was written.
    """
    run_attempt_dir = (
        root_dir
        / "groups"
        / experiment.group_id
        / "runs"
        / experiment.run_id
        / timestamp_slug(experiment.date)
    )
    run_attempt_dir.mkdir(parents=True, exist_ok=True)

    dump_json(run_attempt_dir / "experiment.json", experiment)

    (run_attempt_dir / "prompt.txt").write_text(
        prompt,
        encoding="utf-8",
    )

    (run_attempt_dir / "generated_diagram.puml").write_text(
        experiment.generated_diagram,
        encoding="utf-8",
    )

    dump_json(
        run_attempt_dir / "status.json",
        {
            "state": "complete",
            "completed_at": experiment.date,
        },
    )

    return run_attempt_dir


def has_complete_experiment(root_dir: Path, group_id: str, run_id: str) -> bool:
    run_dir = root_dir / "groups" / group_id / "runs" / run_id
    if not run_dir.is_dir():
        return False

    for attempt_dir in run_dir.iterdir():
        status_path = attempt_dir / "status.json"
        if status_path.is_file() and load_json(status_path).get("state") == "complete":
            return True

    return False


def _load_complete_experiment(attempt_dir: Path) -> Experiment | None:
    """
    Attempts to load the most recent complete experiment from a run attempt directory.

    Args:
        attempt_dir: The directory containing timestamped attempt folders.

    Returns:
        An Experiment instance if a complete one is found, otherwise None.
    """
    timestamp_dirs = sorted(
        [p for p in attempt_dir.iterdir() if p.is_dir()],
        key=lambda p: p.name,
        reverse=True,
    )

    if not timestamp_dirs:
        print(f"No timestamped directories found in attempt: {attempt_dir}")
        return None

    for ts_dir in timestamp_dirs:
        status_path = ts_dir / "status.json"
        experiment_path = ts_dir / "experiment.json"

        if not status_path.exists() or not experiment_path.exists():
            print(f"Missing status or experiment file in timestamp directory: {ts_dir}")
            continue

        try:
            status = load_json(status_path)
        except Exception as e:
            print(f"Failed to load status.json in timestamp directory: {ts_dir}")
            print(f"Error: {e}")
            continue

        if status.get("state") != "complete":
            # print(f"Experiment in timestamp directory {ts_dir} is not marked as complete.")
            continue

        try:
            payload = load_json(experiment_path)
            # print(f"Loaded experiment payload from {experiment_path}: {payload}")
            return experiment_from_dict(payload)
        except Exception as e:
            print(
                f"Failed to load experiment.json in timestamp directory: {experiment_path}"
            )
            print(f"Error: {e}")
            continue

    print(
        f"No complete experiment found in timestamped directories under: {attempt_dir}"
    )
    return None


def load_all_experiments(root_dir: Path) -> list[Experiment]:
    """
    Loads the latest complete experiment for every run in every group.

    Args:
        root_dir: The root directory where experiments are stored.

    Returns:
        A list of the most recent complete Experiment instances found.
    """
    groups_root = root_dir / "groups"
    if not groups_root.exists():
        print("No groups directory found at root. Returning empty experiment list.")
        return []

    latest_by_run: dict[tuple[str, str], Experiment] = {}

    for group_dir in groups_root.iterdir():
        if not group_dir.is_dir():
            continue

        runs_dir = group_dir / "runs"
        if not runs_dir.exists():
            continue

        for run_dir in runs_dir.iterdir():
            # print(f"Checking run directory: {run_dir}")
            if not run_dir.is_dir():
                continue

            for attempt_dir in run_dir.iterdir():
                if not attempt_dir.is_dir():
                    # print(f"Skipping non-directory attempt: {attempt_dir}")
                    continue

                experiment = _load_complete_experiment(attempt_dir)
                if experiment is None:
                    # print(f"No complete experiment found in attempt: {attempt_dir}")
                    continue

                key = (experiment.group_id, experiment.run_id)
                previous = latest_by_run.get(key)

                if previous is None or experiment.date > previous.date:
                    # print(
                    #     f"Updating latest complete experiment for "
                    #     f"group={experiment.group_id}, run={experiment.run_id} "
                    #     f"to date={experiment.date} "
                    #     f"(previous date: {previous.date if previous else 'None'})"
                    # )
                    latest_by_run[key] = experiment
                # else:
                # print(
                #     f"Keeping existing experiment for "
                #     f"group={experiment.group_id}, run={experiment.run_id} "
                #     f"with newer date={previous.date}"
                # )

    return list(latest_by_run.values())
