# uml_generator/evalutation/graph_similarity.py

import logging
import os

import numpy as np
import torch
from isographs import (
    discretize_greedy,
    discretize_hungarian_with_slack,
    fit_two_sided_partial,
)
from joblib import Parallel, delayed
from pydantic.dataclasses import dataclass

from uml_generator.core.data_loader import Experiment
from uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import Graph, Parser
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

    def compute_mask(
        self, first_graph: Graph, second_graph: Graph, m: int, n: int
    ) -> torch.Tensor:
        self.logger.info(
            "Computing name-based *soft* mask for graph matching (batched embeddings)"
        )
        if self.embedder is None:
            return torch.zeros((m, n), dtype=torch.float32)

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
            normalize_embeddings=True,
            batch_size=batch_size,
        )
        E_B = self.embedder.model.encode(
            names_B[:h],
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
            batch_size=batch_size,
        )

        # Similarity: rows=B, cols=A => (h,d) @ (d,w) = (h,w)
        S = E_B @ E_A.T  # cosine similarities in [-1, 1]

        # Make it a *prior-like* soft mask in [0, 1]
        S = (S + 1.0) * 0.5
        S = S.clamp_(0.0, 1.0).to(dtype=torch.float32)

        mask[:h, :w] = S.detach().cpu()
        return mask

    @staticmethod
    def _parse_to_graph(plantuml_text: str) -> Graph:
        cleaned = PlantUMLExtractor.extract(plantuml_text)
        return Parser(text=cleaned).parse().to_graph()

    def _compute_cell(
        self,
        r: int,
        c: int,
        A: Graph,
        B: Graph,
        use_name_prior: bool,
        ref_name: str,
        gen_name: str,
    ) -> tuple[int, int, float]:
        try:
            sim = self.compute_pair_similarity(A, B, use_name_prior=use_name_prior)
            return r, c, float(sim.greedy_matched_frac)
        except Exception as e:
            self.logger.error(
                "Graph match failed (ref=%s, gen=%s): %s", ref_name, gen_name, e
            )
            return r, c, float("nan")

    def compute_pair_similarity(
        self, first_graph: Graph, second_graph: Graph, use_name_prior: bool = True
    ) -> GraphSimilarityResult:
        """
        Pairwise similarity (old behavior): first_graph = A, second_graph = B.
        """
        A = torch.tensor(first_graph.adjacency_matrix, dtype=torch.float32)
        B = torch.tensor(second_graph.adjacency_matrix, dtype=torch.float32)

        n = A.shape[0]
        m = B.shape[0]

        mask_soft = None
        if use_name_prior:
            mask_soft = (
                self.compute_mask(first_graph, second_graph, m=m, n=n)
                .to(A.device)
                .to(A.dtype)
            )
            self.logger.info(mask_soft)

        self.logger.info("Fitting two-sided partial graph matching model")
        W_soft, model, _hist = fit_two_sided_partial(
            A,
            B,
            mask_soft=mask_soft,
            steps=2000,
            lr=0.5,
            momentum=0.9,
            weight_decay=0.0,
            s=3,
            use_projection=True,
            proj_iters=30,
            temperature=1.0,
            temperature_anneal=lambda t, T: max(0.05, 0.999 * T),
            mask_hard_threshold=0.2,
            slack_prior=0.1,
            loss_type="bce",
            use_weighted_bce=True,
            lambda_kl=0.1,
            row_entropy_weight=0.02,
            col_overuse_weight=0.2,
            verbose_every=500,
            seed=settings.get("seed", 23),
        )

        B_hat, _ = model.forward(A)
        proj_matrix_sim = GraphSimilarity.matrix_sim(B, B_hat)

        assign_greedy, _P_greedy = discretize_greedy(
            W_soft, n_real=A.shape[0], prefer_unique=True
        )
        matched_frac = (assign_greedy >= 0).float().mean().item()

        assign_h, _P_hung = discretize_hungarian_with_slack(
            W_soft, n_real=A.shape[0], unmatched_cost=0.2
        )
        matched_frac_h = (assign_h.numpy() >= 0).mean()

        return GraphSimilarityResult(proj_matrix_sim, matched_frac, matched_frac_h)

    def compute_similarity(
        self,
        group: list[Experiment],
        use_name_prior: bool = True,
        n_jobs: int | None = None,
        batch_size: int = 1,
    ):
        """
        Compute an (n x n) matrix of greedy_matched_frac.

        Rows = reference diagrams (B)
        Cols = generated diagrams (A)

        Parallelizes per-cell computation via joblib (threading backend).
        """
        # Important to avoid oversubscription when running many joblib workers
        try:
            torch.set_num_threads(1)
            torch.set_num_interop_threads(1)
        except Exception:
            pass

        n = len(group)
        out = np.full((n, n), np.nan, dtype=np.float32)

        # Pre-parse once (serial)
        gen_graphs: list[Graph | None] = [None] * n
        ref_graphs: list[Graph | None] = [None] * n

        for i, exp in enumerate(group):
            try:
                gen_graphs[i] = self._parse_to_graph(exp.generated_diagram)
            except Exception as e:
                self.logger.error(
                    "Failed to parse generated diagram (%s): %s", exp.reference_name, e
                )

            try:
                ref_graphs[i] = self._parse_to_graph(exp.reference_diagram)
            except Exception as e:
                self.logger.error(
                    "Failed to parse reference diagram (%s): %s", exp.reference_name, e
                )

        # Build tasks (only valid pairs)
        tasks: list[tuple[int, int, Graph, Graph, str, str]] = []
        for r in range(n):
            B = ref_graphs[r]
            if B is None:
                continue
            for c in range(n):
                A = gen_graphs[c]
                if A is None:
                    continue
                tasks.append(
                    (r, c, A, B, group[r].reference_name, group[c].reference_name)
                )

        if not tasks:
            return out

        if n_jobs is None:
            # conservative default; adjust if you want to push harder
            n_jobs = min(os.cpu_count() or 1, len(tasks))

        self.logger.info(
            "Computing greedy matrix in parallel: n=%d, tasks=%d, n_jobs=%d",
            n,
            len(tasks),
            n_jobs,
        )

        # Use threading backend to avoid pickling Graph objects
        results = Parallel(
            n_jobs=n_jobs,
            backend="threading",
            batch_size=batch_size,
        )(
            delayed(self._compute_cell)(
                r=r,
                c=c,
                A=A,
                B=B,
                use_name_prior=use_name_prior,
                ref_name=ref_name,
                gen_name=gen_name,
            )
            for (r, c, A, B, ref_name, gen_name) in tasks
        )

        for r, c, val in results:
            out[r, c] = val

        return out

    @staticmethod
    def matrix_sim(mat_a, mat_b) -> float:
        sim = (mat_a * mat_b).sum() / (mat_a.norm() * mat_b.norm())
        return float(sim.detach().cpu())
