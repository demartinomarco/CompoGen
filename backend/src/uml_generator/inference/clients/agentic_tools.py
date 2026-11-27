from __future__ import annotations

"""
Utilities for handling agentic tool calls, result normalization, and execution state.

This module provides helper functions for parsing tool arguments, safely executing tools,
normalizing LLM response finish reasons and token usage, and managing the state of an
agentic run (tracking steps, diagrams, and metadata).
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from uml_generator.domains.contracts.agent import AGENT_TOOL_IDS, EVALUATE_DIAGRAM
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
from uml_generator.inference.output_selection import select_generation_output, select_mcp_agentic_output


def utc_now() -> str:
    """Returns the current UTC time in ISO 8601 format with milliseconds and 'Z' suffix."""
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def parse_tool_arguments(raw_arguments: str | dict[str, Any]) -> dict[str, Any]:
    """
    Parses tool arguments from a JSON string or a dictionary.

    Args:
        raw_arguments: The raw arguments as a JSON string or a dictionary.

    Returns:
        A dictionary of parsed arguments. If parsing fails, returns a dictionary containing
        the error and the raw arguments.
    """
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
    """
    Executes a tool call using the provided executor, catching all exceptions.

    Args:
        tool_executor: A callable that takes a ToolCall and returns a ToolResult.
        call: The ToolCall to execute.

    Returns:
        The ToolResult from the executor, or a ToolResult containing error details if an exception occurs.
    """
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
    """
    Determines if a tool result indicates success.

    Args:
        result: The tool result to check.

    Returns:
        True if the result is considered successful, False otherwise.
    """
    content = result.content if isinstance(result.content, dict) else {}

    if "ok" in content:
        return bool(content["ok"])
    if "success" in content:
        return bool(content["success"])

    return "error" not in content


def tool_result_text(tool_result: ToolResult) -> str:
    """
    Formats a tool result as a structured string for LLM consumption.

    Args:
        tool_result: The tool result to format.

    Returns:
        A string representation of the tool result wrapped in <tool_result> tags.
    """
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


def responses_function_call_output_item(tool_result: ToolResult) -> dict[str, Any]:
    """
    Converts a ToolResult into a format compatible with OpenAI-style function call outputs.

    Args:
        tool_result: The tool result to convert.

    Returns:
        A dictionary representing the function call output item.
    """
    return {
        "type": "function_call_output",
        "call_id": tool_result.call_id,
        "output": json.dumps(tool_result.content, ensure_ascii=False),
    }


def normalize_chat_finish_reason(raw: str | None) -> StopReason:
    """
    Normalizes a raw chat finish reason string into a StopReason enum.

    Args:
        raw: The raw finish reason string from the LLM provider.

    Returns:
        The corresponding StopReason.
    """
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
    """
    Extracts token usage from a standard chat completion response.

    Args:
        response: The LLM response object containing usage information.

    Returns:
        A TokenUsage object with the extracted token counts.
    """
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
    """
    Normalizes a stop reason from an OpenAI-style response object.

    Args:
        response: The response object containing status and incomplete details.

    Returns:
        The normalized StopReason.
    """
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
    """
    Extracts the raw finish reason string from an OpenAI-style response.

    Args:
        response: The response object.

    Returns:
        The raw reason string if available, otherwise None.
    """
    status = getattr(response, "status", None)
    incomplete_details = getattr(response, "incomplete_details", None)
    reason = getattr(incomplete_details, "reason", None)

    if reason:
        return str(reason)
    if status:
        return str(status)

    return None


def token_usage_from_openai_response(response: Any) -> TokenUsage:
    """
    Extracts token usage, including reasoning tokens, from an OpenAI-style response.

    Args:
        response: The response object containing usage information.

    Returns:
        A TokenUsage object with the extracted token counts.
    """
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


MCP_TOOL_NAMES = frozenset(AGENT_TOOL_IDS)


def evaluation_reports_valid_syntax(content: Any) -> bool:
    """True when an ``evaluate_diagram`` (MCP) result reports the ``syntax`` metric as passed."""
    if not isinstance(content, dict) or content.get("ok") is not True:
        return False
    return any(isinstance(r, dict) and r.get("metric") == "syntax" and r.get("passed") is True
               for r in content.get("results") or [])


@dataclass
class AgenticRunState:
    """
    Maintains the state of an agentic generation run.

    Tracks execution time, steps taken, generated content, diagram candidates,
    and token usage to produce a final AgenticOutput.

    Attributes:
        started_at: The time the run started (perf_counter).
        steps: A list of steps (thinking, output, tool call/result) in the run.
        generated_parts: All text parts generated during the run.
        diagram_candidates: All PlantUML diagrams extracted from the run.
        tool_diagrams_by_call_id: Mapping of tool call IDs to diagrams provided in their arguments.
        last_valid_diagram: The most recent diagram that passed a syntax check (in-process tools).
        last_evaluated_valid_diagram: The most recent diagram whose ``evaluate_diagram`` result reported
            valid syntax (MCP tools).
        uses_mcp_tools: An MCP tool was called: the MCP output rule applies (``select_mcp_agentic_output``).
        token_usage: Cumulative token usage for the run.
        stop_reason: The reason the run stopped.
        raw_finish_reason: The raw finish reason string from the provider.
    """
    started_at: float = field(default_factory=time.perf_counter)
    steps: list[AgenticStep] = field(default_factory=list)
    generated_parts: list[str] = field(default_factory=list)
    diagram_candidates: list[str] = field(default_factory=list)
    tool_diagrams_by_call_id: dict[str, str] = field(default_factory=dict)
    last_valid_diagram: str | None = None
    last_evaluated_valid_diagram: str | None = None
    uses_mcp_tools: bool = False
    token_usage: TokenUsage = field(default_factory=TokenUsage)
    stop_reason: StopReason = StopReason.UNKNOWN
    raw_finish_reason: str | None = None

    def record_output(self, content: str | None) -> AgenticStep | None:
        """
        Records a text output from the agent.

        Extracts any PlantUML diagrams from the content and adds them to candidates.

        Args:
            content: The text content to record.

        Returns:
            The created AgenticStep, or None if the content was empty.
        """
        text = (content or "").strip()
        if not text:
            return None

        self.generated_parts.append(text)

        diagram = PlantUMLExtractor.extract_last(text)
        if diagram:
            self.diagram_candidates.append(diagram)

        step = AgenticStep(
            type="output",
            content=text,
            timestamp=utc_now(),
        )
        self.steps.append(step)
        return step

    def record_thinking(self, thought: str | None) -> AgenticStep | None:
        """
        Records thinking/reasoning output from the agent.

        Extracts any PlantUML diagrams from the thinking block and adds them to candidates.

        Args:
            thought: The reasoning text to record.

        Returns:
            The created AgenticStep, or None if the thought was empty.
        """
        if not thought:
            return None

        diagram = PlantUMLExtractor.extract_last(thought)
        if diagram:
            self.diagram_candidates.append(diagram)

        step = AgenticStep(
            type="thinking",
            content=thought,
            timestamp=utc_now(),
        )
        self.steps.append(step)
        return step

    def record_tool_call(
        self,
        *,
        call_id: str,
        name: str,
        arguments: dict[str, Any],
    ) -> AgenticStep:
        """
        Records a tool call made by the agent.

        If the tool arguments contain a 'diagram', it is extracted and stored.

        Args:
            call_id: The unique identifier for the tool call.
            name: The name of the tool being called.
            arguments: The arguments passed to the tool.

        Returns:
            The created AgenticStep.
        """
        if name in MCP_TOOL_NAMES:
            self.uses_mcp_tools = True
        diagram_arg = arguments.get("diagram")
        if isinstance(diagram_arg, str) and diagram_arg.strip():
            normalized_diagram = PlantUMLExtractor.extract(diagram_arg)
            self.tool_diagrams_by_call_id[call_id] = normalized_diagram
            self.diagram_candidates.append(normalized_diagram)

        step = AgenticStep(
            type="tool_call",
            content=AgenticToolCall(
                id=call_id,
                name=name,
                parameters=arguments,
            ),
            timestamp=utc_now(),
        )
        self.steps.append(step)
        return step

    def record_tool_result(self, result: ToolResult) -> AgenticStep:
        """
        Records the result of a tool call.

        If the tool is 'syntax_check' and it returns a valid diagram, the diagram is
        marked as the last valid diagram.

        Args:
            result: The tool result to record.

        Returns:
            The created AgenticStep.
        """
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
        if result.name == EVALUATE_DIAGRAM and evaluation_reports_valid_syntax(result.content):
            evaluated = self.tool_diagrams_by_call_id.get(result.call_id)
            if evaluated:
                self.last_evaluated_valid_diagram = evaluated

        step = AgenticStep(
            type="tool_result",
            content=AgenticToolResult(
                callId=result.call_id,
                name=result.name,
                success=success_from_tool_result(result),
                response=result.content,
            ),
            timestamp=utc_now(),
        )
        self.steps.append(step)
        return step

    def add_usage(self, usage: TokenUsage) -> None:
        """
        Adds token usage to the cumulative run total.

        Args:
            usage: The token usage to add.
        """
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
        """
        Sets the reason why the agentic run stopped.

        Args:
            stop_reason: The normalized StopReason.
            raw_finish_reason: The raw reason string from the LLM provider.
        """
        self.stop_reason = stop_reason
        self.raw_finish_reason = raw_finish_reason

    def finish(self, *, final_text: str | None = None) -> AgenticOutput:
        """
        Finalizes the run and produces the final agentic output.

        Selects the best available output (diagram or text) based on the run state.

        Args:
            final_text: Optional final text generated by the agent.

        Returns:
            The finalized AgenticOutput.
        """
        if self.uses_mcp_tools:
            selected = select_mcp_agentic_output(
                final_text=final_text,
                stop_reason=self.stop_reason,
                diagram_candidates=self.diagram_candidates,
                last_evaluated_valid_diagram=self.last_evaluated_valid_diagram,
                generated_parts=self.generated_parts,
            )
        else:  # in-process tools (or no tool call): the original rule, incl. the syntax_check fallback
            selected = select_generation_output(
                final_text=final_text,
                stop_reason=self.stop_reason,
                diagram_candidates=self.diagram_candidates,
                last_valid_diagram=self.last_valid_diagram,
                generated_parts=self.generated_parts,
            )

        return AgenticOutput(
            steps=self.steps,
            finalOutput=selected.content,
            duration=int((time.perf_counter() - self.started_at) * 1000),
            metadata=GenerationMetadata(
                stop_reason=self.stop_reason,
                token_usage=self.token_usage,
                raw_finish_reason=self.raw_finish_reason,
            ),
            finalOutputBestEffort=selected.best_effort,
            finalOutputSource=selected.source,
        )
