# uml_generator/presets/evaluation/evaluation_common.py
from __future__ import annotations

from collections.abc import Callable

from uml_generator.domains.models import Experiment, LlamaCPPParams, ModelHost
from uml_generator.storage.dataset_store import DatasetItem, get_dataset_item

ReferenceSelector = Callable[[DatasetItem], str | None]


def sorted_base_diagrams(item: DatasetItem):
    return sorted(
        [diagram for diagram in item.diagrams if diagram.tag == "base"],
        key=lambda diagram: (diagram.version, diagram.tag),
    )


def reference_text(item: DatasetItem) -> str:
    return item.specification_text


def base_reference(index: int) -> ReferenceSelector:
    def select(item: DatasetItem) -> str | None:
        bases = sorted_base_diagrams(item)
        if index >= len(bases):
            return None
        return bases[index].content

    return select


def has_reference(selector: ReferenceSelector, experiment: Experiment) -> bool:
    return selector(get_dataset_item(experiment.model_config.dataset_item)) is not None


def is_generated_experiment(experiment: Experiment) -> bool:
    return experiment.model_config.model_host != ModelHost.IDENTITY


def group_id_for_generated_evaluation(experiment: Experiment) -> str:
    cfg = experiment.model_config
    dataset_item = get_dataset_item(cfg.dataset_item)

    parts = [
        cfg.model_host.value,
        cfg.model,
        dataset_item.dataset_name,
        f"seed-{cfg.seed}",
        f"fs-{int(cfg.few_shot_k)}",
        f"gp-{int(cfg.grammar_prompting)}",
    ]

    if isinstance(cfg.llamacpp, LlamaCPPParams):
        parts.append(f"gcd-{int(bool(cfg.llamacpp.grammar_constrained_generation))}")

    return "__".join(parts)
