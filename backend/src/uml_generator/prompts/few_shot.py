from __future__ import annotations

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass

from src.uml_generator.storage.dataset_store import DatasetItem, get_dataset_store
from uml_generator.domains.models import TaskType
from uml_generator.prompts.seed_generator import make_sampling_seed


@dataclass(frozen=True)
class ExampleReference:
    specification_text: str
    diagram: str


class FewShotSelector(ABC):
    @abstractmethod
    def select(
        self,
        *,
        task_type: TaskType,
        dataset_item: DatasetItem,
        k: int,
        seed: int,
    ) -> list[ExampleReference]:
        raise NotImplementedError


class StaticFewShotSelector(FewShotSelector):
    """
    Minimal selector:
    - for generation, samples other dataset references deterministically
    - for evaluation, returns no examples by default
    """

    def select(
        self,
        *,
        task_type: TaskType,
        dataset_item: DatasetItem,
        k: int,
        seed: int,
    ) -> list[ExampleReference]:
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
