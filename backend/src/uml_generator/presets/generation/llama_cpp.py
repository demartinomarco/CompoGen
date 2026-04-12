# experiments/llama_cpp.py
from pathlib import Path
from typing import Iterable

from uml_generator.domains.models import LlamaCPPParams, ModelConfig, ModelHost
from uml_generator.runners.experiment_runner import run_experiments
from uml_generator.storage.experiment_store import create_experiment_group

root = Path("experiments")

config = ModelConfig(
    model_host=ModelHost.LLAMACPP,
    model="gemma4-20b",
    few_shot=True,
    grammar_prompting=True,
    dataset_item="item_01",
    seed=0,
    llamacpp=LlamaCPPParams(
        n_ctx=4096,
        temperature=0.3,
    ),
)


def build_group_id(cfg: ModelConfig) -> str:
    return (
        f"{cfg.model_host.value}__"
        f"{cfg.model}__"
        f"fewshot-{int(cfg.few_shot)}__"
        f"grammar-{int(cfg.grammar_prompting)}"
    )


def build_run_id(cfg: ModelConfig) -> str:
    return f"{build_group_id(cfg)}__{cfg.dataset_item}__seed-{cfg.seed}"


def generate_llamacpp_runs() -> Iterable[ModelConfig]:
    models = ["gemma4-20b", "qwen-3-20b"]
    dataset_items = [f"item_{i:02d}" for i in range(1, 14)]
    seeds = [0, 1, 2]

    for model in models:
        for item in dataset_items:
            for seed in seeds:
                yield ModelConfig(
                    model_host=ModelHost.LLAMACPP,
                    model=model,
                    few_shot=True,
                    grammar_prompting=True,
                    dataset_item=item,
                    seed=seed,
                    llamacpp=LlamaCPPParams(
                        n_ctx=4096,
                        temperature=0.3,
                    ),
                )


def run_llm_generation(cfg: ModelConfig) -> tuple[str, str]:
    prompt = f"Generate a UML diagram for dataset item {cfg.dataset_item}"
    diagram = "@startuml\nAlice -> Bob: hello\n@enduml"
    return diagram, prompt


def run_llama_cpp_experiments():
    run_experiments(
        root_dir=root,
        config_generator=generate_llamacpp_runs,
        run_id_fn=build_run_id,
        group_id_fn=build_group_id,
        executor=run_llm_generation,
        skip_completed=True,
    )
