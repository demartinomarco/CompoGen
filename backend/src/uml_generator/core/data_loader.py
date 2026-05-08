import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List

from uml_generator.utils.chat_message import Message

DIAGRAM_FILE_PATTERN = re.compile(r'component\w*\.puml')


@dataclass(frozen=True)
class Experiment:
    reference_diagram: str
    reference_description: str
    reference_name: str
    generated_diagram: str
    date: datetime
    path: str


@dataclass(frozen=True)
class DiagramSample:
    """One exam entry from the generation dataset."""
    id: str
    specifications: str
    diagrams: list[str] = field(default_factory=list)  # all .puml variants, sorted


def load_dataset(location: str) -> dict[str, DiagramSample]:
    """Load the generation dataset from the new directory structure.

    Expected layout::

        {location}/{exam_id}/system_specifications.txt
        {location}/{exam_id}/diagrams/component*.puml  (one or more variants)

    Returns a dict keyed by exam_id (e.g. ``'20200904'``).
    """
    samples: dict[str, DiagramSample] = {}

    for exam_id in sorted(os.listdir(location)):
        exam_path = os.path.join(location, exam_id)
        if not os.path.isdir(exam_path):
            continue

        spec_file = os.path.join(exam_path, "system_specifications.txt")
        diagrams_dir = os.path.join(exam_path, "diagrams")

        if not os.path.isfile(spec_file) or not os.path.isdir(diagrams_dir):
            continue

        with open(spec_file, "r", encoding="utf-8") as f:
            specifications = f.read().strip()

        if not specifications:
            continue

        diagrams: list[str] = []
        for fname in sorted(os.listdir(diagrams_dir)):
            if DIAGRAM_FILE_PATTERN.match(fname):
                with open(os.path.join(diagrams_dir, fname), "r", encoding="utf-8") as f:
                    content = f.read().strip()
                if content:
                    diagrams.append(content)

        if not diagrams:
            continue

        samples[exam_id] = DiagramSample(
            id=exam_id,
            specifications=specifications,
            diagrams=diagrams,
        )

    return samples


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
    datasets_location: str | list[str],
    experiments_location: str,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
) -> List[Experiment]:
    """
    Load experiments and match them with reference datasets.

    ``datasets_location`` may be a single path or a list of paths; all are
    merged into one reference dict (keys must be unique across datasets).
    """

    # ---------------------------------------------------------
    # 1. Load reference datasets
    # key: exam_id, e.g. "20200904" or "bbb"
    # Uses the first (alphabetically sorted) diagram variant as the reference.
    # ---------------------------------------------------------
    references: Dict[str, tuple[str, str]] = {}

    locations = [datasets_location] if isinstance(datasets_location, str) else datasets_location
    logging.info("Loading reference diagrams from %s", locations)
    for loc in locations:
        for exam_id, sample in load_dataset(loc).items():
            references[exam_id] = (sample.specifications, sample.diagrams[0])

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
        # 3. Walk experiment content (e.g. 20200904/...)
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
    """Build a (user, assistant) message pair per exam, using the first diagram variant."""
    dataset = load_dataset(location)
    return {
        exam_id: (
            Message.user(sample.specifications),
            Message.assistant(sample.diagrams[0]),
        )
        for exam_id, sample in dataset.items()
    }

try:
    examples: dict[str, tuple[Message, Message]] = {
        **load_examples("./resources/data/polimi_exams"),
        **load_examples("./resources/data/lissa"),
    }
except FileNotFoundError:
    examples: dict[str, tuple[Message, Message]] = {}
