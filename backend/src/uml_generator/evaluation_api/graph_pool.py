"""Graph similarity with the two matching directions in worker processes.

One graph-similarity pair runs two independent partial matchings (candidate→reference and
reference→candidate) of ``steps`` optimisation steps each (5000 in ICSA, about 10-20 s of CPU each). The
matrices are tiny, so the cost is Python/torch overhead that threads cannot overlap; separate processes
can. `ParallelGraphSimilarity` keeps the computation of `GraphSimilarity.compute_similarity_pair`
(each direction is `graph_similarity.matched_fraction` with the same tensors and seed), so scores are
identical, but the two directions (and several references) run concurrently.
"""
from __future__ import annotations

import multiprocessing
import os
import threading
from concurrent.futures import Executor, ProcessPoolExecutor
from statistics import harmonic_mean

import numpy as np
import torch

from uml_generator.evalutation.graph_similarity import GraphSimilarity

GRAPH_WORKERS_ENV = "COMPOGEN_EVAL_GRAPH_WORKERS"


def _direction_job(
    target: list[list[float]],
    source: list[list[float]],
    mask: np.ndarray,
    transpose: bool,
    matching_config: dict,
) -> float:
    import torch

    from uml_generator.evalutation.graph_similarity import matched_fraction

    target_t = torch.tensor(target, dtype=torch.float32)
    source_t = torch.tensor(source, dtype=torch.float32)
    mask_t = torch.from_numpy(mask).to(dtype=target_t.dtype)
    if transpose:
        mask_t = mask_t.T  # the same (non-contiguous) view as GraphSimilarity.compute_similarity_pair
    return matched_fraction(target_t, source_t, mask_t, matching_config)


def _worker_init() -> None:
    import torch

    torch.set_num_threads(1)


_POOL: ProcessPoolExecutor | None = None
_POOL_LOCK = threading.Lock()


def default_workers() -> int:
    configured = os.environ.get(GRAPH_WORKERS_ENV)
    if configured:
        return max(1, int(configured))
    return max(2, min(8, (os.cpu_count() or 2) // 2))


def get_graph_pool() -> ProcessPoolExecutor:
    """Process-wide pool (spawned workers: no fork of a process with torch/OpenMP threads)."""
    global _POOL
    with _POOL_LOCK:
        if _POOL is None:
            _POOL = ProcessPoolExecutor(
                max_workers=default_workers(),
                mp_context=multiprocessing.get_context("spawn"),
                initializer=_worker_init,
            )
        return _POOL


def shutdown_graph_pool() -> None:
    global _POOL
    with _POOL_LOCK:
        if _POOL is not None:
            _POOL.shutdown(wait=False, cancel_futures=True)
            _POOL = None


class ParallelGraphSimilarity(GraphSimilarity):
    """`GraphSimilarity` whose two matching directions run on an executor (worker processes by default)."""

    def __init__(self, steps: int | None = None, executor: Executor | None = None):
        super().__init__(steps=steps)
        self._executor = executor

    def compute_similarity_pair(self, first_graph, second_graph, mask_soft) -> float:
        executor = self._executor or get_graph_pool()
        adjacency_a = first_graph.adjacency_matrix
        adjacency_b = second_graph.adjacency_matrix
        mask = mask_soft.detach().cpu().to(dtype=torch.float32).numpy()
        config = self.matching_config()
        b_to_a = executor.submit(_direction_job, adjacency_a, adjacency_b, mask, False, config)
        a_to_b = executor.submit(_direction_job, adjacency_b, adjacency_a, mask, True, config)
        return float(harmonic_mean([b_to_a.result(), a_to_b.result()]))
