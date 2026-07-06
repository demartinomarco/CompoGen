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


@dataclass
class GraphSimilarityResult:
    proj_matrix_sim: float
    greedy_matched_frac: float | None = None
    hungarian_matched_frac: float | None = None


class GraphSimilarityMask:
    def __init__(
        self,
        eval_config: EvaluationConfig,
        embedder: CodeEmbedding | None = None,
    ):
        self.embedder = embedder or CodeEmbedding(eval_config.embedding_model or "")

    def compute_mask(
        self,
        first_graph: Graph,
        second_graph: Graph,
    ) -> torch.Tensor:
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
        norms = embeddings.norm(dim=1, keepdim=True).clamp_min(1.0e-12)
        return embeddings / norms

    def _encode_centered_embeddings(
        self,
        names_a: list[str],
        names_b: list[str],
    ) -> tuple[torch.Tensor, torch.Tensor]:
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
        return self.embedder.model.encode(
            names,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=False,
        )


class GraphSimilarity:
    def __init__(self, mask=False):
        self.logger = logging.getLogger(__name__)
        self.embedder = None if not mask else CodeEmbedding(settings.get("Evaluation.components_names_embedding_model"))

    def compute_mask(self, first_graph: Graph, second_graph: Graph, m: int, n: int) -> torch.Tensor:
        self.logger.info("Computing name-based *soft* mask for graph matching (batched embeddings)")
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
        mask_soft: torch.Tensor | None = None,
    ) -> tuple[float, torch.Tensor]:
        """
        Returns:
        proj_matrix_sim (float),
        W_soft (torch.Tensor)  # for discretization outside this method
        """
        A = torch.tensor(first_graph.adjacency_matrix, dtype=torch.float32)
        B = torch.tensor(second_graph.adjacency_matrix, dtype=torch.float32)

        # Ensure mask is on same device/dtype if provided
        if mask_soft is not None:
            mask_soft = mask_soft.to(device=A.device, dtype=A.dtype)

        self.logger.info("Fitting two-sided partial graph matching model")

        config = dict(
            steps=10000,
            lr=0.1,
            loss_type="bce",
            lambda_kl=0.1,
            row_entropy_weight=0.02,
            col_overuse_weight=0.2,
            verbose_every=None,
            seed=settings.get("seed", 23),
        )
        # B -> A
        W_soft, model, hist = fit_two_sided_partial(A=A, B=B, mask_soft=mask_soft, **config)
        assign_greedy, P_greedy = discretize_greedy(W_soft, n_real=A.shape[0], prefer_unique=True)
        matched_frac_b_to_a = (assign_greedy >= 0).float().mean().item()
        # A -> B
        W_soft, model, hist = fit_two_sided_partial(A=B, B=A, mask_soft=mask_soft.T, **config)
        assign_greedy, P_greedy = discretize_greedy(W_soft, n_real=B.shape[0], prefer_unique=True)
        matched_frac_a_to_b = (assign_greedy >= 0).float().mean().item()

        proj_matrix_sim = harmonic_mean([matched_frac_b_to_a, matched_frac_a_to_b])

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
    ):
        masks_by_pair = masks_by_pair or {}
        n = len(names)

        if len(gen_graphs) != n or len(ref_graphs) != n:
            raise ValueError(f"Length mismatch: names={n}, gen_graphs={len(gen_graphs)}, ref_graphs={len(ref_graphs)}")

        # self.logger.warning(
        #    "[date=%s] Graph similarity computation started",
        #    date_key,
        # )

        out = torch.full((n,), float("nan"), dtype=torch.float32)

        for i in range(n):
            A = gen_graphs[i]
            B = ref_graphs[i]

            if A is None or B is None:
                continue

            try:
                mask_soft = masks_by_pair.get((i, i)) if use_name_prior else None
                sim, W_soft = self.compute_pair_similarity(A, B, mask_soft=mask_soft)
                out[i] = sim

            except Exception as e:
                self.logger.error(
                    "Graph match failed (ref=%s, gen=%s, date_key=%s, path=%s): %s",
                    names[i],
                    names[i],
                    date_key,
                    path,
                    e,
                )

        # self.logger.warning(
        #    "[date=%s] Graph similarity computation done",
        #    date_key,
        # )
        return out.cpu().numpy().tolist()

    @staticmethod
    def matrix_sim(mat_a, mat_b) -> float:
        sim = (mat_a * mat_b).sum() / (mat_a.norm() * mat_b.norm())
        return float(sim.detach().cpu())
