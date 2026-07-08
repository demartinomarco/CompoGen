from __future__ import annotations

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
    return GenerationStreamEvent(type="messages", data={"messages": messages})


def step_event(step: AgenticStep) -> GenerationStreamEvent:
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


def metadata_event(metadata: GenerationMetadata) -> GenerationStreamEvent:
    return GenerationStreamEvent(type="metadata", data={"metadata": metadata})


def done_event() -> GenerationStreamEvent:
    return GenerationStreamEvent(type="done", data={})


def collect_generation_stream(
    events: Iterable[GenerationStreamEvent],
) -> tuple[GenerationResult, dict[str, Any], AgenticOutput | None]:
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
    if is_dataclass(content):
        return asdict(content)

    return content


def _event_to_step(event: GenerationStreamEvent) -> AgenticStep | None:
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
