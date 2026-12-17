from __future__ import annotations

"""Module defining the domain models for LLM inference and agentic outputs."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    """Represents a single message in a chat conversation.

    Attributes:
        role: The role of the message sender (system, user, or assistant).
        content: The text content of the message.
    """
    role: Role
    content: str


@dataclass(frozen=True)
class ToolSpec:
    """Provider-agnostic tool declaration.

    The schema is intentionally JSON-Schema-like so each provider adapter can
    map it to its own native tool/function declaration format.

    Attributes:
        name: The unique name of the tool.
        description: A description of what the tool does.
        input_schema: The JSON schema defining the expected input parameters.
    """

    name: str
    description: str
    input_schema: dict[str, Any]

    def as_openai_tool(self) -> dict[str, Any]:
        """Converts the tool specification to the OpenAI tool format.

        Returns:
            A dictionary formatted for OpenAI's tool/function calling API.
        """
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
    """Represents a request from the LLM to call a specific tool.

    Attributes:
        call_id: A unique identifier for this specific tool call.
        name: The name of the tool being called.
        arguments: The arguments passed to the tool.
    """
    call_id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    """Represents the result of a tool execution.

    Attributes:
        call_id: The identifier of the tool call this result corresponds to.
        name: The name of the tool that was executed.
        content: The output produced by the tool.
    """
    call_id: str
    name: str
    content: dict[str, Any]


@dataclass(frozen=True)
class AgenticToolCall:
    """Represents a tool call within an agentic execution step.

    Attributes:
        id: The unique identifier of the tool call.
        name: The name of the tool being called.
        parameters: The parameters provided for the tool call.
    """
    id: str
    name: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class AgenticToolResult:
    """Represents the outcome of a tool call within an agentic execution step.

    Attributes:
        callId: The identifier of the tool call being responded to.
        name: The name of the tool that was executed.
        success: Whether the tool execution was successful.
        response: The data returned by the tool.
    """
    callId: str
    name: str
    success: bool
    response: dict[str, Any]


@dataclass(frozen=True)
class AgenticStep:
    """Represents a single step in an agentic reasoning trace.

    Attributes:
        type: The type of step (thinking, output, tool_call, or tool_result).
        content: The actual content of the step, which varies based on the type.
        timestamp: ISO 8601 timestamp of when the step occurred.
    """
    type: Literal["thinking", "output", "tool_call", "tool_result"]
    content: str | AgenticToolCall | AgenticToolResult
    timestamp: str


class StopReason(str, Enum):
    """Enumeration of reasons why a generation process stopped.
    """
    STOP = "stop"
    MAX_TOKENS = "max_tokens"
    MAX_TOOL_CALLS = "max_tool_calls"
    TOOL_CALLS = "tool_calls"
    CONTENT_FILTER = "content_filter"
    ERROR = "error"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TokenUsage:
    """Tracks the number of tokens consumed during a generation request.

    Attributes:
        input_tokens: Number of tokens in the prompt.
        output_tokens: Number of tokens generated in the response.
        total_tokens: Sum of input and output tokens.
        reasoning_tokens: Number of tokens used for internal reasoning (if applicable).
    """
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    reasoning_tokens: int = 0



StreamEventType = Literal[
    "delta",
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
    """Represents a single event emitted during a streaming generation.

    Attributes:
        type: The type of event being emitted.
        data: The event payload.
    """
    type: StreamEventType
    data: dict[str, Any]

@dataclass(frozen=True)
class GenerationMetadata:
    """Metadata associated with a generation result.

    Attributes:
        stop_reason: Why the generation ended.
        token_usage: Statistics on token consumption.
        raw_finish_reason: The raw finish reason string from the provider.
    """
    stop_reason: StopReason = StopReason.UNKNOWN
    token_usage: TokenUsage = field(default_factory=TokenUsage)
    raw_finish_reason: str | None = None


@dataclass(frozen=True)
class AgenticOutput:
    """The complete output of an agentic generation, including reasoning steps.

    Attributes:
        steps: The sequence of reasoning, tool calling, and result steps.
        finalOutput: The final response provided to the user.
        duration: Total duration of the agentic process in milliseconds.
        metadata: Generation metadata including token usage.
        finalOutputBestEffort: Whether the final output was a best-effort approximation.
        finalOutputSource: The source of the final output (e.g., a specific step ID).
    """
    steps: list[AgenticStep]
    finalOutput: str
    duration: int
    metadata: GenerationMetadata = field(default_factory=GenerationMetadata)
    finalOutputBestEffort: bool = False
    finalOutputSource: str | None = None


@dataclass(frozen=True)
class GenerationResult:
    """The result of a standard (non-agentic) generation request.

    Attributes:
        text: The generated response text.
        thoughts: A list of reasoning steps or 'thoughts' produced by the model.
        metadata: Generation metadata including token usage and stop reason.
    """
    text: str
    thoughts: list[str] = field(default_factory=list)
    metadata: GenerationMetadata = field(default_factory=GenerationMetadata)


@dataclass(frozen=True)
class PromptRequest:
    """Provider-agnostic request.

    Exactly one of:
    - prompt_text
    - messages
    must be set.

    Attributes:
        prompt_text: A raw text prompt.
        messages: A list of chat messages for conversation-style prompts.
    """

    prompt_text: str | None = None
    messages: list[ChatMessage] | None = None

    def __post_init__(self) -> None:
        """Validates that exactly one input method is provided.

        Raises:
            ValueError: If both prompt_text and messages are set, or if neither is set.
        """
        has_text = self.prompt_text is not None
        has_messages = self.messages is not None
        if has_text == has_messages:
            raise ValueError("Exactly one of prompt_text or messages must be set.")
