import logging
from statistics import harmonic_mean

import torch
from isographs import (
    discretize_greedy,
    fit_two_sided_partial,
)
from pydantic.dataclasses import dataclass

from uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import Graph, Parser
from uml_generator.utils.config import settings

"""Module for calculating similarity between UML graphs using graph matching and embeddings."""


@dataclass
class GraphSimilarityResult:
    """Result of a graph similarity computation.

    Attributes:
        proj_matrix_sim: Similarity score of the projection matrices.
        greedy_matched_frac: Fraction of nodes matched using greedy matching.
        hungarian_matched_frac: Fraction of nodes matched using Hungarian matching.
    """
    proj_matrix_sim: float
    greedy_matched_frac: float | None = None
    hungarian_matched_frac: float | None = None


class GraphSimilarityMask:
    """Computes a soft similarity mask between two graphs based on node name embeddings."""

    def __init__(
        self,
        eval_config: EvaluationConfig,
        embedder: CodeEmbedding | None = None,
    ):
        """Initializes the GraphSimilarityMask.

        Args:
            eval_config: Configuration for evaluation, containing the embedding model.
            embedder: Optional pre-initialized CodeEmbedding instance.
        """
        self.embedder = embedder or CodeEmbedding(eval_config.embedding_model or "")

    def compute_mask(
        self,
        first_graph: Graph,
        second_graph: Graph,
    ) -> torch.Tensor:
        """Computes a soft similarity mask between the nodes of two graphs.

        Args:
            first_graph: The first graph.
            second_graph: The second graph.

        Returns:
            A tensor representing the soft similarity mask.
        """
        names_a = first_graph.node_names
        names_b = second_graph.node_names

        embeddings_a, embeddings_b = self._encode_centered_embeddings(names_a, names_b)
        embeddings_a = self._normalize_rows(embeddings_a)
        embeddings_b = self._normalize_rows(embeddings_b)

        mask = torch.matmul(embeddings_a, embeddings_b.T)
        return mask

    @staticmethod
    def _normalize_rows(embeddings: torch.Tensor) -> torch.Tensor:
        """Normalizes the rows of the embedding tensor.

        Args:
            embeddings: The embedding tensor to normalize.

        Returns:
            The normalized embedding tensor.
        """
        norms = embeddings.norm(dim=1, keepdim=True).clamp_min(1.0e-12)
        return embeddings / norms

    def _encode_centered_embeddings(
        self,
        names_a: list[str],
        names_b: list[str],
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """Encodes node names into centered embeddings.

        Args:
            names_a: Node names of the first graph.
            names_b: Node names of the second graph.

        Returns:
            A tuple of tensors containing the centered embeddings for both graphs.
        """
        embeddings_a = self._encode_names(names_a)
        embeddings_b = self._encode_names(names_b)

        center = (embeddings_a.mean(dim=0, keepdim=True) + embeddings_b.mean(dim=0, keepdim=True)) / 2
        embeddings_a = embeddings_a - center
        embeddings_b = embeddings_b - center

        return embeddings_a, embeddings_b

    def _encode_names(self, names: list[str]) -> torch.Tensor:
        """Encodes a list of names using the embedder.

        Args:
            names: List of names to encode.

        Returns:
            A tensor of embeddings.
        """
        return self.embedder.model.encode(
            names,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=False,
        )


class GraphSimilarity:
    """Calculates similarity between UML graphs using graph matching algorithms."""

    MATCHING_CONFIG = dict(
        steps=5000,
        lr=0.1,
        loss_type="bce",
        lambda_kl=0.1,
        row_entropy_weight=0.02,
        col_overuse_weight=0.2,
        verbose_every=None,
        seed=23,
    )

    def __init__(
        self,
        verbose_every: int | None = None,
    ):
        """Initializes the GraphSimilarity calculator.

        Args:
            verbose_every: Interval for printing progress during matching.
        """
        self.verbose_every = verbose_every

        names_A = first_graph.component_names  # columns
        names_B = second_graph.component_names  # rows

        mask = torch.zeros((m, n), dtype=torch.float32)

        # Fill only real-name region; keep padded nodes as zeros.
        h = min(len(names_B), m)  # rows
        w = min(len(names_A), n)  # cols
        if h == 0 or w == 0:
            return mask

        batch_size = 13

        E_A = self.embedder.model.encode(
            names_A[:w],
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=False,
            batch_size=batch_size,
        )
        E_B = self.embedder.model.encode(
            names_B[:h],
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=False,
            batch_size=batch_size,
        )

        E_mean = torch.vstack([E_A, E_B]).mean(dim=0, keepdim=True)
        E_A = E_A - E_mean
        E_A = E_A / torch.maximum(torch.tensor(1.0e-12), E_A.norm())
        E_B = E_B - E_mean
        E_B = E_B / torch.maximum(torch.tensor(1.0e-12), E_B.norm())

        # Similarity: rows=B, cols=A => (h,d) @ (d,w) = (h,w)
        S = E_B @ E_A.T  # cosine similarities in [-1, 1]

        # Make it a *prior-like* soft mask in [0, 1]
        # S = (S + 1.0) * 0.5
        # S = S.abs()
        S = S.clamp_(0.0, 1.0).to(dtype=torch.float32)

        mask[:h, :w] = S.detach().cpu()
        return mask

    @staticmethod
    def _parse_to_graph(plantuml_text: str) -> Graph:
        cleaned = PlantUMLExtractor.extract(plantuml_text)
        return Parser(text=cleaned).parse().to_graph()

    def compute_pair_similarity(
        self,
        first_graph: Graph,
        second_graph: Graph,
        mask_soft: torch.Tensor,
    ) -> float:
        """Computes the similarity score between a pair of graphs.

        Args:
            first_graph: The first graph.
            second_graph: The second graph.
            mask_soft: The soft similarity mask between nodes.

        Returns:
            The harmonic mean of the matched fractions in both directions.
        """
        adjacency_a = self._to_adjacency_tensor(first_graph)
        adjacency_b = self._to_adjacency_tensor(second_graph)

        matched_a_to_b = self._matched_fraction(adjacency_b, adjacency_a, mask_soft)
        matched_b_to_a = self._matched_fraction(adjacency_a, adjacency_b, mask_soft.T)

        return proj_matrix_sim, W_soft

    def compute_similarity_from_parsed(
        self,
        date_key: str,
        path: str,
        names: list[str],
        gen_graphs: list[Graph | None],
        ref_graphs: list[Graph | None],
        use_name_prior: bool = True,
        masks_by_pair: dict[tuple[int, int], torch.Tensor] | None = None,
    ) -> list[float]:
        """Computes similarity scores along the diagonal (paired graphs).

        Args:
            names: List of names for the pairs.
            gen_graphs: List of generated graphs (may contain None).
            ref_graphs: List of reference graphs.
            masks_by_pair: Optional precomputed masks for pairs.

        Returns:
            A list of similarity scores.
        """
        self._validate_lengths(names, gen_graphs, ref_graphs)

        scores = []
        for i in range(len(names)):
            gen_g = gen_graphs[i]
            ref_g = ref_graphs[i]

            mask = None
            if masks_by_pair is not None:
                mask = masks_by_pair.get((i, i))

            if mask is None and gen_g is not None:
                mask_gen = GraphSimilarityMask(EvaluationConfig(embedding_model=""))
                mask = mask_gen.compute_mask(gen_g, ref_g)

            score = self._compute_pair_safely(gen_g, ref_g, mask, (names[i], names[i]))
            scores.append(score if score is not None else 0.0)

        return scores.cpu().numpy().tolist() if isinstance(scores, torch.Tensor) else scores

    def compute_similarity_matrix(
        self,
        names: list[str],
        gen_graphs: list[Graph | None],
        ref_graphs: list[Graph],
        masks_by_pair: dict[tuple[int, int], torch.Tensor],
        n_jobs: int = 1,
    ) -> list[list[float]]:
        """Computes a similarity matrix between two sets of graphs.

        Args:
            names: List of names for the graphs.
            gen_graphs: List of generated graphs.
            ref_graphs: List of reference graphs.
            masks_by_pair: Precomputed masks for all pairs.
            n_jobs: Number of parallel jobs to use.

        Returns:
            A 2D list representing the similarity matrix.
        """
        self._validate_lengths(names, gen_graphs, ref_graphs)

        n_gen = len(gen_graphs)
        n_ref = len(ref_graphs)
        matrix = [[0.0] * n_ref for _ in range(n_gen)]

        def process_pair(i, j):
            mask = masks_by_pair.get((i, j))
            return i, j, self._compute_pair_safely(gen_graphs[i], ref_graphs[j], mask, (names[i], names[j]))

        pairs = [(i, j) for i in range(n_gen) for j in range(n_ref)]
        results = Parallel(n_jobs=n_jobs)(
            delayed(process_pair)(i, j) for i, j in pairs
        )

        for i, j, score in results:
            matrix[i][j] = score if score is not None else 0.0

        return matrix

    @staticmethod
    def matrix_sim(mat_a: torch.Tensor, mat_b: torch.Tensor) -> float:
        """Computes the similarity between two matrices.

        Args:
            mat_a: The first matrix.
            mat_b: The second matrix.

        Returns:
            The matrix similarity score.
        """
        denominator = mat_a.norm() * mat_b.norm()
        if denominator == 0:
            return 0.0

        sim = torch.nn.functional.cosine_similarity(mat_a.flatten(), mat_b.flatten(), dim=0)
        return float(sim.detach().cpu())

    @staticmethod
    def _to_adjacency_tensor(graph: Graph) -> torch.Tensor:
        """Converts a Graph's adjacency matrix to a torch Tensor.

        Args:
            graph: The graph to convert.

        Returns:
            A float32 tensor of the adjacency matrix.
        """
        return torch.tensor(graph.adjacency_matrix, dtype=torch.float32)

    def _matched_fraction(
        self,
        target: torch.Tensor,
        source: torch.Tensor,
        mask_soft: torch.Tensor,
    ) -> float:
        """Computes the fraction of nodes matched between two graphs.

        Args:
            target: Adjacency matrix of the target graph.
            source: Adjacency matrix of the source graph.
            mask_soft: Soft similarity mask between nodes.

        Returns:
            The fraction of nodes that were matched.
        """
        matching_config = self.MATCHING_CONFIG.copy()
        matching_config["verbose_every"] = self.verbose_every

        assignments = fit_two_sided_partial(
            source,
            target,
            mask_soft,
            **matching_config,
        )

        return float((assignments >= 0).float().mean().item())

    def _compute_pair_safely(
        self,
        first_graph: Graph | None,
        second_graph: Graph | None,
        mask_soft: torch.Tensor | None,
        pair_label: tuple[str, str],
    ) -> float | None:
        """Safely computes similarity for a pair of graphs, handling None values.

        Args:
            first_graph: The first graph (can be None).
            second_graph: The second graph (can be None).
            mask_soft: The similarity mask (can be None).
            pair_label: Label identifying the pair for logging.

        Returns:
            The similarity score or None if any input is missing.
        """
        if first_graph is None or second_graph is None or mask_soft is None:
            return None

        try:
            return self.compute_similarity_pair(first_graph, second_graph, mask_soft)
        except Exception as e:
            if self.verbose_every:
                print(f"Error computing similarity for {pair_label}: {e}")
            return None

    @staticmethod
    def _validate_lengths(
        names: list[str],
        gen_graphs: list[Graph | None],
        ref_graphs: list[Graph],
    ) -> None:
        """Validates that the input lists have consistent lengths.

        Args:
            names: List of names.
            gen_graphs: List of generated graphs.
            ref_graphs: List of reference graphs.

        Raises:
            ValueError: If lengths are inconsistent.
        """
        n = len(names)
        if len(gen_graphs) != n or len(ref_graphs) != n:
            raise ValueError(
                f"Inconsistent lengths: names({n}), gen_graphs({len(gen_graphs)}), ref_graphs({len(ref_graphs)})"
            )
