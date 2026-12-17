"""Single-diagram metric primitives shared by the ICSA batch presets and the evaluation service.

Each function scores one candidate diagram (against a specification or a reference diagram) with
exactly the computation the batch presets in ``presets/evaluation/`` run over whole campaigns:

- `check_syntax`: ``syntax_check.syntax_evaluator``;
- `codebleu_score`: ``code_bleu_matrix`` (one matrix cell);
- `embedding_similarity`: ``embedding_matrix`` / ``embedding_calibration`` (one matrix cell, through the
  embedder's own ``compute_embedding_matrix``, so both embedding backends keep their ICSA computation);
- `parse_graph`, `graph_similarity_mask`, `graph_similarity_score`: ``graph_similarity_mask`` +
  ``graph_similarity`` (mask from node-name embeddings, then the two-sided partial matching);
- `heuristics_of`: ``heuristics.compute_heuristics_from_text``.

Heavy dependencies (codebleu/tree-sitter, torch, isographs) are imported on first use.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from uml_generator.domains.evaluation_payloads import SyntaxResult
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser.errors import ParserError
from uml_generator.evalutation.plantuml_parser.parser import Parser

if TYPE_CHECKING:
    import torch

    from uml_generator.evalutation.code_embedding import TextEmbedder
    from uml_generator.evalutation.codebleu_diagram_evaluator import CodeBLEUDiagramEvaluator
    from uml_generator.evalutation.graph_similarity import GraphSimilarity
    from uml_generator.evalutation.plantuml_parser.graph import Graph


def check_syntax(diagram: str) -> SyntaxResult:
    """Syntax check of the restricted PlantUML subset (the diagram is extracted from the raw output first).

    Args:
        diagram: Raw model output or PlantUML text.

    Returns:
        Validity and the parser error message, if any.
    """
    plantuml = PlantUMLExtractor.extract(diagram)
    try:
        Parser(text=plantuml).parse()
        return SyntaxResult(is_valid=True, errors=[])
    except ParserError as e:
        return SyntaxResult(is_valid=False, errors=[e.message])


_CODEBLEU: CodeBLEUDiagramEvaluator | None = None


def codebleu_score(
    candidate: str,
    reference: str,
    evaluator: CodeBLEUDiagramEvaluator | None = None,
) -> float | None:
    """CodeBLEU of a candidate diagram against a reference diagram (None if either cannot be transpiled).

    Args:
        candidate: Raw candidate output (extracted inside the evaluator, as in the batch preset).
        reference: Reference PlantUML.
        evaluator: Optional evaluator (default weights otherwise).

    Returns:
        The CodeBLEU score in [0, 1], or None.
    """
    global _CODEBLEU
    if evaluator is None:
        if _CODEBLEU is None:
            from uml_generator.evalutation.codebleu_diagram_evaluator import CodeBLEUDiagramEvaluator

            _CODEBLEU = CodeBLEUDiagramEvaluator()
        evaluator = _CODEBLEU
    return evaluator.evaluate(candidate, reference)


@dataclass(frozen=True)
class _Candidate:
    """Duck-typed stand-in for an `Experiment`: ``compute_embedding_matrix`` only reads ``generated_diagram``."""

    generated_diagram: str


def embedding_similarity(embedder: TextEmbedder, reference_text: str, candidate: str) -> float:
    """Cosine similarity between a reference text (specification or reference diagram) and a candidate diagram.

    Same computation as one cell of the batch embedding matrices: the candidate is extracted, both sides
    are embedded as documents without instruction, L2-normalised and multiplied.

    Args:
        embedder: Any `TextEmbedder` (`CodeEmbedding` for ``st-hf``, `RemoteEmbeddingClient` for
            ``llamacpp-gguf``).
        reference_text: The specification text (intrinsic) or the reference diagram (extrinsic).
        candidate: The raw candidate output.

    Returns:
        The cosine similarity.
    """
    matrix = embedder.compute_embedding_matrix([_Candidate(candidate)], [reference_text])  # type: ignore[list-item]
    return float(matrix[0][0])


def parse_graph(text: str) -> Graph | None:
    """Extracts and parses a PlantUML graph from text.

    Args:
        text: The text potentially containing PlantUML code.

    Returns:
        The parsed Graph object if successful, otherwise None.
    """
    try:
        plantuml = PlantUMLExtractor.extract(text)
        return Parser(text=plantuml).parse().to_graph()
    except ParserError:
        return None
    except Exception as exc:
        print(f"Failed to parse graph: {exc}")
        return None


def graph_similarity_mask(embedder: TextEmbedder, candidate_graph: Graph, reference_graph: Graph) -> torch.Tensor:
    """Soft node-name similarity mask (reference rows x candidate columns), as ``GraphSimilarityMask``."""
    from uml_generator.domains.evaluation_models import EvaluationConfig
    from uml_generator.evalutation.graph_similarity import GraphSimilarityMask

    masker = GraphSimilarityMask(EvaluationConfig(), embedder=embedder)
    return masker.compute_mask(first_graph=candidate_graph, second_graph=reference_graph)


def graph_similarity_score(
    candidate: str,
    reference: str,
    embedder: TextEmbedder,
    *,
    similarity: GraphSimilarity | None = None,
    candidate_graph: Graph | None = None,
    reference_graph: Graph | None = None,
) -> float | None:
    """Structural graph similarity of a candidate diagram against a reference diagram.

    Batch semantics: None when either diagram does not parse or the matching fails (the batch matrices
    store NaN/None there).

    Args:
        candidate: The raw candidate output.
        reference: The reference PlantUML.
        embedder: Embedder of the node names (mask).
        similarity: Optional `GraphSimilarity` (e.g. with reduced steps); ICSA settings by default.
        candidate_graph: Optional pre-parsed candidate graph (cache).
        reference_graph: Optional pre-parsed reference graph (cache).

    Returns:
        The harmonic mean of the two matched fractions, or None.
    """
    import math

    from uml_generator.evalutation.graph_similarity import GraphSimilarity

    candidate_graph = candidate_graph if candidate_graph is not None else parse_graph(candidate)
    reference_graph = reference_graph if reference_graph is not None else parse_graph(reference)
    if candidate_graph is None or reference_graph is None:
        return None
    mask = graph_similarity_mask(embedder, candidate_graph, reference_graph)
    try:
        score = (similarity or GraphSimilarity()).compute_similarity_pair(candidate_graph, reference_graph, mask)
    except Exception as exc:  # same as GraphSimilarity._compute_pair_safely
        print(f"Graph similarity failed: {exc}")
        return None
    return None if math.isnan(score) else float(score)


def heuristics_of(candidate: str, **kwargs: Any) -> dict[str, float]:
    """All structural heuristics of a diagram (raises `ParserError` when it does not parse)."""
    from uml_generator.evalutation.heuristics import compute_heuristics_from_text

    return compute_heuristics_from_text(candidate, **kwargs)
