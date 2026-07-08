from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class ToolSpec:
    """Provider-agnostic tool declaration.

    The schema is intentionally JSON-Schema-like so each provider adapter can
    map it to its own native tool/function declaration format.
    """

    name: str
    description: str
    input_schema: dict[str, Any]

    def as_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema,
            },
        }


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    name: str
    content: dict[str, Any]


@dataclass(frozen=True)
class AgenticToolCall:
    id: str
    name: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class AgenticToolResult:
    callId: str
    name: str
    success: bool
    response: dict[str, Any]


@dataclass(frozen=True)
class AgenticStep:
    type: Literal["thinking", "output", "tool_call", "tool_result"]
    content: str | AgenticToolCall | AgenticToolResult
    timestamp: str


class StopReason(str, Enum):
    STOP = "stop"
    MAX_TOKENS = "max_tokens"
    MAX_TOOL_CALLS = "max_tool_calls"
    TOOL_CALLS = "tool_calls"
    CONTENT_FILTER = "content_filter"
    ERROR = "error"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    reasoning_tokens: int = 0



StreamEventType = Literal[
    "messages",
    "thinking",
    "output",
    "tool_call",
    "tool_result",
    "metadata",
    "error",
    "done",
]


@dataclass(frozen=True)
class GenerationStreamEvent:
    type: StreamEventType
    data: dict[str, Any]

@dataclass(frozen=True)
class GenerationMetadata:
    stop_reason: StopReason = StopReason.UNKNOWN
    token_usage: TokenUsage = field(default_factory=TokenUsage)
    raw_finish_reason: str | None = None


@dataclass(frozen=True)
class AgenticOutput:
    steps: list[AgenticStep]
    finalOutput: str
    duration: int
    metadata: GenerationMetadata = field(default_factory=GenerationMetadata)
    finalOutputBestEffort: bool = False
    finalOutputSource: str | None = None


@dataclass(frozen=True)
class GenerationResult:
    text: str
    thoughts: list[str] = field(default_factory=list)
    metadata: GenerationMetadata = field(default_factory=GenerationMetadata)


@dataclass(frozen=True)
class PromptRequest:
    """
    Provider-agnostic request.

    Exactly one of:
    - prompt_text
    - messages
    must be set.
    """

    prompt_text: str | None = None
    messages: list[ChatMessage] | None = None

    def __post_init__(self) -> None:
        has_text = self.prompt_text is not None
        has_messages = self.messages is not None
        if has_text == has_messages:
            raise ValueError("Exactly one of prompt_text or messages must be set.")
