from __future__ import annotations

"""Module for generating identity-based UML diagrams as a ground truth baseline.

This module provides functions to configure and execute 'identity' experiments,
where the model simply returns the ground truth diagram from the dataset
without any actual generation logic, serving as a baseline for evaluation.
"""

from pathlib import Path
from typing import Callable, Iterable

from uml_generator.domains.models import ModelConfig, ModelHost, PromptFormat, TaskType
from uml_generator.runners.experiment_runner import run_experiments
from uml_generator.storage.dataset_store import (
    DatasetItem,
    get_dataset_store,
)

root = Path("experiments")


def build_group_id(_: ModelConfig) -> str:
    """Builds a group identifier for identity runs.

    Args:
        _: The model configuration.

    Returns:
        A constant string "groundtruth__identity" used to group these runs.
    """
    return "groundtruth__identity"


def build_run_id(cfg: ModelConfig) -> str:
    """Builds a unique run identifier for a specific diagram in the identity set.

    Args:
        cfg: The model configuration containing the dataset item and seed.

    Returns:
        A string combining the dataset item ID and the diagram's unique ID.
    """
    item = get_dataset_store()[cfg.dataset_item]
    diagram_id = item.diagrams[cfg.seed].make_diagram_id()
    return f"{cfg.dataset_item}__{diagram_id}"


def generate_identity_runs() -> Iterable[ModelConfig]:
    """Generates model configurations for all identity runs across the dataset.

    Yields:
        ModelConfig objects configured to use the identity host and model,
        mapping each dataset item and its diagrams to a run.
    """
    dataset_store = get_dataset_store()

    for item_id, item in dataset_store.items():
        for diagram_idx, _ in enumerate(item.diagrams):
            yield ModelConfig(
                task_type=TaskType.GENERATION,
                prompt_format=PromptFormat.TEXT,
                model_host=ModelHost.IDENTITY,
                model="identity",
                few_shot_k=0,
                grammar_prompting=False,
                dataset_item=item_id,
                seed=diagram_idx,  # identity runner uses this as diagram index
            )


def build_identity_executor(
    dataset_store: dict[str, DatasetItem],
) -> Callable[[ModelConfig], tuple[str, str]]:
    """Creates an executor function that retrieves ground truth diagrams.

    Args:
        dataset_store: A dictionary mapping item IDs to DatasetItem objects.

    Returns:
        A callable that takes a ModelConfig and returns a tuple of
        (diagram_content, specification_text).
    """
    def run_identity_generation(cfg: ModelConfig) -> tuple[str, str]:
        """Retrieves the ground truth diagram and specification for a given config.

        Args:
            cfg: The model configuration.

        Returns:
            A tuple containing the diagram content and the specification text.

        Raises:
            KeyError: If the dataset item is not found in the store.
            ValueError: If the seed (index) is out of bounds for the item's diagrams.
        """
        item = dataset_store.get(cfg.dataset_item)
        if item is None:
            available = ", ".join(sorted(dataset_store.keys()))
            raise KeyError(
                f"Dataset item '{cfg.dataset_item}' not found in dataset store. "
                f"Available items: {available}"
            )

        try:
            diagram = item.diagrams[cfg.seed].content
        except IndexError:
            raise ValueError(
                f"Dataset item '{cfg.dataset_item}' has no diagram at index {cfg.seed}"
            )

        return diagram, item.specification_text

    return run_identity_generation


def run_identity_experiments() -> None:
    """Executes the full suite of identity baseline experiments.

    This function initializes the dataset store and triggers the experiment runner
    using the identity-specific config generator, ID builders, and executor.
    """
    dataset_store = get_dataset_store()

    run_experiments(
        root_dir=root,
        config_generator=generate_identity_runs,
        run_id_fn=build_run_id,
        group_id_fn=build_group_id,
        executor=build_identity_executor(dataset_store),
        skip_completed=False,
    )
