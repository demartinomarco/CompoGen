import logging

import torch
from isographs import discretize_greedy, discretize_hungarian_with_slack, fit_two_sided_partial
from pydantic.dataclasses import dataclass

from uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator.evalutation.plantuml_parser import Graph
from uml_generator.utils.config import settings


@dataclass
class GraphSimilarityResult:
    proj_matrix_sim: float
    greedy_matched_frac: float
    hungarian_matched_frac: float


class GraphSimilarity:
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.embedder = (
            CodeEmbedding(settings.get("Evaluation.components_names_embedding_model"))
            if settings.get("Evaluation.graph_masking")
            else None
        )

    def compute_mask(self, first_graph: Graph, second_graph: Graph, m: int, n: int) -> torch.Tensor:
        self.logger.info("Computing name-based mask for graph matching")
        names_A = first_graph.component_names
        names_B = second_graph.component_names

        mask = torch.zeros((m, n), dtype=torch.float32)

        thr = settings.get("Evaluation.components_names_similarity_threshold")

        # Fill only real-name region; keep padded nodes as zeros.
        h = min(len(names_B), m)
        w = min(len(names_A), n)

        for i in range(h):  # B index (row)
            for j in range(w):  # A index (col)
                if self.embedder.similarity(names_A[j], names_B[i]) > thr:
                    mask[i, j] = 1.0

        return mask

    def compute_similarity(
        self, first_graph: Graph, second_graph: Graph, use_name_prior: bool = True
    ) -> GraphSimilarityResult:
        A = torch.tensor(first_graph.adjacency_matrix, dtype=torch.float32)

        B = torch.tensor(second_graph.adjacency_matrix, dtype=torch.float32)

        # A: n x n, B: m x m
        n = A.shape[0]
        m = B.shape[0]

        mask_soft = None
        if use_name_prior:
            mask_soft = self.compute_mask(first_graph, second_graph, m=m, n=n).to(A.device).to(A.dtype)

        self.logger.info("Fitting two-sided partial graph matching model")
        W_soft, model, hist = fit_two_sided_partial(
            A=A,
            B=B,
            mask_soft=mask_soft,
            steps=3000,
            lr=0.3,
            loss_type="l2",
            lambda_kl=0.1,
            row_entropy_weight=0.02,
            col_overuse_weight=0.2,
            verbose_every=500,
            seed=settings.get("seed", 23),
        )

        B_hat, _ = model.forward(A)
        self.logger.info(B_hat)
        proj_matrix_sim = GraphSimilarity.matrix_sim(B, B_hat)
        self.logger.info(f"Projection matrix similarity: {proj_matrix_sim:.3f}")

        assign_greedy, P_greedy = discretize_greedy(W_soft, n_real=A.shape[0], prefer_unique=True)
        matched_frac = (assign_greedy >= 0).float().mean().item()
        self.logger.info(f"[greedy] matched fraction: {matched_frac:.3f}")

        assign_h, P_hung = discretize_hungarian_with_slack(W_soft, n_real=A.shape[0], unmatched_cost=0.2)
        matched_frac_h = (assign_h.numpy() >= 0).mean()
        self.logger.info(f"hungarian matching fraction: {matched_frac_h:.3f}")
        return GraphSimilarityResult(proj_matrix_sim, matched_frac, matched_frac_h)

    @staticmethod
    def matrix_sim(mat_a, mat_b) -> float:
        sim = (mat_a * mat_b).sum() / (mat_a.norm() * mat_b.norm())
        return float(sim.detach().cpu())
