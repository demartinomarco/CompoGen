from __future__ import annotations

"""Few-shot example selection for UML generation prompts.

This module provides the infrastructure for selecting relevant examples from a dataset
to be used as few-shot prompts for UML diagram generation.
"""

import random
from abc import ABC, abstractmethod
from collections.abc import Collection
from dataclasses import dataclass

from uml_generator.storage.dataset_store import DatasetItem, get_dataset_store
from uml_generator.domains.models import TaskType
from uml_generator.prompts.retrieval import ExampleRetriever, RetrievalMode
from uml_generator.prompts.seed_generator import make_sampling_seed


@dataclass(frozen=True)
class ExampleReference:
    """A reference to a few-shot example consisting of a specification and its corresponding diagram.

    Attributes:
        specification_text: The textual specification of the UML diagram.
        diagram: The PlantUML/Mermaid code for the diagram.
        item_id: Dataset item id of the example (``<dataset>_<item>``), for the generation record.
        diagram_id: Diagram id within the item (``v<N>_base``).
        score: Retrieval score (similarity-based selection only).
        selector: How the example was chosen (``random``, ``lexical``, ``semantic``).
        seed: Sampling seed used by the random selector (derived from the root seed, item and k).
        reasoning: Optional reasoning trace of the example. Examples with a trace stay user/assistant
            turns under CoT, with the trace in the assistant turn (PLAN §3.4).
    """
    specification_text: str
    diagram: str
    item_id: str | None = None
    diagram_id: str | None = None
    score: float | None = None
    selector: str | None = None
    seed: int | None = None
    reasoning: str | None = None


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
        exclude_item_ids: Collection[str] = (),
        datasets: Collection[str] | None = None,
    ) -> list[ExampleReference]:
        """Selects k few-shot examples based on the provided task and dataset item.

        Args:
            task_type: The type of task being performed (e.g., GENERATION).
            dataset_item: The current item from the dataset for which examples are being selected.
                Free-text specifications use an ad-hoc item (``dataset_name == ""``, no diagrams).
            k: The number of examples to select.
            seed: The seed for random sampling to ensure reproducibility.
            exclude_item_ids: Item ids that must not be used as examples (leak filter). The current
                item is always excluded.
            datasets: Datasets to draw from. None = the current item's dataset (ICSA), or all datasets
                for an ad-hoc item.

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
        exclude_item_ids: Collection[str] = (),
        datasets: Collection[str] | None = None,
    ) -> list[ExampleReference]:
        """Samples other dataset references from the same dataset as the input item.

        With the defaults (no extra exclusions, same dataset) this is exactly the ICSA sampling.

        Args:
            task_type: The type of task being performed.
            dataset_item: The current item from the dataset.
            k: The number of examples to select.
            seed: The seed for random sampling.
            exclude_item_ids: Further item ids to leave out of the candidates.
            datasets: Datasets to sample from (None = the item's dataset, or all for an ad-hoc item).

        Returns:
            A list of selected ExampleReference objects, or an empty list if k <= 0,
            if the task type is not GENERATION, or if no suitable candidates are found.
        """
        if k <= 0:
            return []

        if task_type != TaskType.GENERATION:
            return []

        # Filter examples from same dataset, excluding the current item itself.
        if datasets is None:
            allowed = {dataset_item.dataset_name} if dataset_item.dataset_name else None
        else:
            allowed = set(datasets)
        excluded = {dataset_item.make_item_id(), *exclude_item_ids}
        candidates = [
            candidate
            for candidate in get_dataset_store().values()
            if (allowed is None or candidate.dataset_name in allowed)
            and candidate.make_item_id() not in excluded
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
                    item_id=sampled_item.make_item_id(),
                    diagram_id=selected_diagram.make_diagram_id(),
                    selector="random",
                    seed=sampling_seed,
                )
            )

        return examples


class RetrievalFewShotSelector(FewShotSelector):
    """Similarity-based few-shot selection (Few-shot + RAG, PLAN §3.4).

    The ``k`` dataset examples most similar to the current specification, through an
    ``ExampleRetriever`` (lexical BM25 or semantic embeddings), best first. Deterministic: ``seed`` is
    not used.
    """

    def __init__(
        self,
        retriever: ExampleRetriever,
        mode: RetrievalMode,
        *,
        target: str = "spec",
    ) -> None:
        self.retriever = retriever
        self.mode = mode
        self.target = target

    def select(
        self,
        *,
        task_type: TaskType,
        dataset_item: DatasetItem,
        k: int,
        seed: int,
        exclude_item_ids: Collection[str] = (),
        datasets: Collection[str] | None = None,
    ) -> list[ExampleReference]:
        """Retrieves the ``k`` examples most similar to ``dataset_item``'s specification.

        ``datasets=None`` searches all datasets (similarity, unlike random sampling, does not need the
        same-dataset restriction).
        """
        if k <= 0 or task_type != TaskType.GENERATION:
            return []
        excluded = set(exclude_item_ids)
        if dataset_item.dataset_name:
            excluded.add(dataset_item.make_item_id())
        hits = self.retriever.retrieve(
            dataset_item.specification_text,
            k=k,
            mode=self.mode,
            datasets=list(datasets) if datasets is not None else None,
            exclude_item_ids=frozenset(excluded),
            target=self.target,  # type: ignore[arg-type]
        )
        return [
            ExampleReference(
                specification_text=hit.specification,
                diagram=hit.diagram,
                item_id=hit.item_id,
                diagram_id=hit.diagram_id,
                score=hit.score,
                selector=self.mode,
            )
            for hit in hits
            if hit.item_id not in excluded
        ]
