from __future__ import annotations

"""Provides a tool for computing graph similarity between diagrams.

This module defines the GraphSimilarityCheckTool, which compares a candidate
PlantUML component diagram against a hidden reference diagram using graph
similarity metrics.
"""

from typing import Any

from uml_generator.domains.inference import ToolSpec
from uml_generator.evalutation.embedding_cache import EmbedderFactory
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.schemas import (
    diagram_input_schema,
    extract_diagram_argument,
)


class GraphSimilarityCheckTool(DiagramTool):
    """Tool to compute graph similarity between a candidate and a reference diagram.

    Inherits from DiagramTool and utilizes compute_graph_similarity_pair to
    determine the structural similarity between the provided candidate diagram
    and the reference diagram stored in the tool context.
    """

    name = "graph_similarity_check"

    def __init__(self, embedder_factory: EmbedderFactory | None = None) -> None:
        """Initializes the tool.

        Args:
            embedder_factory: Returns the embedder of a model name for the node matching.
                Defaults to the cached in-process `CodeEmbedding` (ICSA CLI); services pass
                the remote factory (`get_remote_embedding`).
        """
        self._embedder_factory = embedder_factory

    def spec(self) -> ToolSpec:
        """Returns the tool specification.

        Returns:
            ToolSpec: The specification for the graph similarity check tool, including
                its name, description, and input schema.
        """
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
        """Executes the graph similarity check.

        Args:
            arguments (dict[str, Any]): The arguments passed to the tool. Expected to
                contain the candidate diagram.
            context (DiagramToolContext): The execution context containing the reference
                diagram and embedding model.

        Returns:
            dict[str, Any]: A result dictionary containing the similarity score, metric
                name, and potential error or repair hints.
        """
        diagram = extract_diagram_argument(arguments)

        if not context.reference_diagram:
            return self._error("No hidden reference diagram is available.")

        if not context.embedding_model:
            return self._error(
                "No embedding model is configured. Set agentic.embedding_model."
            )

        try:
            # torch and isographs (the `[evaluation]` dependencies) are imported on first use
            from uml_generator.evalutation.graph_similarity_pair import (
                compute_graph_similarity_pair,
            )

            embedder = (
                self._embedder_factory(context.embedding_model)
                if self._embedder_factory is not None
                else None
            )
            score = compute_graph_similarity_pair(
                candidate_diagram=diagram,
                reference_diagram=context.reference_diagram,
                embedding_model=context.embedding_model,
                embedder=embedder,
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
        """Creates a standardized error response for the tool.

        Args:
            error (str): The error message to include in the response.

        Returns:
            dict[str, Any]: A dictionary representing a failed tool execution.
        """
        return {
            "ok": False,
            "metric": "graph_similarity",
            "score": None,
            "error": error,
            "repair_hint": None,
        }
