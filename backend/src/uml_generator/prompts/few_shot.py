from __future__ import annotations

import random
from abc import ABC, abstractmethod

from uml_generator.domains.models import TaskType
from uml_generator.storage.dataset_store import DatasetReference


class FewShotSelector(ABC):
    @abstractmethod
    def select(
        self,
        *,
        task_type: TaskType,
        dataset_id: str,
        dataset_store: dict[str, DatasetReference],
        k: int,
        seed: int,
    ) -> list[DatasetReference]:
        raise NotImplementedError


class StaticFewShotSelector(FewShotSelector):
    """
    Minimal selector:
    - for generation, samples other dataset references using the provided seed
    - for evaluation, returns no examples by default
    """

    def select(
        self,
        *,
        task_type: TaskType,
        dataset_id: str,
        dataset_store: dict[str, DatasetReference],
        k: int,
        seed: int,
    ) -> list[DatasetReference]:
        if k <= 0:
            return []

        if task_type != TaskType.GENERATION:
            return []

        candidates = [
            candidate
            for candidate_id, candidate in dataset_store.items()
            if candidate_id != dataset_id
        ]

        if not candidates:
            return []

        rng = random.Random(seed)
        sample_size = min(k, len(candidates))
        return rng.sample(candidates, k=sample_size)