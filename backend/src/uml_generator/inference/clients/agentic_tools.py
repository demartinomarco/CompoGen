from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from uml_generator.domains.inference import (
    AgenticOutput,
    AgenticStep,
    AgenticToolCall,
    AgenticToolResult,
    GenerationMetadata,
    StopReason,
    TokenUsage,
    ToolCall,
    ToolResult,
)
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def parse_tool_arguments(raw_arguments: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw_arguments, dict):
        return raw_arguments

    try:
        parsed = json.loads(raw_arguments or "{}")
    except json.JSONDecodeError as exc:
        return {
            "diagram": "",
            "_argument_parse_error": str(exc),
            "_raw_arguments": raw_arguments,
        }

    if isinstance(parsed, dict):
        return parsed

    return {"_raw_arguments": parsed}


def execute_tool_safely(
    *,
    tool_executor: Callable[[ToolCall], ToolResult],
    call: ToolCall,
) -> ToolResult:
    try:
        return tool_executor(call)
    except Exception as exc:
        return ToolResult(
            call_id=call.call_id,
            name=call.name,
            content={
                "ok": False,
                "error": type(exc).__name__,
                "message": str(exc),
            },
        )


def success_from_tool_result(result: ToolResult) -> bool:
    content = result.content if isinstance(result.content, dict) else {}

    if "ok" in content:
        return bool(content["ok"])
    if "success" in content:
        return bool(content["success"])

    return "error" not in content


def tool_result_text(tool_result: ToolResult) -> str:
    content = json.dumps(
        tool_result.content,
        ensure_ascii=False,
        indent=2,
    )

    return (
        f"<tool_result name={tool_result.name} call_id={tool_result.call_id}>\n"
        f"{content}\n"
        f"</tool_result>"
    )


def join_generated_parts(parts: Sequence[str]) -> str:
    return "\n\n".join(part for part in parts if part).strip()


def responses_function_call_output_item(tool_result: ToolResult) -> dict[str, Any]:
    return {
        "type": "function_call_output",
        "call_id": tool_result.call_id,
        "output": json.dumps(tool_result.content, ensure_ascii=False),
    }


def normalize_chat_finish_reason(raw: str | None) -> StopReason:
    if raw == "stop":
        return StopReason.STOP
    if raw == "length":
        return StopReason.MAX_TOKENS
    if raw == "tool_calls":
        return StopReason.TOOL_CALLS
    if raw == "content_filter":
        return StopReason.CONTENT_FILTER
    if raw is None:
        return StopReason.UNKNOWN
    return StopReason.UNKNOWN


def token_usage_from_chat_completion(response: Any) -> TokenUsage:
    usage = getattr(response, "usage", None)
    if usage is None:
        return TokenUsage()

    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    total_tokens = int(getattr(usage, "total_tokens", 0) or 0)

    return TokenUsage(
        input_tokens=prompt_tokens,
        output_tokens=completion_tokens,
        total_tokens=total_tokens,
    )


def normalize_openai_responses_stop_reason(response: Any) -> StopReason:
    status = getattr(response, "status", None)

    if status == "completed":
        return StopReason.STOP

    incomplete_details = getattr(response, "incomplete_details", None)
    reason = getattr(incomplete_details, "reason", None)

    if reason == "max_output_tokens":
        return StopReason.MAX_TOKENS
    if reason == "content_filter":
        return StopReason.CONTENT_FILTER

    if status == "failed":
        return StopReason.ERROR

    return StopReason.UNKNOWN


def raw_openai_responses_finish_reason(response: Any) -> str | None:
    status = getattr(response, "status", None)
    incomplete_details = getattr(response, "incomplete_details", None)
    reason = getattr(incomplete_details, "reason", None)

    if reason:
        return str(reason)
    if status:
        return str(status)

    return None


def token_usage_from_openai_response(response: Any) -> TokenUsage:
    usage = getattr(response, "usage", None)
    if usage is None:
        return TokenUsage()

    input_tokens = int(getattr(usage, "input_tokens", 0) or 0)
    output_tokens = int(getattr(usage, "output_tokens", 0) or 0)
    total_tokens = int(getattr(usage, "total_tokens", 0) or 0)

    reasoning_tokens = 0
    output_details = getattr(usage, "output_tokens_details", None)
    if output_details is not None:
        reasoning_tokens = int(getattr(output_details, "reasoning_tokens", 0) or 0)

    return TokenUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        reasoning_tokens=reasoning_tokens,
    )


