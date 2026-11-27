from __future__ import annotations

"""Model configurations and prompt builders of the LLM judges (extracted from ``llm_evaluator.py``).

Light module: it imports no inference client, so the evaluation service can build judge configs without
the replication dependencies. ``presets/evaluation/llm_evaluator.py`` re-exports these names unchanged.
"""

from pathlib import Path

from uml_generator.domains.models import (
    GeminiParams,
    LlamaCPPParams,
    MistralParams,
    ModelConfig,
    ModelHost,
    OpenAIParams,
    PromptFormat,
    TaskType,
)
from uml_generator.prompts.builders import (
    JinjaChatPromptBuilder,
    JinjaTextPromptBuilder,
    PromptBuilder,
)

template_root = Path("./resources/prompt/evaluation")

EVAL_SEED = 0  # useless


def _make_llamacpp_eval_params(
    model: str,
    *,
    max_new_tokens: int = 8,
    top_k: int = 1,
    n_ctx: int = 8192,
    temperature: float = 0.0,
    repeat_penalty: float = 1.1,
    repeat_last_n: int = 256,
) -> LlamaCPPParams:
    """Creates LlamaCPP parameters optimized for evaluation.

    Args:
        model: The model name.
        max_new_tokens: Maximum number of tokens to generate.
        top_k: Top-K sampling parameter.
        n_ctx: Context window size.
        temperature: Sampling temperature.
        repeat_penalty: Penalty for repeating tokens.
        repeat_last_n: Window size for repeat penalty.

    Returns:
        A LlamaCPPParams object.
    """
    return LlamaCPPParams(
        model_path=f"./models/{model}.gguf",
        top_k=top_k,
        n_ctx=n_ctx,
        temperature=temperature,
        max_new_tokens=max_new_tokens,
        repeat_penalty=repeat_penalty,
        repeat_last_n=repeat_last_n,
        stop=["."],
        grammar_constrained_generation=True,
        grammar_path="./resources/prompt/evaluation/grammar.gbnf",
    )


def _make_openai_eval_params() -> OpenAIParams:
    """Creates OpenAI parameters optimized for evaluation.

    Returns:
        An OpenAIParams object.
    """
    return OpenAIParams(temperature=0.0)


def _make_gemini_eval_params() -> GeminiParams:
    """Creates Gemini parameters optimized for evaluation.

    Returns:
        A GeminiParams object.
    """
    return GeminiParams(temperature=0.0, top_k=1)


def _make_mistral_eval_params() -> MistralParams:
    """Creates Mistral parameters optimized for evaluation.

    Returns:
        A MistralParams object.
    """
    return MistralParams(temperature=0.0, stop=["\n"])


def make_local_family_eval_config(model: str) -> ModelConfig:
    """Creates an evaluation configuration for a local LlamaCPP model.

    Args:
        model: The model name.

    Returns:
        A ModelConfig specialized for local evaluation.
    """
    prompt_format = PromptFormat.CHAT if "-it-" in model else PromptFormat.TEXT

    return ModelConfig(
        task_type=TaskType.EVALUATION,
        prompt_format=prompt_format,
        model_host=ModelHost.LLAMACPP,
        model=model,
        few_shot_k=0,
        grammar_prompting=False,
        dataset_item="unused-for-evaluation",
        seed=EVAL_SEED,
        supports_system_prompt=False,
        llamacpp=_make_llamacpp_eval_params(model),
    )


def make_remote_eval_config(host: ModelHost, model: str) -> ModelConfig:
    """Creates an evaluation configuration for a remote model.

    Args:
        host: The remote model host.
        model: The model name.

    Returns:
        A ModelConfig specialized for remote evaluation.

    Raises:
        ValueError: If the remote host is not supported.
    """
    if host == ModelHost.OPENAI:
        return ModelConfig(
            task_type=TaskType.EVALUATION,
            prompt_format=PromptFormat.CHAT,
            model_host=host,
            model=model,
            few_shot_k=0,
            grammar_prompting=False,
            dataset_item="unused-for-evaluation",
            seed=EVAL_SEED,
            supports_system_prompt=True,
            openai=_make_openai_eval_params(),
        )

    if host == ModelHost.GEMINI:
        return ModelConfig(
            task_type=TaskType.EVALUATION,
            prompt_format=PromptFormat.CHAT,
            model_host=host,
            model=model,
            few_shot_k=0,
            grammar_prompting=False,
            dataset_item="unused-for-evaluation",
            seed=EVAL_SEED,
            supports_system_prompt=True,
            gemini=_make_gemini_eval_params(),
        )

    if host == ModelHost.MISTRAL:
        return ModelConfig(
            task_type=TaskType.EVALUATION,
            prompt_format=PromptFormat.CHAT,
            model_host=host,
            model=model,
            few_shot_k=0,
            grammar_prompting=False,
            dataset_item="unused-for-evaluation",
            seed=EVAL_SEED,
            supports_system_prompt=True,
            mistral=_make_mistral_eval_params(),
        )

    raise ValueError(f"Unsupported remote all-evaluator host: {host}")


def make_judge_prompt_builder(prompt_format: PromptFormat) -> PromptBuilder:
    """The ICSA judge prompt builder of a prompt format (``build_llm_evaluator``).

    Raises:
        ValueError: If the prompt format is not supported.
    """
    if prompt_format == PromptFormat.TEXT:
        return JinjaTextPromptBuilder(
            template_path=template_root / "completion.md.jinja",
            grammar_path=template_root / "grammar.gbnf",
        )
    if prompt_format == PromptFormat.CHAT:
        return JinjaChatPromptBuilder(
            template_path=template_root / "chat.jsonl.jinja",
            grammar_path=template_root / "grammar.gbnf",
        )
    raise ValueError(f"Unsupported prompt format: {prompt_format}")
