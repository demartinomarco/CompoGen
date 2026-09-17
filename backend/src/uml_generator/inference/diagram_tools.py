# backend/src/uml_generator/inference/diagram_tools.py
"""Tools for validating and evaluating PlantUML component diagrams during inference.

This module provides the DiagramToolProvider, which allows an LLM to check the
syntactic validity of a generated diagram and compute its similarity to a
reference diagram using CodeBLEU.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from uml_generator.domains.inference import ToolResult, ToolSpec
from uml_generator.evalutation.codebleu_diagram_evaluator import (
    CodeBLEUDiagramEvaluator,
)
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import Parser, ParserError


@dataclass(frozen=True)
class DiagramToolContext:
    """Hidden execution context for diagram tools.

    The LLM only sees tool arguments such as {"diagram": "..."}.
    Reference diagrams and dataset metadata stay internal here.

    Attributes:
        reference_diagram: The ground truth PlantUML diagram used for similarity checks.
        dataset_item: Identifier or metadata for the current dataset item.
        experiment_run_id: Identifier for the current experiment execution.
    """

    reference_diagram: str | None = None
    dataset_item: str | None = None
    experiment_run_id: str | None = None


class DiagramToolProvider:
    """Provider for PlantUML diagram validation and evaluation tools.

    This class defines the tool specifications and handles the execution of
    syntax checks and CodeBLEU similarity evaluations.
    """

    SYNTAX_CHECK = "syntax_check"
    CODEBLEU_CHECK = "codebleu_check"

    def __init__(self) -> None:
        """Initializes the DiagramToolProvider with a CodeBLEU evaluator."""
        self._codebleu = CodeBLEUDiagramEvaluator()

    def tool_specs(self) -> list[ToolSpec]:
        """Returns the specifications for the available diagram tools.

        Returns:
            A list of ToolSpec objects defining the name, description, and
            input schema for syntax and CodeBLEU checks.
        """
        return [
            ToolSpec(
                name=self.SYNTAX_CHECK,
                description=(
                    "Check whether a candidate PlantUML component diagram is "
                    "syntactically valid. The only argument is the candidate diagram."
                ),
                input_schema=self._diagram_input_schema(),
            ),
            ToolSpec(
                name=self.CODEBLEU_CHECK,
                description=(
                    "Compute a CodeBLEU similarity score between a candidate "
                    "PlantUML component diagram and the hidden reference diagram. "
                    "The only argument is the candidate diagram."
                ),
                input_schema=self._diagram_input_schema(),
            ),
        ]

    def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        context: DiagramToolContext,
        call_id: str | None = None,
    ) -> ToolResult:
        """Executes the specified diagram tool.

        Args:
            tool_name: The name of the tool to execute.
            arguments: The arguments provided by the LLM.
            context: The internal execution context containing reference data.
            call_id: Optional identifier for the tool call.

        Returns:
            A ToolResult containing the output of the tool execution.
        """
        if tool_name == self.SYNTAX_CHECK:
            content = self._syntax_check(arguments)
        elif tool_name == self.CODEBLEU_CHECK:
            content = self._codebleu_check(arguments, context)
        else:
            content = {
                "ok": False,
                "error": f"Unknown diagram tool: {tool_name}",
            }

        return ToolResult(
            call_id=call_id or tool_name,
            name=tool_name,
            content=content,
        )

    def _syntax_check(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Validates the syntax of a PlantUML diagram.

        Args:
            arguments: Tool arguments containing the candidate diagram.

        Returns:
            A dictionary indicating whether the diagram is valid, including
            error details and repair hints if invalid.
        """
        diagram = self._extract_diagram_argument(arguments)

        try:
            extracted = PlantUMLExtractor.extract(diagram)
            Parser(text=extracted).parse()
            return {
                "ok": True,
                "is_valid": True,
                "errors": [],
                "repair_hint": None,
            }
        except ParserError as exc:
            return {
                "ok": False,
                "is_valid": False,
                "errors": [
                    {
                        "code": exc.code.name,
                        "message": exc.message,
                        "line": exc.line,
                        "col": exc.col,
                        "expected": exc.expected,
                        "found": exc.found,
                        "context": exc.context,
                    }
                ],
                "repair_hint": (
                    "Return a complete valid PlantUML component diagram using "
                    "@startuml, @enduml, components like [Component Name], "
                    "interfaces like Interface_Name_I, and relations using -- or --(."
                ),
            }
        except Exception as exc:
            return {
                "ok": False,
                "is_valid": False,
                "errors": [
                    {
                        "code": type(exc).__name__,
                        "message": str(exc),
                    }
                ],
                "repair_hint": "Return only a syntactically valid PlantUML component diagram.",
            }

    def _codebleu_check(
        self,
        arguments: dict[str, Any],
        context: DiagramToolContext,
    ) -> dict[str, Any]:
        """Computes CodeBLEU similarity between a candidate and reference diagram.

        Args:
            arguments: Tool arguments containing the candidate diagram.
            context: Execution context containing the reference diagram.

        Returns:
            A dictionary containing the similarity score or an error if the
            reference diagram is missing or the candidate is invalid.
        """
        diagram = self._extract_diagram_argument(arguments)

        if not context.reference_diagram:
            return {
                "ok": False,
                "score": None,
                "error": "No hidden reference diagram is available for CodeBLEU evaluation.",
            }

        score = self._codebleu.evaluate(
            generated_diagram=diagram,
            reference_diagram=context.reference_diagram,
        )

        if score is None:
            return {
                "ok": False,
                "score": None,
                "repair_hint": (
                    "The candidate diagram could not be compared. Ensure it is valid "
                    "PlantUML and contains supported component-interface relations."
                ),
            }

        return {
            "ok": True,
            "score": score,
            "repair_hint": (
                "Higher scores indicate stronger structural similarity to the hidden "
                "reference diagram. Improve component/interface coverage and relations "
                "if the score is low."
            ),
        }

    @staticmethod
    def _extract_diagram_argument(arguments: dict[str, Any]) -> str:
        """Extracts the 'diagram' argument from the tool arguments.

        Args:
            arguments: The tool arguments dictionary.

        Returns:
            The extracted diagram string.

        Raises:
            ValueError: If the 'diagram' argument is missing or not a string.
        """
        diagram = arguments.get("diagram")

        if not isinstance(diagram, str):
            raise ValueError("Tool argument 'diagram' must be a string.")

        return diagram

    @staticmethod
    def _diagram_input_schema() -> dict[str, Any]:
        """Defines the JSON schema for diagram tool input arguments.

        Returns:
            A dictionary representing the JSON schema.
        """
        return {
            "type": "object",
            "properties": {
                "diagram": {
                    "type": "string",
                    "description": "The candidate PlantUML component diagram to check.",
                }
            },
            "required": ["diagram"],
            "additionalProperties": False,
        }
