import math
from dataclasses import dataclass
from statistics import harmonic_mean

import torch
from isographs import discretize_greedy, fit_two_sided_partial
from joblib import Parallel, delayed

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.evalutation.code_embedding import CodeEmbedding, TextEmbedder
from uml_generator.evalutation.plantuml_parser.graph import Graph


@dataclass(frozen=True)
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


def matched_fraction(
    target: torch.Tensor,
    source: torch.Tensor,
    mask_soft: torch.Tensor,
    matching_config: dict,
) -> float:
    """Fraction of the target nodes matched by a partial two-sided alignment of source onto target.

    One direction of `GraphSimilarity.compute_similarity_pair` (module-level so that worker
    processes can run the two directions in parallel).

    Args:
        target: Adjacency matrix of the target graph.
        source: Adjacency matrix of the source graph.
        mask_soft: Soft similarity mask between nodes (target rows x source columns).
        matching_config: Keyword arguments of `fit_two_sided_partial`.

    Returns:
        The fraction of target nodes that were matched.
    """
    weights, _, _ = fit_two_sided_partial(
        A=target,
        B=source,
        mask_soft=mask_soft,
        **matching_config,
    )

    assignments, _ = discretize_greedy(
        weights,
        n_real=target.shape[0],
        prefer_unique=True,
    )

    return float((assignments >= 0).float().mean().item())


class GraphSimilarityMask:
    """Computes a soft similarity mask between two graphs based on node name embeddings."""

    def __init__(
        self,
        eval_config: EvaluationConfig,
        embedder: TextEmbedder | None = None,
    ):
        """Initializes the GraphSimilarityMask.

        Args:
            eval_config: Configuration for evaluation, containing the embedding model.
            embedder: Optional embedder (in-process `CodeEmbedding` or the remote
                `RemoteEmbeddingClient`). Defaults to a `CodeEmbedding` of
                `eval_config.embedding_model`, as in the ICSA runs.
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

        m = len(names_b)
        n = len(names_a)

        mask = torch.zeros((m, n), dtype=torch.float32)

        if m == 0 or n == 0:
            return mask

        embeddings_a, embeddings_b = self._encode_centered_embeddings(
            names_a,
            names_b,
        )

        similarity = embeddings_b @ embeddings_a.T
        similarity = similarity.clamp(0.0, 1.0).to(dtype=torch.float32)

        mask[:, :] = similarity.detach().cpu()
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

        mean_embedding = torch.vstack([embeddings_a, embeddings_b]).mean(
            dim=0,
            keepdim=True,
        )

        embeddings_a = self._normalize_rows(embeddings_a - mean_embedding)
        embeddings_b = self._normalize_rows(embeddings_b - mean_embedding)

        return embeddings_a, embeddings_b

    def _encode_names(self, names: list[str]) -> torch.Tensor:
        """Encodes a list of names using the embedder.

        Args:
            names: List of names to encode.

        Returns:
            A tensor of embeddings.
        """
        return self.embedder.encode(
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
        verbose_every: int | None = MATCHING_CONFIG["verbose_every"],
        steps: int | None = None,
    ):
        """Initializes the GraphSimilarity calculator.

        Args:
            verbose_every: Interval for printing progress during matching.
            steps: Optional number of optimisation steps of the matching; None keeps the ICSA
                setting (``MATCHING_CONFIG["steps"]`` = 5000). Fewer steps are faster but give
                slightly different scores (see ``docs/m3_evaluation.md``).
        """
        self.verbose_every = verbose_every
        self.steps = steps

    def matching_config(self) -> dict:
        """The matching hyper-parameters used by this instance."""
        config = {**self.MATCHING_CONFIG, "verbose_every": self.verbose_every}
        if self.steps is not None:
            config["steps"] = self.steps
        return config

    def compute_similarity_pair(
        self,
        first_graph: Graph,
        second_graph: Graph,
        mask_soft: torch.Tensor,
    ) -> float:
        adjacency_a = self._to_adjacency_tensor(first_graph)
        adjacency_b = self._to_adjacency_tensor(second_graph)

        mask_soft = mask_soft.to(device=adjacency_a.device, dtype=adjacency_a.dtype)

        matched_b_to_a = self._matched_fraction(
            target=adjacency_a,
            source=adjacency_b,
            mask_soft=mask_soft,
        )

        matched_a_to_b = self._matched_fraction(
            target=adjacency_b,
            source=adjacency_a,
            mask_soft=mask_soft.T,
        )

        return float(harmonic_mean([matched_b_to_a, matched_a_to_b]))

    def compute_similarity_diagonal(
        self,
        names: list[str],
        gen_graphs: list[Graph | None],
        ref_graphs: list[Graph],
        masks_by_pair: dict[tuple[int, int], torch.Tensor] | None = None,
    ) -> list[float]:
        self._validate_lengths(names, gen_graphs, ref_graphs)

        masks_by_pair = masks_by_pair or {}
        scores = torch.full((len(names),), float("nan"), dtype=torch.float32)

        for i, name in enumerate(names):
            score = self._compute_pair_safely(
                first_graph=gen_graphs[i],
                second_graph=ref_graphs[i],
                mask_soft=masks_by_pair.get((i, i)),
                pair_label=(name, name),
            )

            if score is not None:
                scores[i] = score

        return scores.cpu().numpy().tolist()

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

        n = len(names)
        matrix = [[math.nan for _ in range(n)] for _ in range(n)]
        pairs = [(i, j) for i in range(n) for j in range(n)]

        if n_jobs == 1:
            for i, j in pairs:
                score = self._compute_pair_safely(
                    first_graph=gen_graphs[i],
                    second_graph=ref_graphs[j],
                    mask_soft=masks_by_pair.get((i, j)),
                    pair_label=(names[i], names[j]),
                )
                if score is not None:
                    matrix[i][j] = float(score)
        else:
            scores = Parallel(n_jobs=n_jobs, prefer="processes")(
                delayed(self._compute_pair_safely)(
                    first_graph=gen_graphs[i],
                    second_graph=ref_graphs[j],
                    mask_soft=masks_by_pair.get((i, j)),
                    pair_label=(names[i], names[j]),
                )
                for i, j in pairs
            )
            for (i, j), score in zip(pairs, scores):
                if score is not None:
                    matrix[i][j] = float(score)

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
            return math.nan

        sim = (mat_a * mat_b).sum() / denominator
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
        return matched_fraction(target, source, mask_soft, self.matching_config())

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
            score = self.compute_similarity_pair(first_graph, second_graph, mask_soft)
            print(f"{pair_label[0]} vs {pair_label[1]} -> proj={score:.6f}")
            return score
        except Exception as exc:
            print(f"Failed for pair ({pair_label[0]}, {pair_label[1]}): {exc}")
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
                f"Length mismatch: names={n}, "
                f"gen_graphs={len(gen_graphs)}, "
                f"ref_graphs={len(ref_graphs)}"
            )
