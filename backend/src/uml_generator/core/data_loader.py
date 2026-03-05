import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List

from uml_generator.utils.chat_message import Message


@dataclass(frozen=True)
class Experiment:
    reference_diagram: str
    reference_description: str
    reference_name: str
    generated_diagram: str
    date: datetime
    path: str


@dataclass(frozen=True)
class ChatTemplateExample:
    """Single row used by the evaluation chat.jinja template."""

    specification: str
    candidate: str
    reference: str | None = None
    label: str | None = None


def load_chat_template_examples_jsonl(path: str) -> list[ChatTemplateExample]:
    """Load examples from a JSONL file using the builtin json module.

    Each line must be a JSON object containing at least:
      - specification: str
      - candidate: str
    Optional:
      - reference: str
      - label: str
    """
    examples: list[ChatTemplateExample] = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue

            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"Invalid JSON on line {lineno} of {path}: {e}") from e

            if not isinstance(obj, dict):
                raise ValueError(f"Expected JSON object on line {lineno} of {path}")

            specification = obj.get("specification")
            candidate = obj.get("candidate")
            reference = obj.get("reference")
            label = obj.get("label")

            if not isinstance(specification, str) or not specification.strip():
                raise ValueError(
                    f"Missing/invalid 'specification' on line {lineno} of {path}"
                )
            if not isinstance(candidate, str) or not candidate.strip():
                raise ValueError(
                    f"Missing/invalid 'candidate' on line {lineno} of {path}"
                )

            if reference is not None and not isinstance(reference, str):
                reference = str(reference)
            if label is not None and not isinstance(label, str):
                label = str(label)

            examples.append(
                ChatTemplateExample(
                    specification=specification,
                    candidate=candidate,
                    reference=reference,
                    label=label,
                )
            )

    return examples


def parse_timestamp(date_str: str) -> datetime | None:
    # allow "hash__YYYY-MM-DD_HH-MM-SS" (union dirs)
    try:
        if "__" in date_str:
            date_str = date_str.rsplit("__", 1)[-1]
        return datetime.strptime(date_str, "%Y-%m-%d_%H-%M-%S")
    except ValueError:
        logging.info(f"Ignoring folder: {date_str}")
        return None


def load_data_to_evaluate(
    datasets_location: str,
    experiments_location: str,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
) -> List[Experiment]:
    """
    Load experiments and match them with reference datasets.
    """

    # ---------------------------------------------------------
    # 1. Load reference datasets (recursive)
    # key: "polimi/20200904"
    # ---------------------------------------------------------
    references: Dict[str, tuple[str, str]] = {}

    logging.info("Loading reference diagrams")
    for root, _, files in os.walk(datasets_location):
        if (
            "system_specifications.txt" not in files
            or "component_diagram.txt" not in files
        ):
            continue

        rel_path = os.path.relpath(root, datasets_location)

        with open(
            os.path.join(root, "system_specifications.txt"), encoding="utf-8"
        ) as f:
            description = f.read().strip()

        with open(os.path.join(root, "component_diagram.txt"), encoding="utf-8") as f:
            diagram = f.read().strip()

        if description and diagram:
            references[rel_path] = (description, diagram)

    # ---------------------------------------------------------
    # 2. Iterate over experiments (date folders)
    # ---------------------------------------------------------
    experiments: List[Experiment] = []

    logging.info(f"Loading experiments from {from_date} to {to_date}")
    for experiment_date in os.listdir(experiments_location):
        experiment_root = os.path.join(experiments_location, experiment_date)

        if not os.path.isdir(experiment_root):
            continue

        experiment_date = parse_timestamp(experiment_date)
        if not experiment_date:
            continue

        if from_date and experiment_date < from_date:
            continue
        if to_date and experiment_date > to_date:
            continue

        # -----------------------------------------------------
        # 3. Walk experiment content (polimi/20200904/...)
        # -----------------------------------------------------
        for root, _, files in os.walk(experiment_root):
            if "component_diagram.txt" not in files:
                continue

            rel_path = os.path.relpath(root, experiment_root)

            # Must exist in reference datasets
            if rel_path not in references:
                logging.warning("Reference diagram not found for " + rel_path)
                continue

            with open(
                os.path.join(root, "component_diagram.txt"),
                encoding="utf-8",
            ) as f:
                generated_diagram = f.read().strip()

            if not generated_diagram:
                continue

            reference_description, reference_diagram = references[rel_path]

            experiments.append(
                Experiment(
                    reference_diagram=reference_diagram,
                    reference_description=reference_description,
                    reference_name=rel_path,
                    generated_diagram=generated_diagram,
                    date=experiment_date,
                    path=experiment_root,
                )
            )

    logging.info(f"Loaded {len(experiments)} experiments for evaluation")
    return experiments


def get_examples(dates: list[str]) -> list[tuple[Message, Message]]:
    return [get_example(date) for date in dates]


def get_example(date: str) -> tuple[Message, Message]:
    return examples[date]


def load_examples(location: str) -> dict[str, tuple[Message, Message]]:
    example_files = {}

    for root, dirs, files in os.walk(location):
        if (
            "system_specifications.txt" not in files
            or "component_diagram.txt" not in files
        ):
            continue

        system_spec_file = os.path.join(root, "system_specifications.txt")
        component_diagram_file = os.path.join(root, "component_diagram.txt")

        with open(system_spec_file, "r", encoding="utf-8") as f:
            system_spec_content = f.read().strip()

        with open(component_diagram_file, "r", encoding="utf-8") as f:
            component_diagram_content = f.read().strip()

        if not system_spec_content or not component_diagram_content:
            continue

        user_message = Message.user(system_spec_content)
        assistant_message = Message.assistant(component_diagram_content)

        relative_dir = os.path.relpath(root, location)

        example_files[relative_dir] = (user_message, assistant_message)

    return example_files


examples: dict[str, tuple[Message, Message]] = load_examples("./resources/datasets/")
