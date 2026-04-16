from __future__ import annotations

from pathlib import Path
from typing import Iterable

from src.uml_generator.storage.dataset_store import load_dataset_store
from uml_generator.domains.models import (
    LlamaCPPParams,
    ModelConfig,
    ModelHost,
    PromptFormat,
    TaskType,
)
from uml_generator.inference.clients.llamacpp_client import LlamaCPPClient
from uml_generator.inference.generation_executor import GenerationExecutor
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import JinjaTextPromptBuilder, JinjaChatPromptBuilder
from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.runners.experiment_runner import run_experiments

root = Path("experiments")
dataset_root = Path("./resources/data/")


def build_group_id(cfg: ModelConfig) -> str:
    return (
        f"{cfg.model_host.value}__"
        f"{cfg.model}__"
        f"fewshot-{int(cfg.few_shot_k)}__"
        f"grammar-{int(cfg.grammar_prompting)}"
    )


def build_run_id(cfg: ModelConfig) -> str:
    return f"{build_group_id(cfg)}__{cfg.dataset_item}__seed-{cfg.seed}"


def generate_llamacpp_runs() -> Iterable[ModelConfig]:
    text_models = ["gemma4-20b"]
    chat_models = ["qwen-3-20b"]
    dataset_store = load_dataset_store(dataset_root)

    dataset_items = dataset_store.keys()
    seeds = [0, 1, 2]

    for model in text_models:
        for item in dataset_items:
            for seed in seeds:
                yield ModelConfig(
                    task_type=TaskType.GENERATION,
                    prompt_format=PromptFormat.TEXT,
                    model_host=ModelHost.LLAMACPP,
                    model=model,
                    few_shot_k=2,
                    grammar_prompting=True,
                    dataset_item=item,
                    seed=seed,
                    llamacpp=LlamaCPPParams(
                        model_path=f"./models/{model}.gguf",
                        n_ctx=4096,
                        temperature=0.3,
                        max_new_tokens=1024,
                    ),
                )

    for model in chat_models:
        for item in dataset_items:
            for seed in seeds:
                yield ModelConfig(
                    task_type=TaskType.GENERATION,
                    prompt_format=PromptFormat.CHAT,
                    model_host=ModelHost.LLAMACPP,
                    model=model,
                    few_shot_k=2,
                    grammar_prompting=True,
                    dataset_item=item,
                    supports_system_prompt=True,
                    seed=seed,
                    llamacpp=LlamaCPPParams(
                        model_path=f"./models/{model}.gguf",
                        n_ctx=4096,
                        temperature=0.3,
                        max_new_tokens=1024,
                    ),
                )


def run_llama_cpp_experiments() -> None:
    registry = ProviderRegistry(
        llamacpp_client=LlamaCPPClient(),
    )

    template_root = Path("./resources/prompt/generation")

    text_executor = GenerationExecutor.from_dataset_root(
        dataset_root=dataset_root,
        prompt_builder=JinjaTextPromptBuilder(
            template_path=template_root / "completion.md.jinja",
            grammar_path=template_root / "grammar.gbnf",
        ),
        provider_registry=registry,
        few_shot_selector=StaticFewShotSelector(),
    )

    chat_executor = GenerationExecutor.from_dataset_root(
        dataset_root=dataset_root,
        prompt_builder=JinjaChatPromptBuilder(
            template_path=template_root / "chat.jsonl.jinja",
            grammar_path=template_root / "grammar.gbnf",
        ),
        provider_registry=registry,
        few_shot_selector=StaticFewShotSelector(),
    )

    def routed_executor(cfg: ModelConfig) -> tuple[str, str]:
        if cfg.prompt_format == PromptFormat.TEXT:
            return text_executor(cfg)
        if cfg.prompt_format == PromptFormat.CHAT:
            return chat_executor(cfg)
        raise ValueError(f"Unsupported prompt format: {cfg.prompt_format}")

    run_experiments(
        root_dir=root,
        config_generator=generate_llamacpp_runs,
        run_id_fn=build_run_id,
        group_id_fn=build_group_id,
        executor=routed_executor,
        skip_completed=True,
    )
