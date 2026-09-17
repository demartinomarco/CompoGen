from __future__ import annotations

"""Module for managing the registration and retrieval of plan events in JSONL storage.

This module provides utilities to log plan-related events (e.g., planned, completed)
to a file and load them back for verification and job tracking.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from uml_generator.domains.models import ModelConfig
from uml_generator.storage.json_io import json_default


def _plan_path(root_dir: Path) -> Path:
    """Get the path to the plan.jsonl file within the root directory.

    Args:
        root_dir: The root directory of the storage.

    Returns:
        The path to the plan.jsonl file.
    """
    return root_dir / "plan.jsonl"


def append_plan_event(
    root_dir: Path,
    *,
    event: str,
    group_id: str,
    run_id: str,
    config: ModelConfig | None = None,
    message: str | None = None,
    experiment_path: str | None = None,
) -> None:
    """Append a plan event to the JSONL storage.

    Args:
        root_dir: The root directory where the plan file is stored.
        event: The type of event being logged (e.g., "planned", "completed").
        group_id: Identifier for the group of related runs.
        run_id: Identifier for the specific run.
        config: Optional model configuration associated with the event.
        message: Optional descriptive message.
        experiment_path: Optional path to the experiment output.
    """
    plan_path = _plan_path(root_dir)
    plan_path.parent.mkdir(parents=True, exist_ok=True)

    payload: dict[str, Any] = {
        "event": event,
        "time": datetime.now().isoformat(),
        "group_id": group_id,
        "run_id": run_id,
    }

    if config is not None:
        payload["config"] = config

    if message is not None:
        payload["message"] = message

    if experiment_path is not None:
        payload["experiment_path"] = experiment_path

    with plan_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False, default=json_default))
        f.write("\n")


def load_plan_events(root_dir: Path) -> list[dict[str, Any]]:
    """Load all plan events from the JSONL storage.

    Args:
        root_dir: The root directory where the plan file is stored.

    Returns:
        A list of events, each represented as a dictionary.
    """
    plan_path = _plan_path(root_dir)
    if not plan_path.exists():
        return []

    events: list[dict[str, Any]] = []

    with plan_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    return events


def load_planned_job_keys(root_dir: Path) -> set[tuple[str, str]]:
    """Retrieve the set of (group_id, run_id) keys that have been marked as 'planned'.

    Args:
        root_dir: The root directory where the plan file is stored.

    Returns:
        A set of tuples containing (group_id, run_id) for planned jobs.
    """
    planned: set[tuple[str, str]] = set()

    for event in load_plan_events(root_dir):
        if event.get("event") != "planned":
            continue

        group_id = event.get("group_id")
        run_id = event.get("run_id")
        if isinstance(group_id, str) and isinstance(run_id, str):
            planned.add((group_id, run_id))

    return planned


def experiment_exists(root_dir: Path, group_id: str, run_id: str) -> bool:
    """Check if an experiment has been marked as 'completed' in the plan storage.

    Args:
        root_dir: The root directory where the plan file is stored.
        group_id: Identifier for the group of related runs.
        run_id: Identifier for the specific run.

    Returns:
        True if a 'completed' event exists for the given IDs, False otherwise.
    """
    for event in load_plan_events(root_dir):
        if event.get("group_id") != group_id:
            continue
        if event.get("run_id") != run_id:
            continue
        if event.get("event") == "completed":
            return True

    return False
