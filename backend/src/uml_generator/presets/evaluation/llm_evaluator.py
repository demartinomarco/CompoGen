from __future__ import annotations

"""Module for preparing and running LLM-based evaluations of UML diagrams.

This module provides the logic to discover evaluator specifications, prepare
evaluation units, and instantiate LLM evaluators based on different model hosts
and configurations.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.models import (
    Experiment,
    GeminiParams,
    LlamaCPPParams,
    MistralParams,
    ModelConfig,
    ModelHost,
    OpenAIParams,
    PromptFormat,
    TaskType,
)
from uml_generator.evalutation.types import PreparedEvaluation
from uml_generator.inference.clients.chatgpt_client import OpenAIClient
from uml_generator.inference.clients.gemini_client import GeminiClient
from uml_generator.inference.clients.llamacpp_client import LlamaCPPClient
from uml_generator.inference.clients.mistral_client import MistralClient
from uml_generator.inference.llm_evaluator import LLMEvaluator
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.presets.evaluation.llm_evaluator_units import LLMEvaluationUnit
from uml_generator.prompts.builders import (
    JinjaChatPromptBuilder,
    JinjaTextPromptBuilder,
)
from uml_generator.runners.evaluation_runner import run_evaluation
from uml_generator.storage.dataset_store import (
    DatasetItem,
    DiagramReference,
    get_dataset_store,
)
from uml_generator.storage.experiment_store import load_all_experiments

root = Path("experiments")
template_root = Path("./resources/prompt/evaluation")

EVAL_SEED = 0  # useless

LOCAL_FAMILY_BIGGEST_MODELS: dict[str, str] = {
    "gemma-it": "gemma-3-27b-it-q4_0",
    "gemma-pt": "gemma-3-27b-pt-q4_0",
    "qwen": "Qwen3-32B-Q4_K_M",
}

REMOTE_EVALUATE_ALL_MODELS: list[tuple[ModelHost, str]] = [
    (ModelHost.GEMINI, "gemini-3.1-flash-lite"),
    (ModelHost.OPENAI, "gpt-5.2-2025-12-11"),
    (ModelHost.MISTRAL, "mistral-large-2512"),
]


@dataclass(frozen=True)
class EvaluatorSpec:
    """Specification for an LLM evaluator.

    Attributes:
        key: Unique identifier for the evaluator.
        config: Model configuration used for evaluation.
        self_eval: Whether the model evaluates its own generated diagrams.
        family: The model family this evaluator represents, if applicable.
        remote_eval_all: Whether this remote model evaluates all generated diagrams.
        base_reference_indexes: Indices of base diagrams to use for extrinsic evaluation.
    """
    key: str
    config: ModelConfig
    self_eval: bool = False
    family: str | None = None
    remote_eval_all: bool = False
    base_reference_indexes: tuple[int, ...] | None = None


class LLMEvaluationPreparator:
    """Prepares evaluation units for LLM-based evaluation.

    This class determines which experiments should be evaluated by a given
    evaluator specification and constructs the necessary PreparedEvaluation objects.
    """

    def __init__(self, spec: EvaluatorSpec):
        """Initializes the preparator with an evaluator specification.

        Args:
            spec: The specification defining the evaluator's behavior and config.
        """
        self.spec = spec

    def prepare(self, experiments: list) -> list[PreparedEvaluation]:
        """Prepares a list of evaluation tasks from a set of experiments.

        Args:
            experiments: List of experiments to consider for evaluation.

        Returns:
            A list of PreparedEvaluation objects ready for the evaluator.
        """
        dataset_store = get_dataset_store()
        prepared: list[PreparedEvaluation] = []
        seen: set[tuple[str, str, str, str | None]] = set()

        for experiment in experiments:
            if not self._should_evaluate(experiment):
                continue

            item = dataset_store.get(experiment.model_config.dataset_item)
            if item is None:
                continue

            self._append_once(
                prepared=prepared,
                seen=seen,
                experiment=experiment,
                item=item,
                eval_type="intrinsic",
                reference=None,
            )

            for reference in base_references(
                item,
                selected_base_indexes=self.spec.base_reference_indexes,
            ):
                self._append_once(
                    prepared=prepared,
                    seen=seen,
                    experiment=experiment,
                    item=item,
                    eval_type="extrinsic",
                    reference=reference,
                )

        return prepared

    def _should_evaluate(self, experiment) -> bool:
        """Determines if the current evaluator spec should evaluate a given experiment.

        Args:
            experiment: The experiment to check.

        Returns:
            True if the experiment should be evaluated, False otherwise.
        """
        cfg = experiment.model_config

        # Type 1: every LLM evaluates its own generated diagram.
        if self.spec.self_eval and evaluator_key(cfg) == self.spec.key:
            return True

        # Type 2: biggest local model in a family evaluates generated diagrams
        # from every model in its own family.
        if self.spec.family is not None and model_family(cfg) == self.spec.family:
            return True

        # Type 3: selected remote models evaluate every generated diagram.
        if self.spec.remote_eval_all:
            return True

        return False

    def _append_once(
        self,
        *,
        prepared: list[PreparedEvaluation],
        seen: set[tuple[str, str, str, str | None]],
        experiment,
        item: DatasetItem,
        eval_type: str,
        reference: DiagramReference | None,
    ) -> None:
        """Adds an evaluation unit to the prepared list if it has not been seen before.

        Args:
            prepared: The list of prepared evaluations to append to.
            seen: Set of keys used to track uniqueness of evaluations.
            experiment: The experiment being evaluated.
            item: The dataset item associated with the experiment.
            eval_type: The type of evaluation ("intrinsic" or "extrinsic").
            reference: The reference diagram for extrinsic evaluation, if any.
        """
        reference_id = reference.make_diagram_id() if reference else None

        key = (
            self.spec.key,
            experiment.group_id,
            experiment.run_id,
            eval_type,
            reference_id,
        )
        if key in seen:
            return

        seen.add(key)

        unit = LLMEvaluationUnit(
            experiment=experiment,
            specification=item.specification_text,
            eval_type=eval_type,
            reference_id=reference_id,
            reference_diagram=reference.content if reference else None,
        )

        prepared.append(
            PreparedEvaluation(
                config=EvaluationConfig(model_config=self.spec.config),
                unit=unit,
            )
        )


def base_references(
    item: DatasetItem,
    selected_base_indexes: tuple[int, ...] | None = None,
) -> list[DiagramReference]:
    """Extracts base diagram references from a dataset item.

    Args:
        item: The dataset item containing diagrams.
        selected_base_indexes: Optional indices of base diagrams to select.

    Returns:
        A list of DiagramReference objects tagged as "base".
    """
    bases = [diagram for diagram in item.diagrams if diagram.tag == "base"]

    if selected_base_indexes is None:
        return bases

    return [
        bases[base_index]
        for base_index in selected_base_indexes
        if 0 <= base_index < len(bases)
    ]


def is_generated_experiment(experiment) -> bool:
    """Checks if an experiment is a generation task.

    Args:
        experiment: The experiment to check.

    Returns:
        True if the experiment is a generation task, False otherwise.
    """
    return experiment.model_config.task_type == TaskType.GENERATION


def model_family(cfg: ModelConfig) -> str | None:
    """Identifies the model family for a given model configuration.

    Only supports LlamaCPP models.

    Args:
        cfg: The model configuration.

    Returns:
        The family name (e.g., "gemma-it") if identified, otherwise None.
    """
    if cfg.model_host != ModelHost.LLAMACPP:
        return None

    model = cfg.model

    if re.fullmatch(r"gemma-3-\d+b-it-q4_0", model):
        return "gemma-it"

    if re.fullmatch(r"gemma-3-\d+b-pt-q4_0", model):
        return "gemma-pt"

    if re.fullmatch(r"Qwen3-\d+B-Q4_K_M", model):
        return "qwen"

    return None


def evaluator_key(cfg: ModelConfig) -> str:
    """Generates a unique key for a model configuration.

    Args:
        cfg: The model configuration.

    Returns:
        A string key combining the model host and the model name.
    """
    return f"{cfg.model_host.value}__{cfg.model}"


def sanitize_evaluator_key(key: str) -> str:
    """Sanitizes an evaluator key for use in file systems.

    Args:
        key: The key to sanitize.

    Returns:
        The sanitized key with non-alphanumeric characters replaced by underscores.
    """
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", key)


def make_evaluator_name(spec: EvaluatorSpec) -> str:
    """Creates a name for the evaluator output path.

    Args:
        spec: The evaluator specification.

    Returns:
        A string representing the output path for the evaluator.
    """
    return f"llm_binary/{sanitize_evaluator_key(spec.key)}"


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


def make_eval_config_from_generation_config(cfg: ModelConfig) -> ModelConfig:
    """Converts a generation model configuration into an evaluation configuration.

    Args:
        cfg: The original generation model configuration.

    Returns:
        A new ModelConfig specialized for evaluation.

    Raises:
        ValueError: If the model host is not supported for evaluation.
    """
    model_config = replace(
        cfg,
        task_type=TaskType.EVALUATION,
        few_shot_k=0,
        grammar_prompting=False,
        dataset_item="unused-for-evaluation",
        seed=EVAL_SEED,
    )

    if cfg.model_host == ModelHost.LLAMACPP:
        return replace(
            model_config,
            llamacpp=_make_llamacpp_eval_params(cfg.model),
            gemini=None,
            openai=None,
            mistral=None,
        )

    if cfg.model_host == ModelHost.OPENAI:
        return replace(
            model_config,
            openai=_make_openai_eval_params(),
            gemini=None,
            mistral=None,
            llamacpp=None,
        )

    if cfg.model_host == ModelHost.GEMINI:
        return replace(
            model_config,
            gemini=_make_gemini_eval_params(),
            openai=None,
            mistral=None,
            llamacpp=None,
        )

    if cfg.model_host == ModelHost.MISTRAL:
        return replace(
            model_config,
            mistral=_make_mistral_eval_params(),
            openai=None,
            gemini=None,
            llamacpp=None,
        )

    raise ValueError(f"Unsupported evaluator host: {cfg.model_host}")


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


def _normalize_model_hosts(
    model_hosts: Iterable[ModelHost | str] | None,
) -> set[ModelHost] | None:
    """Normalizes a collection of model hosts to a set of ModelHost enums.

    Args:
        model_hosts: An iterable of ModelHost enums or their string representations.

    Returns:
        A set of ModelHost enums, or None if the input was None.
    """
    if model_hosts is None:
        return None

    normalized: set[ModelHost] = set()

    for host in model_hosts:
        if isinstance(host, ModelHost):
            normalized.add(host)
        else:
            normalized.add(ModelHost(host))

    return normalized


def _judged_experiment_filter(
    generator_hosts: Iterable[ModelHost | str] | None,
) -> Callable[[Experiment], bool]:
    """Generated experiments to judge, optionally only those from the given generator hosts."""
    allowed_generators = _normalize_model_hosts(generator_hosts)

    def accept(experiment: Experiment) -> bool:
        return is_generated_experiment(experiment) and (
            allowed_generators is None or experiment.model_config.model_host in allowed_generators
        )

    return accept


def discover_evaluator_specs(
    model_hosts: Iterable[ModelHost | str] | None = None,
    generator_hosts: Iterable[ModelHost | str] | None = None,
) -> list[EvaluatorSpec]:
    """Discovers and creates evaluator specifications.

    Evaluators are discovered based on:
    1. Models that generated diagrams (self-evaluation).
    2. The largest model in each local family (family evaluation).
    3. Predefined remote models (global evaluation).

    Args:
        model_hosts: Optional filter for which model hosts to include.

    Returns:
        A list of discovered EvaluatorSpec objects.
    """
    allowed_hosts = _normalize_model_hosts(model_hosts)
    judged = _judged_experiment_filter(generator_hosts)

    experiments = [
        experiment
        for experiment in load_all_experiments(root)
        if judged(experiment)
    ]

    specs_by_key: dict[str, EvaluatorSpec] = {}

    # Type 1: every LLM evaluates the diagrams it generated.
    for experiment in experiments:
        cfg = experiment.model_config
        if cfg.model_host == ModelHost.IDENTITY:
            continue

        if allowed_hosts is not None and cfg.model_host not in allowed_hosts:
            continue

        key = evaluator_key(cfg)
        specs_by_key.setdefault(
            key,
            EvaluatorSpec(
                key=key,
                config=make_eval_config_from_generation_config(cfg),
                self_eval=True,
            ),
        )

    # Type 2: biggest model in each local family evaluates its own family.
    for family, model in LOCAL_FAMILY_BIGGEST_MODELS.items():
        cfg = make_local_family_eval_config(model)

        if allowed_hosts is not None and cfg.model_host not in allowed_hosts:
            continue

        key = evaluator_key(cfg)

        previous = specs_by_key.get(key)
        specs_by_key[key] = EvaluatorSpec(
            key=key,
            config=cfg,
            self_eval=previous.self_eval if previous else False,
            family=family,
            remote_eval_all=previous.remote_eval_all if previous else False,
        )

    # Type 3: selected remote models evaluate everything.
    for host, model in REMOTE_EVALUATE_ALL_MODELS:
        cfg = make_remote_eval_config(host, model)

        if allowed_hosts is not None and cfg.model_host not in allowed_hosts:
            continue

        key = evaluator_key(cfg)

        previous = specs_by_key.get(key)
        specs_by_key[key] = EvaluatorSpec(
            key=key,
            config=cfg,
            self_eval=previous.self_eval if previous else False,
            family=previous.family if previous else None,
            remote_eval_all=True,
        )

    return list(specs_by_key.values())


def build_provider_registry(spec: EvaluatorSpec) -> ProviderRegistry:
    """Builds a ProviderRegistry based on the evaluator specification.

    Args:
        spec: The evaluator specification.

    Returns:
        A ProviderRegistry containing the appropriate inference clients.
    """
    host = spec.config.model_host

    return ProviderRegistry(
        llamacpp_client=LlamaCPPClient() if host == ModelHost.LLAMACPP else None,
        openai_client=OpenAIClient() if host == ModelHost.OPENAI else None,
        gemini_client=GeminiClient() if host == ModelHost.GEMINI else None,
        mistral_client=MistralClient() if host == ModelHost.MISTRAL else None,
    )


def build_llm_evaluator(spec: EvaluatorSpec) -> LLMEvaluator:
    """Instantiates an LLMEvaluator with the required prompt builder and registry.

    Args:
        spec: The evaluator specification.

    Returns:
        An instantiated LLMEvaluator.

    Raises:
        ValueError: If the prompt format is not supported.
    """
    if spec.config.prompt_format == PromptFormat.TEXT:
        prompt_builder = JinjaTextPromptBuilder(
            template_path=template_root / "completion.md.jinja",
            grammar_path=template_root / "grammar.gbnf",
        )
    elif spec.config.prompt_format == PromptFormat.CHAT:
        prompt_builder = JinjaChatPromptBuilder(
            template_path=template_root / "chat.jsonl.jinja",
            grammar_path=template_root / "grammar.gbnf",
        )
    else:
        raise ValueError(f"Unsupported prompt format: {spec.config.prompt_format}")

    return LLMEvaluator(
        prompt_builder=prompt_builder,
        provider_registry=build_provider_registry(spec),
    )


def run_llm_evaluations(
    model_hosts: Iterable[ModelHost | str] | None = None,
    base_reference_indexes: Iterable[int] | None = None,
    generator_hosts: Iterable[ModelHost | str] | None = None,
) -> None:
    """Run the LLM judges of model_hosts (all by default) on the generated diagrams of
    generator_hosts (all by default)."""
    normalized_base_reference_indexes = (
        tuple(base_reference_indexes) if base_reference_indexes is not None else None
    )

    judged = _judged_experiment_filter(generator_hosts)

    for spec in discover_evaluator_specs(model_hosts=model_hosts, generator_hosts=generator_hosts):
        spec = replace(
            spec,
            base_reference_indexes=normalized_base_reference_indexes,
        )

        run_evaluation(
            filter=judged,
            preparator=LLMEvaluationPreparator(spec),
            evaluator_name=make_evaluator_name(spec),
            evaluator=build_llm_evaluator(spec),
            skip_completed=True,
            n_jobs=1,
        )
