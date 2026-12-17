from __future__ import annotations

"""Base clients for LLM inference.

This module defines the abstract base class `InferenceClient` which specifies
the interface for interacting with various LLM providers, supporting both
standard generation and tool-augmented agentic generation.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from uml_generator.domains.inference import (
    AgenticOutput,
    GenerationResult,
    GenerationStreamEvent,
    PromptRequest,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from uml_generator.domains.models import ModelConfig
from uml_generator.inference.output_selection import (
    SelectedOutput,
    select_generation_output,
)
from uml_generator.inference.streaming import metadata_event, output_event


class InferenceClient(ABC):
    """Abstract base client for LLM inference.

    Provides a common interface for generating text and interacting with models
    that support tool use.
    """

    @abstractmethod
    def generate(self, config: ModelConfig, request: PromptRequest) -> GenerationResult:
        """Generates a response from the model.

        Args:
            config: The model configuration to use.
            request: The prompt request containing messages and parameters.

        Returns:
            The result of the generation, including thoughts, text, and metadata.

        Raises:
            NotImplementedError: If the client does not implement this method.
        """
        raise NotImplementedError

    def stream_generate(
        self,
        config: ModelConfig,
        request: PromptRequest,
    ) -> Iterator[GenerationStreamEvent]:
        """Streams the generation process.

        This implementation wraps the non-streaming `generate` method and yields
        thinking events followed by the final output and metadata.

        Args:
            config: The model configuration to use.
            request: The prompt request containing messages and parameters.

        Yields:
            Events representing the thinking process, final output, and metadata.
        """
        result = self.generate(config, request)
        # Read right after the call, in the same thread (clients keep it per thread).
        info = self.generation_info()

        for thought in result.thoughts:
            yield GenerationStreamEvent(
                type="thinking",
                data={
                    "content": thought,
                },
            )

        selected = select_generation_output(
            final_text=result.text,
            stop_reason=result.metadata.stop_reason,
        )

        yield output_event(selected, result=True)
        yield metadata_event(result.metadata, generation_info=info)

    def generate_with_tools(
        self,
        config: ModelConfig,
        request: PromptRequest,
        *,
        tools: Sequence[ToolSpec],
        tool_executor: Callable[[ToolCall], ToolResult],
        max_tool_iterations: int,
    ) -> AgenticOutput:
        """Generates a response using a tool-calling loop.

        Args:
            config: The model configuration to use.
            request: The prompt request containing messages and parameters.
            tools: The set of tools available to the model.
            tool_executor: A callback to execute tool calls.
            max_tool_iterations: Maximum number of tool calls before stopping.

        Returns:
            An AgenticOutput containing the steps taken and the final result.

        Raises:
            NotImplementedError: If the client does not support native tool calls.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} does not support native model tool calls."
        )

    def stream_generate_with_tools(
        self,
        config: ModelConfig,
        request: PromptRequest,
        *,
        tools: Sequence[ToolSpec],
        tool_executor: Callable[[ToolCall], ToolResult],
        max_tool_iterations: int,
    ) -> Iterator[GenerationStreamEvent]:
        """Streams the tool-augmented generation process.

        This implementation wraps the non-streaming `generate_with_tools` method
        and yields events for each step in the agentic loop.

        Args:
            config: The model configuration to use.
            request: The prompt request containing messages and parameters.
            tools: The set of tools available to the model.
            tool_executor: A callback to execute tool calls.
            max_tool_iterations: Maximum number of tool calls before stopping.

        Yields:
            Events representing the steps of the agentic loop, the final output,
            and metadata.
        """
        output = self.generate_with_tools(
            config,
            request,
            tools=tools,
            tool_executor=tool_executor,
            max_tool_iterations=max_tool_iterations,
        )
        info = self.generation_info()

        from uml_generator.inference.streaming import step_event

        for step in output.steps:
            yield step_event(step)

        yield output_event(
            SelectedOutput(
                content=output.finalOutput,
                best_effort=output.finalOutputBestEffort,
                source=output.finalOutputSource or "model_stop",
            ),
            result=True,
            duration=output.duration,
        )
        yield metadata_event(output.metadata, generation_info=info)

    def generation_info(self) -> dict[str, Any] | None:
        """Details of what served the last generation (e.g. the loaded model), if known."""
        return None
