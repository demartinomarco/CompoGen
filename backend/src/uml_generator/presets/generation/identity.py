from __future__ import annotations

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
    return "groundtruth__identity"


def build_run_id(cfg: ModelConfig) -> str:
    item = get_dataset_store()[cfg.dataset_item]
    diagram_id = item.diagrams[cfg.seed].make_diagram_id()
    return f"{cfg.dataset_item}__{diagram_id}"


def generate_identity_runs() -> Iterable[ModelConfig]:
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
    def run_identity_generation(cfg: ModelConfig) -> tuple[str, str]:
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
    dataset_store = get_dataset_store()

    run_experiments(
        root_dir=root,
        config_generator=generate_identity_runs,
        run_id_fn=build_run_id,
        group_id_fn=build_group_id,
        executor=build_identity_executor(dataset_store),
        skip_completed=False,
    )
