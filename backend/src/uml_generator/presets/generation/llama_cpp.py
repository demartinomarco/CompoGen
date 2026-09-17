from __future__ import annotations

"""Module for running experiments using llama.cpp server."""

from pathlib import Path
from typing import Iterable, Sequence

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
from uml_generator.inference.generation_executor import AgenticGenerationExecutor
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

    Args:
        cfg: The model configuration.

    Returns:
        A string representing the group ID, or an empty string if llamacpp config is missing.
    """
    if cfg.llamacpp is None:
        return ""

    agentic_mode = cfg.agentic.mode if cfg.agentic else AgenticMode.OFF

    return (
        f"{cfg.model_host.value}__"
        f"{cfg.model}__"
        f"fs-{int(cfg.few_shot_k)}__"
        f"gp-{int(cfg.grammar_prompting)}__"
        f"gcd-{int(cfg.llamacpp.grammar_constrained_generation or False)}__"
        f"agentic-{agentic_mode.value}"
    )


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
    """Creates llama.cpp parameters for the model.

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


def generate_llamacpp_runs(
    agentic_modes: Sequence[AgenticMode] = (AgenticMode.MODEL_TOOLS,),
) -> Iterable[ModelConfig]:
    """Generates a sequence of model configurations for llama.cpp runs.

    Args:
        agentic_modes: The agentic modes to evaluate. Defaults to (AgenticMode.MODEL_TOOLS,).

    Yields:
        ModelConfig instances for each combination of model, seed, dataset item, and other parameters.
    """
    models = [
        # text models
        # ("Qwen3-4B-Q4_K_M", PromptFormat.TEXT, False),
        # ("Qwen3-8B-Q4_K_M", PromptFormat.TEXT, False),
        # ("Qwen3-14B-Q4_K_M", PromptFormat.TEXT, False),
        # ("Qwen3-32B-Q4_K_M", PromptFormat.TEXT, False),
        # ("gemma-3-4b-pt-q4_0", PromptFormat.TEXT, False),
        # ("gemma-3-12b-pt-q4_0", PromptFormat.TEXT, False),
        # ("gemma-3-27b-pt-q4_0", PromptFormat.TEXT, False),
        # # chat models
        # ("gemma-3-4b-it-q4_0", PromptFormat.CHAT, False),
        # ("gemma-3-12b-it-q4_0", PromptFormat.CHAT, False),
        # ("gemma-3-27b-it-q4_0", PromptFormat.CHAT, False),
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
                                    llamacpp=_make_llamacpp_params(model, gcd),
                                )


def run_llama_cpp_experiments() -> None:
    """Sets up and runs experiments using the llama.cpp server.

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

    template_root = Path("./resources/prompt/generation")
    dataset_store = get_dataset_store()

    text_executor = AgenticGenerationExecutor(
        dataset_store=dataset_store,
        prompt_builder=JinjaTextPromptBuilder(
            template_path=template_root / "completion.md.jinja",
            grammar_path=template_root / "grammar.gbnf",
        ),
        provider_registry=registry,
        few_shot_selector=StaticFewShotSelector(),
    )

    chat_executor = AgenticGenerationExecutor(
        dataset_store=dataset_store,
        prompt_builder=JinjaChatPromptBuilder(
            template_path=template_root / "chat.jsonl.jinja",
            grammar_path=template_root / "grammar.gbnf",
        ),
        provider_registry=registry,
        few_shot_selector=StaticFewShotSelector(),
    )

    def routed_executor(cfg: ModelConfig) -> tuple[str, str]:
        """Routes a model configuration to the appropriate executor based on the prompt format.

        Args:
            cfg: The model configuration.

        Returns:
            A tuple containing the generated output and the prompt used.

        Raises:
            ValueError: If the prompt format is not supported.
        """
        if cfg.prompt_format == PromptFormat.TEXT:
            return text_executor(cfg)
        if cfg.prompt_format == PromptFormat.CHAT:
            return chat_executor(cfg)
        raise ValueError(f"Unsupported prompt format: {cfg.prompt_format}")

    try:
        run_experiments(
            root_dir=root,
            config_generator=generate_llamacpp_runs,
            run_id_fn=build_run_id,
            group_id_fn=build_group_id,
            executor=routed_executor,
            skip_completed=False,
        )
    finally:
        server_manager.stop()
