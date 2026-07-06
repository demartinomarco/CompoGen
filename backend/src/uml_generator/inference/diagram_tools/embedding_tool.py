from __future__ import annotations

from typing import Any

from uml_generator.domains.inference import ToolSpec
from uml_generator.evalutation.embedding_cache import get_code_embedding
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.schemas import (
    diagram_input_schema,
    extract_diagram_argument,
)


class EmbeddingSimilarityCheckTool(DiagramTool):
    name = "embedding_similarity_check"

    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=(
                "Compute embedding cosine similarity between a candidate PlantUML "
                "component diagram and the hidden reference diagram. The only "
                "argument is the candidate diagram."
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
            score = get_code_embedding(context.embedding_model).similarity(
                PlantUMLExtractor.extract(diagram),
                PlantUMLExtractor.extract(context.reference_diagram),
            )
        except Exception as exc:
            return self._error(f"{type(exc).__name__}: {exc}")

        return {
            "ok": True,
            "metric": "embedding_similarity",
            "score": float(score),
            "error": None,
            "repair_hint": (
                "Higher scores indicate stronger semantic similarity to the hidden "
                "reference. Improve missing components, interfaces and relation names if low."
            ),
        }

    @staticmethod
    def _error(error: str) -> dict[str, Any]:
        return {
            "ok": False,
            "metric": "embedding_similarity",
            "score": None,
            "error": error,
            "repair_hint": None,
        }
