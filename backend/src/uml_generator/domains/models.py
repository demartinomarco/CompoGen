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
