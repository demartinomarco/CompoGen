from __future__ import annotations

from pathlib import Path
from typing import Iterable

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
from uml_generator.prompts.builders import (
    JinjaChatPromptBuilder,
    JinjaTextPromptBuilder,
)
from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.runners.experiment_runner import run_experiments
from uml_generator.storage.dataset_store import get_dataset_items_ids, get_dataset_store

root = Path("experiments")


def build_group_id(cfg: ModelConfig) -> str:
    if cfg.llamacpp is None:
        return ""
    return (
        f"{cfg.model_host.value}__"
        f"{cfg.model}__"
        f"fs-{int(cfg.few_shot_k)}__"
        f"gp-{int(cfg.grammar_prompting)}__"
        f"gcd-{int(cfg.llamacpp.grammar_constrained_generation or False)}"
    )


def build_run_id(cfg: ModelConfig) -> str:
    return f"{cfg.dataset_item}__seed-{cfg.seed}"


def _make_llamacpp_params(
    model: str,
    gcd: bool,
    *,
    max_new_tokens: int = 256,
    top_k: int = 1,
    n_ctx: int = 6144,
    temperature: float = 0.3,
    repeat_penalty: float = 1.15,
    repeat_last_n: int = 256,
    stop: list[str] | None = None,
) -> LlamaCPPParams:
    if stop is None:
        stop = ["```"]
    return LlamaCPPParams(
        model_path=f"./models/{model}.gguf",
        top_k=top_k,
        n_ctx=n_ctx,
        temperature=temperature,
        max_new_tokens=max_new_tokens,
        repeat_penalty=repeat_penalty,
        repeat_last_n=repeat_last_n,
        grammar_constrained_generation=gcd,
        stop=stop,
    )


def generate_llamacpp_runs() -> Iterable[ModelConfig]:
    text_models = [
        "Qwen3-4B-Q4_K_M",
        "Qwen3-8B-Q4_K_M",
        "Qwen3-14B-Q4_K_M",
        "Qwen3-32B-Q4_K_M",
        "gemma-3-4b-pt-q4_0",
        "gemma-3-12b-pt-q4_0",
        "gemma-3-27b-pt-q4_0",
    ]
    chat_models = ["gemma-3-4b-it-q4_0", "gemma-3-12b-it-q4_0", "gemma-3-27b-it-q4_0"]

    dataset_items = get_dataset_items_ids()
    seeds = [21, 23, 5, 28, 96]
    shots_number = [0, 1, 2, 3]
    grammar_constrained_generation = [True, False]

    for seed in seeds:
        for model in text_models:
            for item in dataset_items:
                for gcd in grammar_constrained_generation:
                    for shots in shots_number:
                        yield ModelConfig(
                            task_type=TaskType.GENERATION,
                            prompt_format=PromptFormat.TEXT,
                            model_host=ModelHost.LLAMACPP,
                            model=model,
                            few_shot_k=shots,
                            grammar_prompting=True,
                            dataset_item=item,
                            seed=seed,
                            llamacpp=_make_llamacpp_params(model, gcd),
                        )

    for seed in seeds:
        for model in chat_models:
            for item in dataset_items:
                for gcd in grammar_constrained_generation:
                    for shots in shots_number:
                        yield ModelConfig(
                            task_type=TaskType.GENERATION,
                            prompt_format=PromptFormat.CHAT,
                            model_host=ModelHost.LLAMACPP,
                            model=model,
                            few_shot_k=shots,
                            grammar_prompting=True,
                            dataset_item=item,
                            supports_system_prompt=True,
                            seed=seed,
                            llamacpp=_make_llamacpp_params(model, gcd),
                        )


def run_llama_cpp_experiments() -> None:
    registry = ProviderRegistry(
        llamacpp_client=LlamaCPPClient(),
    )

    template_root = Path("./resources/prompt/generation")

    dataset_store = get_dataset_store()

    text_executor = GenerationExecutor(
        dataset_store=dataset_store,
        prompt_builder=JinjaTextPromptBuilder(
            template_path=template_root / "completion.md.jinja",
            grammar_path=template_root / "grammar.gbnf",
        ),
        provider_registry=registry,
        few_shot_selector=StaticFewShotSelector(),
    )

    chat_executor = GenerationExecutor(
        dataset_store=dataset_store,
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
