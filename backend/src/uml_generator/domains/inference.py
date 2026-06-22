from __future__ import annotations

from dataclasses import dataclass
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
    type: Literal["thinking", "tool_call", "tool_result"]
    content: str | AgenticToolCall | AgenticToolResult
    timestamp: str


@dataclass(frozen=True)
class AgenticOutput:
    steps: list[AgenticStep]
    finalOutput: str
    duration: int  # milliseconds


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
