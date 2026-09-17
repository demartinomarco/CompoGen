from __future__ import annotations

"""Few-shot example selection for UML generation prompts.

This module provides the infrastructure for selecting relevant examples from a dataset
to be used as few-shot prompts for UML diagram generation.
"""

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass

from uml_generator.storage.dataset_store import DatasetItem, get_dataset_store
from uml_generator.domains.models import TaskType
from uml_generator.prompts.seed_generator import make_sampling_seed


@dataclass(frozen=True)
class ExampleReference:
    """A reference to a few-shot example consisting of a specification and its corresponding diagram.

    Attributes:
        specification_text: The textual specification of the UML diagram.
        diagram: The PlantUML/Mermaid code for the diagram.
    """
    specification_text: str
    diagram: str


class FewShotSelector(ABC):
    """Abstract base class for selecting few-shot examples to include in prompts."""

    @abstractmethod
    def select(
        self,
        *,
        task_type: TaskType,
        dataset_item: DatasetItem,
        k: int,
        seed: int,
    ) -> list[ExampleReference]:
        """Selects k few-shot examples based on the provided task and dataset item.

        Args:
            task_type: The type of task being performed (e.g., GENERATION).
            dataset_item: The current item from the dataset for which examples are being selected.
            k: The number of examples to select.
            seed: The seed for random sampling to ensure reproducibility.

        Returns:
            A list of selected ExampleReference objects.

        Raises:
            NotImplementedError: If the method is not implemented by a subclass.
        """
        raise NotImplementedError


class StaticFewShotSelector(FewShotSelector):
    """A basic implementation of FewShotSelector that samples examples from the same dataset.

    This selector deterministically samples other dataset references for generation tasks
    and returns no examples by default for evaluation tasks.
    """

    def select(
        self,
        *,
        task_type: TaskType,
        dataset_item: DatasetItem,
        k: int,
        seed: int,
    ) -> list[ExampleReference]:
        """Samples other dataset references from the same dataset as the input item.

        Args:
            task_type: The type of task being performed.
            dataset_item: The current item from the dataset.
            k: The number of examples to select.
            seed: The seed for random sampling.

        Returns:
            A list of selected ExampleReference objects, or an empty list if k <= 0,
            if the task type is not GENERATION, or if no suitable candidates are found.
        """
        if k <= 0:
            return []

        if task_type != TaskType.GENERATION:
            return []

        # Filter examples from same dataset, excluding the current item itself.
        candidates = [
            candidate
            for candidate in get_dataset_store().values()
            if dataset_item.dataset_name == candidate.dataset_name
            and dataset_item.make_item_id() != candidate.make_item_id()
        ]

        if not candidates:
            return []

        sampling_seed = make_sampling_seed(
            root_seed=seed,
            dataset_item=dataset_item,
            k=k,
        )
        rng = random.Random(sampling_seed)

        sampled_items = rng.sample(candidates, k=min(k, len(candidates)))

        examples: list[ExampleReference] = []

        for sampled_item in sampled_items:
            base_diagrams = [
                diagram for diagram in sampled_item.diagrams if diagram.tag == "base"
            ]

            if not base_diagrams:
                continue

            selected_diagram = rng.choice(base_diagrams)

            examples.append(
                ExampleReference(
                    specification_text=sampled_item.specification_text,
                    diagram=selected_diagram.content,
                )
            )

        return examples
