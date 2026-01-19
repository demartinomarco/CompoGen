import logging
import torch
from isographs import fit_two_sided_partial, discretize_hungarian_with_slack

from uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator.evalutation.plantuml_parser import Graph
from uml_generator.utils.config import settings


class GraphSimilarity:
    def __init__(self, first_graph: Graph, second_graph: Graph):
        self.logger = logging.getLogger(__name__)
        self.first_graph = first_graph
        self.second_graph = second_graph
        self.n = None

    def compute_mask(self, m: int, n: int) -> torch.Tensor:
        self.logger.info("Computing name-based mask for graph matching")
        names_A = self.first_graph.component_names
        names_B = self.second_graph.component_names

        mask = torch.zeros((m, n), dtype=torch.float32)

        embedder = CodeEmbedding(settings.get("Evaluation.components_names_embedding_model"))
        thr = settings.get("Evaluation.components_names_similarity_threshold")

        # Fill only real-name region; keep padded nodes as zeros.
        h = min(len(names_B), m)
        w = min(len(names_A), n)

        for i in range(h):  # B index (row)
            for j in range(w):  # A index (col)
                if embedder.similarity(names_A[j], names_B[i]) > thr:
                    mask[i, j] = 1.0

        return mask

    def compute_similarity(self, use_name_prior: bool = True) -> float:
        A = torch.tensor(
            self.first_graph.adjacency_matrix,
            dtype=torch.float32
        )

        B = torch.tensor(
            self.second_graph.adjacency_matrix,
            dtype=torch.float32
        )

        # A: n x n, B: m x m
        n = A.shape[0]
        m = B.shape[0]

        mask_soft = None
        if use_name_prior:
            mask_soft = self.compute_mask(m=m, n=n).to(A.device).to(A.dtype)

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
            seed=0,
        )

        assign_h, P_hung = discretize_hungarian_with_slack(W_soft, n_real=A.shape[0], unmatched_cost=0.2)
        matched_frac_h = (assign_h.numpy() >= 0).mean()
        self.logger.info(f"hungarian matching fraction: {matched_frac_h:.3f}")
        return matched_frac_h
