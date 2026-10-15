"""Module for running generation experiments with llama.cpp models.

Two experiment setups are provided: the in-process llama.cpp generation grid
(`run_llama_cpp_experiments`) and the agentic, tool-augmented generation run
served through llama-server (`run_agentic_llama_server_experiments`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from uml_generator.domains.models import (
    AgenticConfig,
    AgenticMode,
    LlamaCPPParams,
    ModelConfig,
    ModelHost,
    PromptFormat,
    TaskType,
)
from uml_generator.inference.clients.llama_server_client import LlamaServerClient
from uml_generator.inference.clients.llamacpp_client import LlamaCPPClient
from uml_generator.inference.generation_executor import (
    AgenticGenerationExecutor,
    GenerationExecutor,
)
from uml_generator.inference.llama_server_process import LlamaServerManager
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
    """Builds a group identifier for a model configuration.

    Configurations with an agentic setup get an ``agentic-<mode>`` suffix; plain
    generation configurations keep the original group ID format, so existing
    runs are still recognised as completed.

    Args:
        cfg: The model configuration.

    Returns:
        A string representing the group ID, or an empty string if llamacpp config is missing.
    """
    if cfg.llamacpp is None:
        return ""

    group_id = (
        f"{cfg.model_host.value}__"
        f"{cfg.model}__"
        f"fs-{int(cfg.few_shot_k)}__"
        f"gp-{int(cfg.grammar_prompting)}__"
        f"gcd-{int(cfg.llamacpp.grammar_constrained_generation or False)}"
    )

    if cfg.agentic is not None:
        group_id += f"__agentic-{cfg.agentic.mode.value}"

    return group_id


def build_run_id(cfg: ModelConfig) -> str:
    """Builds a run identifier for a model configuration.

    Args:
        cfg: The model configuration.

    Returns:
        A string representing the run ID.
    """
    return f"{cfg.dataset_item}__seed-{cfg.seed}"


def _make_llamacpp_params(
    model: str,
    gcd: bool,
    *,
    max_new_tokens: int = 512,
    top_k: int = 1,
    n_ctx: int = 6144,
    temperature: float = 0.3,
    repeat_penalty: float = 1.15,
    repeat_last_n: int = 256,
    stop: list[str] | None = None,
) -> LlamaCPPParams:
    """Creates in-process llama.cpp parameters for the generation grid.

    Args:
        model: The model name.
        gcd: Whether to use grammar-constrained generation.
        max_new_tokens: Maximum number of tokens to generate.
        top_k: Top-k sampling parameter.
        n_ctx: Context window size.
        temperature: Sampling temperature.
        repeat_penalty: Penalty for repeating tokens.
        repeat_last_n: Number of tokens to consider for repeat penalty.
        stop: List of stop sequences.

    Returns:
        LlamaCPPParams instance with the specified settings.
    """
    return LlamaCPPParams(
        model_path=f"./models/{model}.gguf",
        top_k=top_k,
        n_ctx=n_ctx,
        temperature=temperature,
        max_new_tokens=max_new_tokens,
        repeat_penalty=repeat_penalty,
        repeat_last_n=repeat_last_n,
        grammar_constrained_generation=gcd,
        grammar_path="./resources/prompt/generation/grammar.gbnf",
        stop=stop,
    )


def _make_llama_server_params(
    model: str,
    gcd: bool,
    *,
    max_new_tokens: int = 51200,
    top_k: int = 1,
    n_ctx: int = 8192,
    n_threads: int = 8,
    n_gpu_layers: int = 99,
    temperature: float = 0.3,
    repeat_penalty: float = 1.15,
    repeat_last_n: int = 256,
    stop: list[str] | None = None,
    reasoning_format: str | None = "deepseek",
) -> LlamaCPPParams:
    """Creates llama-server parameters for the agentic generation run.

    Args:
        model: The model name.
        gcd: Whether to use grammar-constrained generation.
        max_new_tokens: Maximum number of tokens to generate.
        top_k: Top-k sampling parameter.
        n_ctx: Context window size.
        n_threads: Number of threads to use for generation.
        n_gpu_layers: Number of layers to offload to GPU.
        temperature: Sampling temperature.
        repeat_penalty: Penalty for repeating tokens.
        repeat_last_n: Number of tokens to consider for repeat penalty.
        stop: List of stop sequences.
        reasoning_format: Format of the reasoning output.

    Returns:
        LlamaCPPParams instance with the specified settings.
    """
    return LlamaCPPParams(
        model_path=f"./models/{model}.gguf",
        grammar_path="./resources/prompt/generation/grammar.gbnf",
        top_k=top_k,
        n_ctx=n_ctx,
        n_threads=n_threads,
        n_gpu_layers=n_gpu_layers,
        temperature=temperature,
        max_new_tokens=max_new_tokens,
        repeat_penalty=repeat_penalty,
        repeat_last_n=repeat_last_n,
        grammar_constrained_generation=gcd,
        chat_format="chatml",
        stop=stop,
        server_reasoning_format=reasoning_format,
        server_jinja=True,
        parse_tool_calls=True,
        enable_thinking=False,
        preserve_thinking=False,
    )


def generate_llamacpp_runs() -> Iterable[ModelConfig]:
    """Generates the model configurations of the llama.cpp generation grid.

    Yields:
        ModelConfig instances for each combination of model, seed, dataset item, and other parameters.
    """
    models = [
        # text models
        ("Qwen3-4B-Q4_K_M", PromptFormat.TEXT, False),
        ("Qwen3-8B-Q4_K_M", PromptFormat.TEXT, False),
        ("Qwen3-14B-Q4_K_M", PromptFormat.TEXT, False),
        ("Qwen3-32B-Q4_K_M", PromptFormat.TEXT, False),
        ("gemma-3-4b-pt-q4_0", PromptFormat.TEXT, False),
        ("gemma-3-12b-pt-q4_0", PromptFormat.TEXT, False),
        ("gemma-3-27b-pt-q4_0", PromptFormat.TEXT, False),

        # chat models
        ("gemma-3-4b-it-q4_0", PromptFormat.CHAT, False),
        ("gemma-3-12b-it-q4_0", PromptFormat.CHAT, False),
        ("gemma-3-27b-it-q4_0", PromptFormat.CHAT, False),
    ]

    dataset_items = get_dataset_items_ids()
    seeds = [21, 23, 5, 28, 96]
    shots_number = [0, 1, 2, 3]
    grammar_constrained_generation = [True, False]
    grammar_prompting = [True, False]

    for seed in seeds:
        for model, prompt_format, supports_system in models:
            for item in dataset_items:
                for gcd in grammar_constrained_generation:
                    for gp in grammar_prompting:
                        for shots in shots_number:
                            yield ModelConfig(
                                task_type=TaskType.GENERATION,
                                prompt_format=prompt_format,
                                model_host=ModelHost.LLAMACPP,
                                model=model,
                                few_shot_k=shots,
                                grammar_prompting=gp,
                                dataset_item=item,
                                supports_system_prompt=supports_system,
                                seed=seed,
                                llamacpp=_make_llamacpp_params(model, gcd),
                            )


def generate_agentic_llama_server_runs(
    agentic_modes: Sequence[AgenticMode] = (AgenticMode.MODEL_TOOLS,),
) -> Iterable[ModelConfig]:
    """Generates the model configurations of the agentic llama-server run.

    Args:
        agentic_modes: The agentic modes to evaluate. Defaults to (AgenticMode.MODEL_TOOLS,).

    Yields:
        ModelConfig instances for each combination of model, seed, dataset item, and other parameters.
    """
    models = [
        # ("functionary-small-v3.2-Q4_K_M", PromptFormat.CHAT, True),
        ("Qwen3.6-27B-Q4_K_M", PromptFormat.CHAT, True),
        # ("gemma-3-270m-it-Q4_K_M", PromptFormat.CHAT, False),
    ]

    dataset_items = get_dataset_items_ids()
    seeds = [21]
    shots_number = [2]
    grammar_constrained_generation = [False]
    grammar_prompting = [True]

    for seed in seeds:
        for model, prompt_format, supports_system in models:
            for item in dataset_items:
                for gcd in grammar_constrained_generation:
                    for gp in grammar_prompting:
                        for shots in shots_number:
                            for agentic_mode in agentic_modes:
                                yield ModelConfig(
                                    task_type=TaskType.GENERATION,
                                    prompt_format=prompt_format,
                                    model_host=ModelHost.LLAMACPP,
                                    model=model,
                                    few_shot_k=shots,
                                    grammar_prompting=gp,
                                    dataset_item=item,
                                    supports_system_prompt=supports_system,
                                    seed=seed,
                                    agentic=AgenticConfig(mode=agentic_mode),
                                    llamacpp=_make_llama_server_params(model, gcd),
                                )


def _filtered(
    configs: Iterable[ModelConfig],
    config_filter: Callable[[ModelConfig], bool] | None,
) -> Iterable[ModelConfig]:
    return configs if config_filter is None else filter(config_filter, configs)


def _make_routed_executor(
    registry: ProviderRegistry,
    executor_cls: type[GenerationExecutor],
) -> Callable[[ModelConfig], tuple[str, str, dict[str, Any] | None]]:
    """Builds an executor that routes each config to a text or chat prompt executor.

    Args:
        registry: The provider registry holding the inference client.
        executor_cls: The generation executor class to instantiate.

    Returns:
        A callable running the generation for a model configuration.
    """
    template_root = Path("./resources/prompt/generation")
    dataset_store = get_dataset_store()

    text_executor = executor_cls(
        dataset_store=dataset_store,
        prompt_builder=JinjaTextPromptBuilder(
            template_path=template_root / "completion.md.jinja",
            grammar_path=template_root / "grammar.gbnf",
        ),
        provider_registry=registry,
        few_shot_selector=StaticFewShotSelector(),
    )

    chat_executor = executor_cls(
        dataset_store=dataset_store,
        prompt_builder=JinjaChatPromptBuilder(
            template_path=template_root / "chat.jsonl.jinja",
            grammar_path=template_root / "grammar.gbnf",
        ),
        provider_registry=registry,
        few_shot_selector=StaticFewShotSelector(),
    )

    def routed_executor(cfg: ModelConfig) -> tuple[str, str, dict[str, Any] | None]:
        if cfg.prompt_format == PromptFormat.TEXT:
            return text_executor(cfg)
        if cfg.prompt_format == PromptFormat.CHAT:
            return chat_executor(cfg)
        raise ValueError(f"Unsupported prompt format: {cfg.prompt_format}")

    return routed_executor


def run_llama_cpp_experiments(config_filter: Callable[[ModelConfig], bool] | None = None) -> None:
    """Run the llama.cpp generation grid, or only the configs accepted by config_filter."""
    registry = ProviderRegistry(
        llamacpp_client=LlamaCPPClient(),
    )

    run_experiments(
        root_dir=root,
        config_generator=lambda: _filtered(generate_llamacpp_runs(), config_filter),
        run_id_fn=build_run_id,
        group_id_fn=build_group_id,
        executor=_make_routed_executor(registry, GenerationExecutor),
        skip_completed=True,
    )


def run_agentic_llama_server_experiments() -> None:
    """Sets up and runs the agentic generation experiments using the llama.cpp server.

    This function initializes the LlamaServerManager, configures the provider registry,
    sets up executors for text and chat prompt formats, and invokes the experiment runner.
    """
    server_manager = LlamaServerManager(
        executable="llama-server",
        host="127.0.0.1",
        port=8080,
        default_ctx_size=8192,
        default_threads=8,
        default_n_gpu_layers=99,
        jinja=True,
        reasoning_format="deepseek",
        startup_timeout_s=300.0,
        log_path=root / "llama-server.log",
    )

    registry = ProviderRegistry(
        llamacpp_client=LlamaServerClient(
            server_manager=server_manager,
            model_override="local",
            enable_thinking=False,
            preserve_thinking=False,
            parse_tool_calls=True,
            reasoning_format="deepseek",
            request_timeout=None,
        ),
    )

    try:
        run_experiments(
            root_dir=root,
            config_generator=generate_agentic_llama_server_runs,
            run_id_fn=build_run_id,
            group_id_fn=build_group_id,
            executor=_make_routed_executor(registry, AgenticGenerationExecutor),
            skip_completed=False,
        )
    finally:
        server_manager.stop()
