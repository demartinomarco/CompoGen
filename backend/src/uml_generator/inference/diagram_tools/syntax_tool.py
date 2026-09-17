from __future__ import annotations

"""Module providing tools for PlantUML syntax validation.
"""

from typing import Any

from uml_generator.domains.inference import ToolSpec
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import Parser, ParserError
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.schemas import (
    diagram_input_schema,
    extract_diagram_argument,
)


class SyntaxCheckTool(DiagramTool):
    """Tool to validate the syntax of a candidate PlantUML component diagram.
    """

    name = "syntax_check"

    def spec(self) -> ToolSpec:
        """Returns the tool specification.

        Returns:
            A ToolSpec defining the tool's name, description, and input schema.
        """
        return ToolSpec(
            name=self.name,
            description=(
                "Check whether a candidate PlantUML component diagram is "
                "syntactically valid. The only argument is the candidate diagram."
            ),
            input_schema=diagram_input_schema(),
        )

    def execute(
        self,
        arguments: dict[str, Any],
        context: DiagramToolContext,
    ) -> dict[str, Any]:
        """Executes the syntax check on the provided diagram.

        Args:
            arguments: The tool arguments, expected to contain the diagram text.
            context: The execution context for diagram tools.

        Returns:
            A dictionary containing the validation result:
            - ok (bool): Whether the tool execution was successful.
            - is_valid (bool): Whether the diagram is syntactically valid.
            - errors (list): A list of parser errors if invalid.
            - repair_hint (str | None): A hint on how to fix the diagram.
        """
        diagram = extract_diagram_argument(arguments)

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
