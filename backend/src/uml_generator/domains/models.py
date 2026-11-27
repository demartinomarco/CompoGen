"""Domain models for the UML generator.

This module defines the data structures and enumerations used to configure
LLM models, prompt formats, task types, and experimental runs.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any


class ModelHost(str, Enum):
    """Supported LLM hosting providers."""
    LLAMACPP = "llamacpp"
    GEMINI = "gemini"
    MISTRAL = "mistral"
    OPENAI = "openai"
    IDENTITY = "identity"


class PromptFormat(str, Enum):
    """Formats available for LLM prompts."""
    TEXT = "text"
    CHAT = "chat"


class TaskType(str, Enum):
    """Types of tasks the LLM can perform."""
    GENERATION = "generation"
    EVALUATION = "evaluation"


class AgenticMode(str, Enum):
    """Operating modes for agentic LLM behavior."""
    OFF = "off"
    MODEL_TOOLS = "model_tools"


@dataclass(frozen=True)
class AgenticConfig:
    """Configuration for agentic capabilities.

    Attributes:
        mode: The agentic operating mode.
        max_tool_iterations: Maximum number of tool calls per turn.
        enabled_tools: Tuple of tool names enabled for the agent.
        embedding_model: The model used for embeddings.
        llm_eval_few_shot_k: Number of few-shot examples for LLM evaluation.
    """
    mode: AgenticMode = AgenticMode.OFF
    max_tool_iterations: int = 4
    enabled_tools: tuple[str, ...] | None = None
    embedding_model: str | None = None
    llm_eval_few_shot_k: int = 0


@dataclass(frozen=True)
class GeminiParams:
    """Parameters specific to Google Gemini models.

    Attributes:
        temperature: Sampling temperature.
        top_k: Max number of tokens to sample from.
    """
    temperature: float | None = None
    top_k: int | None = None


@dataclass(frozen=True)
class OpenAIParams:
    """Parameters specific to OpenAI models.

    Attributes:
        temperature: Sampling temperature.
    """
    temperature: float | None = None


@dataclass(frozen=True)
class MistralParams:
    """Parameters specific to Mistral models.

    Attributes:
        temperature: Sampling temperature.
        stop: List of sequences that trigger stop generation.
    """
    temperature: float | None = None
    stop: list[str] | None = None


@dataclass(frozen=True)
class LlamaCPPParams:
    """Parameters specific to llama.cpp.

    Attributes:
        mode: Execution mode.
        text_completion_messages_template_file: Path to the messages template file.
        model_path: Path to the model file.
        chat_format: Format for chat templates.
        n_ctx: Context window size.
        n_threads: Number of threads to use.
        n_gpu_layers: Number of layers to offload to GPU.
        cpu: Whether to run on CPU only.
        temperature: Sampling temperature.
        top_k: Max number of tokens to sample from.
        max_new_tokens: Maximum number of tokens to generate.
        repeat_penalty: Penalty for repeating tokens.
        repeat_last_n: Window size for repeat penalty.
        stop: List of sequences that trigger stop generation.
        grammar_constrained_generation: Whether to use GBNF grammar.
        grammar_path: Path to the GBNF grammar file.
        server_executable: Path to the server executable.
        server_host: Host for the server.
        server_port: Port for the server.
        server_jinja: Whether to use Jinja templates on the server.
        server_reasoning_format: Format for reasoning tokens.
        server_chat_template_file: Path to the server chat template.
        server_extra_args: Additional arguments for the server.
        enable_thinking: Whether to enable thinking/reasoning.
        preserve_thinking: Whether to keep thinking tokens in output.
        parse_tool_calls: Whether to parse tool calls from the output.
    """
    mode: str | None = None
    text_completion_messages_template_file: str | None = None
    model_path: str | None = None
    chat_format: str | None = None
    n_ctx: int | None = None
    n_threads: int | None = None
    n_gpu_layers: int | None = None
    cpu: bool | None = None
    temperature: float | None = None
    top_k: int | None = None
    max_new_tokens: int | None = None
    repeat_penalty: float | None = None
    repeat_last_n: int | None = None
    stop: list[str] | None = None
    grammar_constrained_generation: bool | None = None
    grammar_path: str | None = None

    server_executable: str | None = None
    server_host: str | None = None
    server_port: int | None = None
    server_jinja: bool | None = None
    server_reasoning_format: str | None = None
    server_chat_template_file: str | None = None
    server_extra_args: tuple[str, ...] | None = None
    enable_thinking: bool | None = None
    preserve_thinking: bool | None = None
    parse_tool_calls: bool | None = None


@dataclass(frozen=True)
class ModelConfig:
    """Configuration for a specific model run.

    Attributes:
        task_type: The type of task being performed.
        prompt_format: The format of the prompt.
        model_host: The hosting provider for the model.
        model: The identifier of the model.
        few_shot_k: Number of few-shot examples to include.
        grammar_prompting: Whether to use grammar-based prompting.
        dataset_item: The specific item from the dataset being processed.
        seed: Random seed for reproducibility.
        supports_system_prompt: Whether the model supports system prompts.
        agentic: Configuration for agentic capabilities, if enabled.
        gemini: Provider-specific parameters for Gemini.
        openai: Provider-specific parameters for OpenAI.
        mistral: Provider-specific parameters for Mistral.
        llamacpp: Provider-specific parameters for llama.cpp.
    """
    # --- task-level ---
    task_type: TaskType
    prompt_format: PromptFormat

    # --- group-level ---
    model_host: ModelHost
    model: str
    few_shot_k: int
    grammar_prompting: bool

    # --- run-level ---
    dataset_item: str
    seed: int

    # --- optional provider configs ---
    supports_system_prompt: bool | None = False
    agentic: AgenticConfig | None = None
    gemini: GeminiParams | None = None
    openai: OpenAIParams | None = None
    mistral: MistralParams | None = None
    llamacpp: LlamaCPPParams | None = None


@dataclass(frozen=True)
class PromptingOptions:
    """Prompting features beyond the ICSA grid (PLAN M1): free text, RAG, similarity few-shot, CoT layout.

    Kept **beside** ``ModelConfig`` instead of inside it: ``ModelConfig`` is serialized with
    ``dataclasses.asdict`` into ``experiment.json`` and embedded in ``EvaluationConfig``, whose
    ``stable_json`` is the evaluation-completion key, so even a new ``None`` field would change stored
    keys. Executors take ``options=None`` for the ICSA behaviour.

    Attributes:
        specification: Specification text to generate for. Required for free text
            (``ModelConfig.dataset_item == ""``); overrides the dataset item's text otherwise.
        source_item_id: Dataset item the text came from (used only for exclusion).
        few_shot_selection: ``random`` (ICSA) or ``lexical``/``semantic`` (Few-shot + RAG).
        few_shot_datasets: Datasets for few-shot examples (None = ICSA default / all for free text).
        rag_enabled: RAG reference block (only used when few-shot is off).
        rag_k: Number of RAG reference systems (RAG without few-shot).
        rag_mode: ``lexical`` or ``semantic``.
        rag_datasets: Datasets for RAG (None = all).
        rag_target: Match the query against item specifications (``spec``) or base diagrams (``diagram``).
        cot: Native thinking is on: few-shot examples go to the system message (chat) and the prompt
            asks to state the final diagram explicitly.
        exclude_item_ids: Items never used as examples (leak filter result).
        session_id: Generation session id (agentic MCP tools, M4; None = a fresh id per run).
        agentic_metrics: Metrics the agent's evaluation tool may run (``agentic.metrics``; None = any).
        agentic_reference_diagram: The user's reference diagram for the agent (``agentic.reference_diagram``);
            sent to the MCP tools only in the hidden context.
    """

    specification: str | None = None
    source_item_id: str | None = None
    few_shot_selection: str = "random"
    few_shot_datasets: tuple[str, ...] | None = None
    rag_enabled: bool = False
    rag_k: int = 3
    rag_mode: str = "lexical"
    rag_datasets: tuple[str, ...] | None = None
    rag_target: str = "spec"
    cot: bool = False
    exclude_item_ids: tuple[str, ...] = ()
    session_id: str | None = None
    agentic_metrics: tuple[str, ...] | None = None
    agentic_reference_diagram: str | None = None


@dataclass(frozen=True)
class Experiment:
    """Record of a single LLM experiment run.

    Attributes:
        run_id: Unique identifier for the run.
        group_id: Identifier for the group this run belongs to.
        generated_diagram: The diagram generated by the LLM.
        date: Timestamp of when the experiment was run.
        model_config: The configuration used for this run.
    """
    run_id: str
    group_id: str
    generated_diagram: str
    date: datetime
    model_config: ModelConfig
    # what actually served the generation (e.g. the loaded llama.cpp model), as reported by
    # the inference client; model_config only records what was requested
    generation_info: dict[str, Any] | None = None
