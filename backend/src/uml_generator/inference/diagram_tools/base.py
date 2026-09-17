"""
This module defines the base protocol for diagram tools used in the UML generator's
inference process.
"""
from __future__ import annotations

from typing import Any, Protocol

from uml_generator.domains.inference import ToolSpec
from uml_generator.inference.diagram_tools.context import DiagramToolContext


class DiagramTool(Protocol):
    """
    A protocol that defines the interface for all diagram tools.

    Diagram tools are used by the inference engine to perform specific actions
    related to diagram generation.
    """
    name: str

    def spec(self) -> ToolSpec:
        """
        Returns the specification of the tool.

        Returns:
            ToolSpec: The specification including name and description of the tool.
        """
        ...

    def execute(
        self,
        arguments: dict[str, Any],
        context: DiagramToolContext,
    ) -> dict[str, Any]:
        """
        Executes the tool with the provided arguments and context.

        Args:
            arguments: A dictionary of arguments passed to the tool.
            context: The context in which the tool is executed.

        Returns:
            dict[str, Any]: The result of the tool execution.
        """
        ...
