"""Provides the AllChecksTool for aggregated diagram evaluation.

This module defines a tool that orchestrates the execution of multiple diagram
evaluation tools, consolidating their outputs into a single response for the LLM.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from uml_generator.domains.inference import ToolSpec
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.schemas import (
    diagram_input_schema,
    extract_diagram_argument,
)


class AllChecksTool(DiagramTool):
    """Tool that executes all available diagram evaluation tools in a single call.

    This tool aggregates the results of multiple specialized checks (syntax,
    CodeBLEU, embedding similarity, etc.) and provides a unified summary
    and repair hint to the LLM.
    """

    name = "all_checks"

    def __init__(self, tools: Iterable[DiagramTool]) -> None:
        """Initializes the AllChecksTool.

        Args:
            tools: An iterable of diagram tools to be executed. The tool
                itself is filtered out of the list to avoid infinite recursion.
        """
        self._tools = tuple(tool for tool in tools if tool.name != self.name)

    def spec(self) -> ToolSpec:
        """Returns the tool specification for the LLM.

        Returns:
            A ToolSpec containing the name, description, and input schema
            of the all_checks tool.
        """
        return ToolSpec(
            name=self.name,
            description=(
                "Run all diagram evaluation tools at once for a candidate PlantUML "
                "component diagram. Prefer this tool when you want syntax, CodeBLEU, "
                "embedding similarity, graph similarity, and LLM self-evaluation "
                "feedback together. The only argument is the candidate diagram."
            ),
            input_schema=diagram_input_schema(),
        )

    def execute(
        self,
        arguments: dict[str, Any],
        context: DiagramToolContext,
    ) -> dict[str, Any]:
        """Executes all registered diagram tools and aggregates their results.

        Args:
            arguments: The arguments passed to the tool, expected to contain
                the candidate diagram.
            context: The context in which the tool is being executed.

        Returns:
            A dictionary containing the aggregated results, a summary of
            performance, and a potential repair hint.
        """
        # Validate once up front so child tools receive the same, known-good shape.
        extract_diagram_argument(arguments)

        results: dict[str, dict[str, Any]] = {}

        for tool in self._tools:
            try:
                result = tool.execute(arguments, context)
            except Exception as exc:
                result = {
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            results[tool.name] = result

        return {
            "ok": all(bool(result.get("ok")) for result in results.values()),
            "metric": "all_checks",
            "results": results,
            "summary": self._summary(results),
            "error": None,
            "repair_hint": self._repair_hint(results),
        }

    @staticmethod
    def _summary(results: dict[str, dict[str, Any]]) -> dict[str, Any]:
        """Generates a summary from the results of all executed tools.

        Args:
            results: A mapping of tool names to their execution results.

        Returns:
            A dictionary containing syntax validity, a map of scores, the
            LLM decision, and a list of failed tools.
        """
        scores = {
            name: result.get("score")
            for name, result in results.items()
            if "score" in result
        }

        syntax_result = results.get("syntax_check", {})
        llm_result = results.get("llm_self_eval_check", {})

        return {
            "syntax_valid": syntax_result.get("is_valid"),
            "scores": scores,
            "llm_decision": llm_result.get("decision"),
            "failed_tools": [
                name
                for name, result in results.items()
                if not bool(result.get("ok"))
            ],
        }

    @staticmethod
    def _repair_hint(results: dict[str, dict[str, Any]]) -> str | None:
        """Creates a repair hint based on the failures of the executed tools.

        Args:
            results: A mapping of tool names to their execution results.

        Returns:
            A string containing combined repair hints from failed tools,
            or a generic guidance message if no specific hints are available.
        """
        failed_hints = [
            result.get("repair_hint")
            for result in results.values()
            if not bool(result.get("ok")) and result.get("repair_hint")
        ]

        if failed_hints:
            return " ".join(str(hint) for hint in failed_hints)

        llm_result = results.get("llm_self_eval_check", {})
        if llm_result.get("decision") is False:
            return (
                "The LLM self-evaluation rejected the candidate. Revise the diagram "
                "against the specification and hidden reference before finalizing."
            )

        return (
            "Use the individual scores and LLM decision to decide whether another "
            "revision is needed before returning the final diagram."
        )
