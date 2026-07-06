from __future__ import annotations

from typing import Any

from uml_generator.domains.inference import ToolSpec
from uml_generator.evalutation.graph_similarity_pair import compute_graph_similarity_pair
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.schemas import (
    diagram_input_schema,
    extract_diagram_argument,
)


class GraphSimilarityCheckTool(DiagramTool):
    name = "graph_similarity_check"

    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=(
                "Compute graph similarity between a candidate PlantUML component "
                "diagram and the hidden reference diagram. The only argument is "
                "the candidate diagram."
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
            return self._error("No hidden reference diagram is available.")

        if not context.embedding_model:
            return self._error(
                "No embedding model is configured. Set agentic.embedding_model."
            )

        try:
            score = compute_graph_similarity_pair(
                candidate_diagram=diagram,
                reference_diagram=context.reference_diagram,
                embedding_model=context.embedding_model,
            )
        except Exception as exc:
            return self._error(f"{type(exc).__name__}: {exc}")

        if score is None:
            return self._error("Graph similarity returned no numeric score.")

        return {
            "ok": True,
            "metric": "graph_similarity",
            "score": float(score),
            "error": None,
            "repair_hint": (
                "Higher scores indicate stronger structural similarity to the hidden "
                "reference. Improve missing nodes and relations if low."
            ),
        }

    @staticmethod
    def _error(error: str) -> dict[str, Any]:
        return {
            "ok": False,
            "metric": "graph_similarity",
            "score": None,
            "error": error,
            "repair_hint": None,
        }
