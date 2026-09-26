from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any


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
    n_ctx: int | None = None
    n_threads: int | None = None
    cpu: bool | None = None
    temperature: float | None = None
    top_k: int | None = None
    max_new_tokens: int | None = None
    repeat_penalty: float | None = None
    repeat_last_n: int | None = None
    stop: list[str] | None = None
    grammar_constrained_generation: bool | None = None
    grammar_path: str | None = None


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
    # what actually served the generation (e.g. the loaded llama.cpp model), as reported by
    # the inference client; model_config only records what was requested
    generation_info: dict[str, Any] | None = None
