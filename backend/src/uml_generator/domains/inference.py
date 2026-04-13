from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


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