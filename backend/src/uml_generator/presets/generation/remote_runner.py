from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterable, Sequence

from uml_generator.domains.models import (
    GeminiParams,
    MistralParams,
    ModelConfig,
    ModelHost,
    OpenAIParams,
    PromptFormat,
    TaskType,
)
from uml_generator.inference.clients.chatgpt_client import OpenAIClient
from uml_generator.inference.clients.gemini_client import GeminiClient
from uml_generator.inference.clients.mistral_client import MistralClient
from uml_generator.inference.generation_executor import GenerationExecutor
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import JinjaChatPromptBuilder
from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.runners.experiment_runner import run_experiments
from uml_generator.storage.dataset_store import get_dataset_items_ids, get_dataset_store

root = Path("experiments")


def build_group_id(cfg: ModelConfig) -> str:
    return (
        f"{cfg.model_host.value}__"
        f"{cfg.model}__"
        f"fs-{int(cfg.few_shot_k)}__"
        f"gp-{int(cfg.grammar_prompting)}"
    )


def build_run_id(cfg: ModelConfig) -> str:
    return f"{cfg.dataset_item}__seed-{cfg.seed}"


def _make_openai_params(
    *,
    temperature: float = 0,
) -> OpenAIParams:
    return OpenAIParams(
        temperature=temperature,
    )


def _make_gemini_params(
    *,
    temperature: float = 1.0,
    top_k: int = 1,
) -> GeminiParams:
    return GeminiParams(
        temperature=temperature,
        top_k=top_k,
    )


def _make_mistral_params(
    *,
    temperature: float = 0,
    stop: list[str] | None = None,
) -> MistralParams:
    return MistralParams(
        temperature=temperature,
        stop=stop,
    )


def _all_remote_models() -> list[tuple[ModelHost, str, PromptFormat, bool]]:
    return [
        (ModelHost.OPENAI, "gpt-5.2-2025-12-11", PromptFormat.CHAT, True),
        (ModelHost.GEMINI, "gemini-3.1-flash-lite", PromptFormat.CHAT, True),
        (ModelHost.MISTRAL, "mistral-large-2512", PromptFormat.CHAT, True),
    ]


def generate_remote_runs(
    enabled_hosts: Sequence[ModelHost],
) -> Iterable[ModelConfig]:
    enabled_hosts_set = set(enabled_hosts)
    models = [
        (model_host, model, prompt_format, supports_system)
        for model_host, model, prompt_format, supports_system in _all_remote_models()
        if model_host in enabled_hosts_set
    ]

    dataset_items = get_dataset_items_ids()
    seeds = [21, 23, 5, 28, 96]
    shots_number = [0, 1, 2, 3]
    grammar_prompting = [True, False]

    for seed in seeds:
        for model_host, model, prompt_format, supports_system in models:
            for item in dataset_items:
                for gp in grammar_prompting:
                    for shots in shots_number:
                        yield ModelConfig(
                            task_type=TaskType.GENERATION,
                            prompt_format=prompt_format,
                            model_host=model_host,
                            model=model,
                            few_shot_k=shots,
                            grammar_prompting=gp,
                            dataset_item=item,
                            supports_system_prompt=supports_system,
                            seed=seed,
                            openai=(
                                _make_openai_params()
                                if model_host == ModelHost.OPENAI
                                else None
                            ),
                            gemini=(
                                _make_gemini_params()
                                if model_host == ModelHost.GEMINI
                                else None
                            ),
                            mistral=(
                                _make_mistral_params()
                                if model_host == ModelHost.MISTRAL
                                else None
                            ),
                        )


def run_remote_experiments(
    enabled_hosts: Sequence[ModelHost],
    config_filter: Callable[[ModelConfig], bool] | None = None,
) -> None:
    """Run the remote generation grid for the enabled hosts, or only the configs accepted by config_filter."""
    enabled_hosts_set = set(enabled_hosts)

    if not enabled_hosts_set:
        raise ValueError("enabled_hosts must contain at least one ModelHost.")

    unsupported = enabled_hosts_set - {
        ModelHost.OPENAI,
        ModelHost.GEMINI,
        ModelHost.MISTRAL,
    }
    if unsupported:
        raise ValueError(
            f"Only OPENAI, GEMINI, and MISTRAL are supported here. Got: {sorted(h.value for h in unsupported)}"
        )

    registry = ProviderRegistry(
        openai_client=OpenAIClient() if ModelHost.OPENAI in enabled_hosts_set else None,
        gemini_client=GeminiClient() if ModelHost.GEMINI in enabled_hosts_set else None,
        mistral_client=MistralClient() if ModelHost.MISTRAL in enabled_hosts_set else None,
    )

    template_root = Path("./resources/prompt/generation")
    dataset_store = get_dataset_store()

    chat_executor = GenerationExecutor(
        dataset_store=dataset_store,
        prompt_builder=JinjaChatPromptBuilder(
            template_path=template_root / "chat.jsonl.jinja",
            grammar_path=template_root / "grammar.gbnf",
        ),
        provider_registry=registry,
        few_shot_selector=StaticFewShotSelector(),
    )

    run_experiments(
        root_dir=root,
        config_generator=lambda: (
            generate_remote_runs(enabled_hosts)
            if config_filter is None
            else filter(config_filter, generate_remote_runs(enabled_hosts))
        ),
        run_id_fn=build_run_id,
        group_id_fn=build_group_id,
        executor=chat_executor,
        # resume after an interruption instead of regenerating (and paying for) completed runs
        skip_completed=True,
    )