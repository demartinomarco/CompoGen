from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class ModelHost(str, Enum):
    LLAMACPP = "llamacpp"
    GEMINI = "gemini"
    MISTRAL = "mistral"
    OPENAI = "openai"
    IDENTITY = "identity"


class PromptFormat(str, Enum):
    TEXT = "text"
    CHAT = "chat"


class TaskType(str, Enum):
    GENERATION = "generation"
    EVALUATION = "evaluation"


class AgenticMode(str, Enum):
    OFF = "off"
    MODEL_TOOLS = "model_tools"


@dataclass(frozen=True)
class AgenticConfig:
    mode: AgenticMode = AgenticMode.OFF
    max_tool_iterations: int = 4
    enabled_tools: tuple[str, ...] | None = None
    embedding_model: str | None = None
    llm_eval_few_shot_k: int = 0


@dataclass(frozen=True)
class GeminiParams:
    temperature: float | None = None
    top_k: int | None = None


@dataclass(frozen=True)
class OpenAIParams:
    temperature: float | None = None


@dataclass(frozen=True)
class MistralParams:
    temperature: float | None = None
    stop: list[str] | None = None


@dataclass(frozen=True)
class LlamaCPPParams:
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
    run_id: str
    group_id: str
    generated_diagram: str
    date: datetime
    model_config: ModelConfig
