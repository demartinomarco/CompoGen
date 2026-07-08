from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Sequence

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
    @abstractmethod
    def generate(self, config: ModelConfig, request: PromptRequest) -> GenerationResult:
        raise NotImplementedError

    def stream_generate(
        self,
        config: ModelConfig,
        request: PromptRequest,
    ) -> Iterator[GenerationStreamEvent]:
        result = self.generate(config, request)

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
        yield metadata_event(result.metadata)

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

    def stream_generate_with_tools(
        self,
        config: ModelConfig,
        request: PromptRequest,
        *,
        tools: Sequence[ToolSpec],
        tool_executor: Callable[[ToolCall], ToolResult],
        max_tool_iterations: int,
    ) -> Iterator[GenerationStreamEvent]:
        output = self.generate_with_tools(
            config,
            request,
            tools=tools,
            tool_executor=tool_executor,
            max_tool_iterations=max_tool_iterations,
        )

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
        yield metadata_event(output.metadata)
