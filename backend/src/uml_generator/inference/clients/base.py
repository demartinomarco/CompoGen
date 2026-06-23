from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence

from uml_generator.domains.inference import (
    AgenticOutput,
    GenerationResult,
    PromptRequest,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from uml_generator.domains.models import ModelConfig


class InferenceClient(ABC):
    @abstractmethod
    def generate(self, config: ModelConfig, request: PromptRequest) -> GenerationResult:
        raise NotImplementedError

    def generate_with_tools(
        self,
        config: ModelConfig,
        request: PromptRequest,
        *,
        tools: Sequence[ToolSpec],
        tool_executor: Callable[[ToolCall], ToolResult],
        max_tool_iterations: int,
    ) -> AgenticOutput:
        raise NotImplementedError(
            f"{self.__class__.__name__} does not support native model tool calls."
        )