@dataclass
class AgenticRunState:
    started_at: float = field(default_factory=time.perf_counter)
    steps: list[AgenticStep] = field(default_factory=list)
    generated_parts: list[str] = field(default_factory=list)
    diagram_candidates: list[str] = field(default_factory=list)
    tool_diagrams_by_call_id: dict[str, str] = field(default_factory=dict)
    last_valid_diagram: str | None = None
    token_usage: TokenUsage = field(default_factory=TokenUsage)
    stop_reason: StopReason = StopReason.UNKNOWN
    raw_finish_reason: str | None = None

    # def record_model_text(self, text: str | None) -> None:
    #     if not text:
    #         return

    #     self.generated_parts.append(text)

    #     diagram = PlantUMLExtractor.extract_last(text)
    #     if diagram:
    #         self.diagram_candidates.append(diagram)

    def record_output(self, content: str) -> None:
        text = content.strip()
        if not text:
            return

        self.steps.append(
            AgenticStep(
                type="output",
                content=text,
                timestamp=utc_now(),
            )
        )

    def record_thinking(self, thought: str | None) -> None:
        if not thought:
            return

        diagram = PlantUMLExtractor.extract_last(thought)
        if diagram:
            self.diagram_candidates.append(diagram)

        self.steps.append(
            AgenticStep(
                type="thinking",
                content=thought,
                timestamp=utc_now(),
            )
        )

    def record_tool_call(
        self,
        *,
        call_id: str,
        name: str,
        arguments: dict[str, Any],
    ) -> None:
        diagram_arg = arguments.get("diagram")
        if isinstance(diagram_arg, str) and diagram_arg.strip():
            normalized_diagram = PlantUMLExtractor.extract(diagram_arg)
            self.tool_diagrams_by_call_id[call_id] = normalized_diagram
            self.diagram_candidates.append(normalized_diagram)

        self.steps.append(
            AgenticStep(
                type="tool_call",
                content=AgenticToolCall(
                    id=call_id,
                    name=name,
                    parameters=arguments,
                ),
                timestamp=utc_now(),
            )
        )

    def record_tool_result(self, result: ToolResult) -> None:
        self.generated_parts.append(tool_result_text(result))

        if (
            result.name == "syntax_check"
            and isinstance(result.content, dict)
            and result.content.get("ok") is True
            and result.content.get("is_valid") is True
        ):
            checked_diagram = self.tool_diagrams_by_call_id.get(result.call_id)
            if checked_diagram:
                self.last_valid_diagram = checked_diagram

        self.steps.append(
            AgenticStep(
                type="tool_result",
                content=AgenticToolResult(
                    callId=result.call_id,
                    name=result.name,
                    success=success_from_tool_result(result),
                    response=result.content,
                ),
                timestamp=utc_now(),
            )
        )

    def add_usage(self, usage: TokenUsage) -> None:
        self.token_usage = TokenUsage(
            input_tokens=self.token_usage.input_tokens + usage.input_tokens,
            output_tokens=self.token_usage.output_tokens + usage.output_tokens,
            total_tokens=self.token_usage.total_tokens + usage.total_tokens,
            reasoning_tokens=self.token_usage.reasoning_tokens + usage.reasoning_tokens,
        )

    def set_stop_reason(
        self,
        stop_reason: StopReason,
        *,
        raw_finish_reason: str | None = None,
    ) -> None:
        self.stop_reason = stop_reason
        self.raw_finish_reason = raw_finish_reason

    def finish(self, *, final_text: str | None = None) -> AgenticOutput:
        final_output = ""

        if final_text:
            diagram = PlantUMLExtractor.extract_last(final_text)
            if diagram:
                final_output = diagram

        if not final_output:
            for diagram in reversed(self.diagram_candidates):
                if PlantUMLExtractor.is_complete(diagram):
                    final_output = diagram
                    break

        if not final_output and self.last_valid_diagram:
            final_output = self.last_valid_diagram

        if not final_output and self.diagram_candidates:
            final_output = self.diagram_candidates[-1]

        if not final_output:
            joined_output = join_generated_parts(self.generated_parts)
            final_output = PlantUMLExtractor.extract(joined_output)

        return AgenticOutput(
            steps=self.steps,
            finalOutput=final_output,
            duration=int((time.perf_counter() - self.started_at) * 1000),
            metadata=GenerationMetadata(
                stop_reason=self.stop_reason,
                token_usage=self.token_usage,
                raw_finish_reason=self.raw_finish_reason,
            ),
        )
