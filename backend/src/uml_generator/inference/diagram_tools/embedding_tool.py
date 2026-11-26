from __future__ import annotations

"""Tools for calculating embedding similarity between PlantUML diagrams."""

from typing import Any

from uml_generator.domains.inference import ToolSpec
from uml_generator.evalutation.embedding_cache import EmbedderFactory, get_code_embedding
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.schemas import (
    diagram_input_schema,
    extract_diagram_argument,
)


class EmbeddingSimilarityCheckTool(DiagramTool):
    """Tool to check the embedding similarity of a candidate PlantUML diagram.

    This tool computes the cosine similarity between the embedding of a candidate
    PlantUML component diagram and a hidden reference diagram provided in the context.
    """

    name = "embedding_similarity_check"

    def __init__(self, embedder_factory: EmbedderFactory | None = None) -> None:
        """Initializes the tool.

        Args:
            embedder_factory: Returns the embedder of a model name. Defaults to the cached
                in-process `CodeEmbedding` (ICSA CLI); services pass the remote factory
                (`get_remote_embedding`).
        """
        self._embedder_factory = embedder_factory or get_code_embedding

    def spec(self) -> ToolSpec:
        """Returns the tool specification.

        Returns:
            ToolSpec: The specification containing the tool's name, description,
                and input schema.
        """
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
        """Executes the similarity check between the candidate and reference diagrams.

        Args:
            arguments: The tool arguments, expected to contain the candidate diagram.
            context: The execution context containing the reference diagram and
                the embedding model configuration.

        Returns:
            dict[str, Any]: A dictionary containing the similarity score, a success
                flag, and potential error or repair hints.
        """
        diagram = extract_diagram_argument(arguments)

        if not context.reference_diagram:
            return self._error("No hidden reference diagram is available.")

        if not context.embedding_model:
            return self._error(
                "No embedding model is configured. Set agentic.embedding_model."
            )

        try:
            score = self._embedder_factory(context.embedding_model).similarity(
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
        """Constructs a standardized error response.

        Args:
            error: The error message to include in the response.

        Returns:
            dict[str, Any]: An error response dictionary.
        """
        return {
            "ok": False,
            "metric": "embedding_similarity",
            "score": None,
            "error": error,
            "repair_hint": None,
        }
