from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterable

from uml_generator.domains.models import ModelConfig, ModelHost, TaskType
from uml_generator.runners.experiment_runner import run_experiments
from uml_generator.storage.dataset_store import DatasetReference, load_dataset_store

root = Path("experiments")
polimi_dataset_root = Path("./datasets/polimi")


def build_group_id(_: ModelConfig) -> str:
    return "groundtruth__identity"


def build_run_id(cfg: ModelConfig) -> str:
    return f"{build_group_id(cfg)}__{cfg.dataset_item}__"


def generate_identity_runs(
    dataset_store: dict[str, DatasetReference],
) -> Iterable[ModelConfig]:
    for dataset_id in sorted(dataset_store.keys()):
        yield ModelConfig(
            task_type=TaskType.GENERATION,
            prompt_format=None,
            model_host=ModelHost.IDENTITY,
            model="",
            few_shot=False,
            grammar_prompting=False,
            dataset_item=dataset_id,
            seed=0,
        )


def build_identity_executor(
    dataset_store: dict[str, DatasetReference],
) -> Callable[[ModelConfig], tuple[str, str]]:
    def run_identity_generation(cfg: ModelConfig) -> tuple[str, str]:
        item: DatasetReference | None = dataset_store.get(cfg.dataset_item)
        if item is None:
            available = ", ".join(sorted(dataset_store.keys()))
            raise KeyError(
                f"Dataset item '{cfg.dataset_item}' not found in dataset store. "
                f"Available items: {available}"
            )

        prompt = item.reference_text
        diagram = item.reference_diagram
        return diagram, prompt

    return run_identity_generation


def run_identity_experiments(dataset_root: Path = polimi_dataset_root) -> None:
    dataset_store = load_dataset_store(dataset_root)

    run_experiments(
        root_dir=root,
        config_generator=lambda: generate_identity_runs(dataset_store),
        run_id_fn=build_run_id,
        group_id_fn=build_group_id,
        executor=build_identity_executor(dataset_store),
        skip_completed=True,
    )
