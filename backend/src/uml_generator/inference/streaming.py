from __future__ import annotations

"""Module for handling and aggregating streaming events during UML generation inference.

This module provides utilities to create event wrappers for various stages of the
generation process (messages, steps, output, metadata) and a collector to
aggregate these events into final generation results and agentic output objects.
"""

from dataclasses import asdict, is_dataclass
from typing import Any, Iterable

from uml_generator.domains.inference import (
    AgenticOutput,
    AgenticStep,
    AgenticToolCall,
    AgenticToolResult,
    GenerationMetadata,
    GenerationResult,
    GenerationStreamEvent,
)
from uml_generator.inference.clients.agentic_tools import utc_now
from uml_generator.inference.output_selection import SelectedOutput

AGENTIC_EVENT_TYPES = {"thinking", "output", "tool_call", "tool_result"}


def messages_event(messages: list[dict[str, Any]]) -> GenerationStreamEvent:
    """Creates a streaming event containing the messages sent to the model.

    Args:
        messages: A list of message dictionaries.

    Returns:
        A GenerationStreamEvent of type 'messages'.
    """
    return GenerationStreamEvent(type="messages", data={"messages": messages})


def step_event(step: AgenticStep) -> GenerationStreamEvent:
    """Creates a streaming event for an intermediate agentic step.

    Args:
        step: The agentic step containing content and metadata.

    Returns:
        A GenerationStreamEvent of type matching the step type.
    """
    return GenerationStreamEvent(
        type=step.type,
        data={
            "content": _step_content_as_data(step.content),
            "kind": "intermediate",
            "timestamp": step.timestamp,
        },
    )


def output_event(
    selected: SelectedOutput,
    *,
    result: bool,
    duration: int | None = None,
) -> GenerationStreamEvent:
    """Creates a streaming event for generated output.

    Args:
        selected: The selected output content and metadata.
        result: Whether this output is the final result of the generation.
        duration: Optional duration of the generation in milliseconds.

    Returns:
        A GenerationStreamEvent of type 'output'.
    """
    data: dict[str, Any] = {
        "content": selected.content,
        "kind": "result" if result else "intermediate",
        "best_effort": selected.best_effort,
        "source": selected.source,
        "timestamp": utc_now(),
    }

    if duration is not None:
        data["duration"] = duration

    return GenerationStreamEvent(type="output", data=data)


def metadata_event(
    metadata: GenerationMetadata,
    generation_info: dict[str, Any] | None = None,
) -> GenerationStreamEvent:
    """Creates a streaming event containing generation metadata.

    Args:
        metadata: The metadata associated with the generation.
        generation_info: What served this generation (endpoint, model), if known. Carried in the
            event so concurrent requests on a shared client don't read each other's info.

    Returns:
        A GenerationStreamEvent of type 'metadata'.
    """
    data: dict[str, Any] = {"metadata": metadata}
    if generation_info is not None:
        data["generation_info"] = generation_info
    return GenerationStreamEvent(type="metadata", data=data)


def done_event() -> GenerationStreamEvent:
    """Creates a streaming event indicating the generation is complete.

    Returns:
        A GenerationStreamEvent of type 'done'.
    """
    return GenerationStreamEvent(type="done", data={})


def collect_generation_stream(
    events: Iterable[GenerationStreamEvent],
) -> tuple[GenerationResult, dict[str, Any], AgenticOutput | None]:
    """Aggregates a stream of events into structured generation results.

    Processes a sequence of GenerationStreamEvents to extract the final text,
    collected thoughts, sent prompt, and any intermediate agentic steps.

    Args:
        events: An iterable of streaming events.

    Returns:
        A tuple containing:
            - GenerationResult: The final consolidated result.
            - sent_prompt: The prompt messages sent to the model.
            - AgenticOutput: Structured output containing intermediate steps, if any.
    """
    sent_prompt: dict[str, Any] = {"messages": []}

    thoughts: list[str] = []
    steps: list[AgenticStep] = []

    generated_text = ""
    metadata = GenerationMetadata()

    duration = 0
    final_best_effort = False
    final_source: str | None = None

    for event in events:
        if event.type == "messages":
            sent_prompt = {"messages": list(event.data.get("messages", []))}
            continue

        if event.type == "metadata":
            raw_metadata = event.data.get("metadata")
            if isinstance(raw_metadata, GenerationMetadata):
                metadata = raw_metadata
            continue

        if event.type == "thinking":
            thought = event.data.get("content")
            if thought:
                thoughts.append(str(thought))

        if event.type == "output" and event.data.get("kind") == "result":
            generated_text = str(event.data.get("content", "") or "")
            duration = int(event.data.get("duration", 0) or 0)
            final_best_effort = bool(event.data.get("best_effort", False))
            final_source = event.data.get("source")
            continue

        if event.type in AGENTIC_EVENT_TYPES:
            step = _event_to_step(event)
            if step is not None:
                steps.append(step)

    generation_result = GenerationResult(
        text=generated_text,
        thoughts=thoughts,
        metadata=metadata,
    )

    agentic_output = None
    if steps:
        agentic_output = AgenticOutput(
            steps=steps,
            finalOutput=generated_text,
            duration=duration,
            metadata=metadata,
            finalOutputBestEffort=final_best_effort,
            finalOutputSource=final_source,
        )

    return generation_result, sent_prompt, agentic_output


def _step_content_as_data(content: Any) -> Any:
    """Converts step content to a serializable format.

    Args:
        content: The content to convert.

    Returns:
        A dictionary if content is a dataclass, otherwise the content itself.
    """
    if is_dataclass(content):
        return asdict(content)

    return content


def _event_to_step(event: GenerationStreamEvent) -> AgenticStep | None:
    """Converts a streaming event into an AgenticStep.

    Parses event data to construct tool calls, tool results, or general
    intermediate steps.

    Args:
        event: The streaming event to convert.

    Returns:
        An AgenticStep if the event is a valid agentic event, otherwise None.
    """
    if event.type not in AGENTIC_EVENT_TYPES:
        return None

    if event.type == "output" and event.data.get("kind") == "result":
        return None

    content = event.data.get("content")
    if event.type == "tool_call" and isinstance(content, dict):
        content = AgenticToolCall(
            id=str(content.get("id", "")),
            name=str(content.get("name", "")),
            parameters=dict(content.get("parameters", {}) or {}),
        )
    elif event.type == "tool_result" and isinstance(content, dict):
        content = AgenticToolResult(
            callId=str(content.get("callId", "")),
            name=str(content.get("name", "")),
            success=bool(content.get("success", False)),
            response=dict(content.get("response", {}) or {}),
        )
    elif not isinstance(content, str):
        content = str(content or "")

    return AgenticStep(
        type=event.type,  # type: ignore[arg-type]
        content=content,
        timestamp=str(event.data.get("timestamp") or utc_now()),
    )
