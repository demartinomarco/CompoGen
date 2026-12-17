from __future__ import annotations

"""Module providing a tool for computing CodeBLEU similarity between diagrams."""

from typing import TYPE_CHECKING, Any

from uml_generator.domains.inference import ToolSpec
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.schemas import (
    diagram_input_schema,
    extract_diagram_argument,
)

if TYPE_CHECKING:
    from uml_generator.evalutation.codebleu_diagram_evaluator import (
        CodeBLEUDiagramEvaluator,
    )


class CodeBLEUCheckTool(DiagramTool):
    """Tool to compute CodeBLEU similarity between a candidate and reference diagram."""

    name = "codebleu_check"

    def __init__(self) -> None:
        """Initializes the CodeBLEUCheckTool.

        The CodeBLEUDiagramEvaluator (codebleu, tree-sitter: the `[evaluation]` dependencies)
        is created on first use, so registering the tool does not import them.
        """
        self._evaluator: CodeBLEUDiagramEvaluator | None = None

    @property
    def _codebleu(self) -> CodeBLEUDiagramEvaluator:
        """The CodeBLEU evaluator, created on first use."""
        if self._evaluator is None:
            from uml_generator.evalutation.codebleu_diagram_evaluator import (
                CodeBLEUDiagramEvaluator,
            )

            self._evaluator = CodeBLEUDiagramEvaluator()
        return self._evaluator

    def spec(self) -> ToolSpec:
        """Returns the tool specification including name, description, and input schema.

        Returns:
            ToolSpec: The specification for this tool.
        """
        return ToolSpec(
            name=self.name,
            description=(
                "Compute a CodeBLEU similarity score between a candidate "
                "PlantUML component diagram and the hidden reference diagram. "
                "The only argument is the candidate diagram."
            ),
            input_schema=diagram_input_schema(),
        )

    def execute(
        self,
        arguments: dict[str, Any],
        context: DiagramToolContext,
    ) -> dict[str, Any]:
        """Executes the CodeBLEU similarity check.

        Args:
            arguments: The input arguments containing the candidate diagram.
            context: The tool context providing the reference diagram.

        Returns:
            A dictionary containing the result of the evaluation, including the score
            if successful, or an error message if the evaluation failed.
        """
        diagram = extract_diagram_argument(arguments)

        if not context.reference_diagram:
            return {
                "ok": False,
                "metric": "codebleu",
                "score": None,
                "error": "No hidden reference diagram is available for CodeBLEU evaluation.",
                "repair_hint": None,
            }

        score = self._codebleu.evaluate(
            generated_diagram=diagram,
            reference_diagram=context.reference_diagram,
        )

        if score is None:
            return {
                "ok": False,
                "metric": "codebleu",
                "score": None,
                "error": "The candidate diagram could not be compared with CodeBLEU.",
                "repair_hint": (
                    "Ensure the diagram is valid PlantUML and contains supported "
                    "component-interface relations."
                ),
            }

        return {
            "ok": True,
            "metric": "codebleu",
            "score": score,
            "error": None,
            "repair_hint": (
                "Higher scores indicate stronger structural similarity to the hidden "
                "reference. Improve component/interface coverage and relations if low."
            ),
        }
