from __future__ import annotations

from typing import Any

from uml_generator.domains.inference import ToolSpec
from uml_generator.evalutation.codebleu_diagram_evaluator import CodeBLEUDiagramEvaluator
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.schemas import (
    diagram_input_schema,
    extract_diagram_argument,
)


class CodeBLEUCheckTool(DiagramTool):
    name = "codebleu_check"

    def __init__(self) -> None:
        self._codebleu = CodeBLEUDiagramEvaluator()

    def spec(self) -> ToolSpec:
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
