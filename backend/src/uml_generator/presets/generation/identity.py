from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterable

from uml_generator.domains.models import ModelConfig, ModelHost, PromptFormat, TaskType
from uml_generator.runners.experiment_runner import run_experiments
from uml_generator.storage.dataset_store import DatasetItem, get_dataset_items_ids, get_dataset_store

root = Path("experiments")
polimi_dataset_root = Path("./datasets/polimi")


def build_group_id(_: ModelConfig) -> str:
    return "groundtruth__identity"


def build_run_id(cfg: ModelConfig) -> str:
    return f"{build_group_id(cfg)}__{cfg.dataset_item}__"


def generate_identity_runs() -> Iterable[ModelConfig]:
    for item_id in get_dataset_items_ids():
        yield ModelConfig(
            task_type=TaskType.GENERATION,
            prompt_format=PromptFormat.TEXT,
            model_host=ModelHost.LLAMACPP,
            model="",
            few_shot_k=0,
            grammar_prompting=False,
            dataset_item=item_id,
            seed=0,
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

        base_diagrams = [diagram for diagram in item.diagrams if diagram.tag == "base"]
        if not base_diagrams:
            raise ValueError(
                f"Dataset item '{cfg.dataset_item}' does not contain a base diagram"
            )

        if len(base_diagrams) > 1:
            raise ValueError(
                f"Dataset item '{cfg.dataset_item}' contains multiple base diagrams"
            )

        prompt = item.specification_text
        diagram = base_diagrams[0].content
        return diagram, prompt

    return run_identity_generation


def run_identity_experiments(dataset_root: Path = polimi_dataset_root) -> None:
    dataset_store = get_dataset_store()

    run_experiments(
        root_dir=root,
        config_generator=generate_identity_runs,
        run_id_fn=build_run_id,
        group_id_fn=build_group_id,
        executor=build_identity_executor(dataset_store),
        skip_completed=True,
    )