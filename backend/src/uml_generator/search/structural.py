"""Structural re-ranking: kNN candidates re-scored with the project's graph similarity.

The score is the ICSA structural metric (``GraphSimilarityMask`` + ``GraphSimilarity`` from
``evalutation/graph_similarity.py``, isographs two-sided partial matching, harmonic mean of the matched
fractions in both directions), with the query diagram as the candidate and the indexed diagram as the
reference. To make it usable at query time (about 19-23 s per pair at the metric's 5000 steps on CPU):

- only the top ``candidates`` semantic hits are re-ranked (default 10);
- the optimisation runs for ``steps`` steps instead of 5000 (default 500, about 2.3 s per pair; the
  measured accuracy/latency trade-off is in ``docs/m2_search.md``);
- pairs run in parallel in a persistent process pool (one torch thread per worker);
- node-name embeddings of indexed diagrams are precomputed at index time (``graph.node_embeddings``);
  query node names go through the cached remote embedder;
- pair scores are cached (LRU) per (query diagram, candidate, index version, steps);
- a time budget (``timeout_s``): candidates not scored in time are returned after the scored ones, in
  semantic order, with a warning (their pairs finish in the background and fill the cache).

torch and isographs are imported lazily, only when a structural query runs.
"""
from __future__ import annotations

import hashlib
import logging
import math
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Sequence
from concurrent.futures import Future, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from typing import Any

from uml_generator.search.embedding import SearchEmbedder

logger = logging.getLogger(__name__)

FULL_METRIC_STEPS = 5000


@dataclass(frozen=True)
class StructuralSettings:
    candidates: int = 10
    steps: int = 500
    timeout_s: float = 30.0
    workers: int = 4
    cache_size: int = 4096
    max_backlog: int = 40
    """Timed-out pairs keep running in the background (to fill the cache) only while fewer than this many
    are outstanding; beyond it, the not-yet-started ones are cancelled."""

    @classmethod
    def from_env(cls) -> "StructuralSettings":
        def number(name: str, default: float, cast=int):
            value = os.environ.get(name)
            return cast(value) if value not in (None, "") else default

        return cls(
            candidates=number("SEARCH_STRUCTURAL_CANDIDATES", cls.candidates),
            steps=number("SEARCH_STRUCTURAL_STEPS", cls.steps),
            timeout_s=number("SEARCH_STRUCTURAL_TIMEOUT_S", cls.timeout_s, float),
            workers=number("SEARCH_STRUCTURAL_WORKERS", cls.workers),
            max_backlog=number("SEARCH_STRUCTURAL_MAX_BACKLOG", cls.max_backlog),
        )


@dataclass
class PairResult:
    score: float | None
    alignment: list[tuple[str, str]] = field(default_factory=list)
    """(indexed node, query node) pairs matched by the alignment."""


class _PrecomputedEmbedder:
    """``TextEmbedder`` serving precomputed name vectors (the mask needs raw vectors as tensors)."""

    def __init__(self, vectors: dict[str, Sequence[float]]) -> None:
        self.vectors = vectors

    def encode(self, sentences, *, convert_to_tensor=False, show_progress_bar=False, normalize_embeddings=False):
        import numpy as np

        single = isinstance(sentences, str)
        names = [sentences] if single else list(sentences)
        matrix = np.asarray([self.vectors[n] for n in names], dtype=np.float32)
        result = matrix[0] if single else matrix
        if convert_to_tensor:
            import torch

            return torch.from_numpy(np.ascontiguousarray(result))
        return result


def _aligning_similarity(steps: int):
    """``GraphSimilarity`` with ``steps`` optimisation steps that also keeps the first alignment."""
    from isographs import discretize_greedy, fit_two_sided_partial

    from uml_generator.evalutation.graph_similarity import GraphSimilarity

    class AligningGraphSimilarity(GraphSimilarity):
        MATCHING_CONFIG = {**GraphSimilarity.MATCHING_CONFIG, "steps": steps}

        def __init__(self) -> None:
            super().__init__()
            self.assignments: list[list[int]] = []

        def _matched_fraction(self, target, source, mask_soft) -> float:
            # Same computation as GraphSimilarity._matched_fraction, keeping the assignments.
            weights, _, _ = fit_two_sided_partial(
                A=target, B=source, mask_soft=mask_soft, **{**self.MATCHING_CONFIG, "verbose_every": None}
            )
            assignments, _ = discretize_greedy(weights, n_real=target.shape[0], prefer_unique=True)
            self.assignments.append(assignments.tolist())
            return float((assignments >= 0).float().mean().item())

    return AligningGraphSimilarity()


def score_pair(
    query_graph: dict[str, Any],
    indexed_graph: dict[str, Any],
    name_vectors: dict[str, Sequence[float]],
    steps: int,
) -> PairResult:
    """Graph similarity of (query, indexed diagram); runs in a worker process or in-process."""
    from uml_generator.domains.evaluation_models import EvaluationConfig
    from uml_generator.evalutation.graph_similarity import GraphSimilarityMask
    from uml_generator.evalutation.plantuml_parser.graph import Graph

    graph_q = Graph(query_graph["adjacency"], query_graph["node_names"])
    graph_i = Graph(indexed_graph["adjacency"], indexed_graph["node_names"])
    if not graph_q.node_names or not graph_i.node_names:
        return PairResult(score=None)

    mask = GraphSimilarityMask(
        EvaluationConfig(embedding_model="precomputed"), embedder=_PrecomputedEmbedder(name_vectors)
    ).compute_mask(first_graph=graph_q, second_graph=graph_i)
    similarity = _aligning_similarity(steps)
    score = similarity.compute_similarity_pair(first_graph=graph_q, second_graph=graph_i, mask_soft=mask)

    alignment: list[tuple[str, str]] = []
    if similarity.assignments:
        # First call: target = query graph, source = indexed graph -> assignments[indexed] = query index.
        for i, j in enumerate(similarity.assignments[0]):
            if j >= 0:
                alignment.append((graph_i.node_names[i], graph_q.node_names[j]))
    return PairResult(score=None if math.isnan(score) else float(score), alignment=alignment)


def _init_worker() -> None:
    import torch

    torch.set_num_threads(1)


class StructuralReranker:
    def __init__(self, settings: StructuralSettings | None = None) -> None:
        self.settings = settings or StructuralSettings()
        self._pool: ProcessPoolExecutor | None = None
        self._pool_lock = threading.Lock()
        self._cache: OrderedDict[tuple[str, str, str, int], PairResult] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._outstanding: set[Future] = set()

    # cache ----------------------------------------------------------------------------------------

    def _cache_get(self, key):
        with self._cache_lock:
            result = self._cache.get(key)
            if result is not None:
                self._cache.move_to_end(key)
            return result

    def _cache_put(self, key, result: PairResult) -> None:
        with self._cache_lock:
            self._cache[key] = result
            self._cache.move_to_end(key)
            while len(self._cache) > self.settings.cache_size:
                self._cache.popitem(last=False)

    # pool -----------------------------------------------------------------------------------------

    def _executor(self) -> ProcessPoolExecutor | None:
        if self.settings.workers <= 0:
            return None
        with self._pool_lock:
            if self._pool is None:
                import multiprocessing

                self._pool = ProcessPoolExecutor(
                    max_workers=self.settings.workers,
                    mp_context=multiprocessing.get_context("spawn"),
                    initializer=_init_worker,
                )
            return self._pool

    def close(self) -> None:
        with self._pool_lock:
            if self._pool is not None:
                self._pool.shutdown(wait=False, cancel_futures=True)
                self._pool = None

    # re-ranking -----------------------------------------------------------------------------------

    def rerank(
        self,
        query_graph: dict[str, Any],
        candidates: list[dict[str, Any]],
        embedder: SearchEmbedder,
        *,
        index_version: str,
    ) -> tuple[dict[str, PairResult], list[str]]:
        """Scores each candidate document; returns {doc id: result} for the scored ones and warnings."""
        steps = self.settings.steps
        query_key = hashlib.sha256(repr((query_graph["node_names"], query_graph["adjacency"])).encode()).hexdigest()
        results: dict[str, PairResult] = {}
        pending: list[dict[str, Any]] = []
        for doc in candidates:
            cached = self._cache_get((query_key, doc["id"], index_version, steps))
            if cached is not None:
                results[doc["id"]] = cached
            else:
                pending.append(doc)
        if not pending:
            return results, []

        query_names = list(query_graph["node_names"])
        query_vectors = embedder.embed_documents(query_names, normalize=False) if query_names else []
        base_vectors = {n: [float(x) for x in v] for n, v in zip(query_names, query_vectors)}

        def job_args(doc: dict[str, Any]):
            graph = doc["graph"]
            vectors = dict(base_vectors)
            node_vectors = graph.get("node_embeddings") or []
            if len(node_vectors) != len(graph["node_names"]):  # index built without them: embed now
                node_vectors = embedder.embed_documents(graph["node_names"], normalize=False)
            for name, vector in zip(graph["node_names"], node_vectors):
                vectors.setdefault(name, [float(x) for x in vector])
            indexed = {"node_names": graph["node_names"], "adjacency": graph["adjacency"]}
            query = {"node_names": query_names, "adjacency": query_graph["adjacency"]}
            return query, indexed, vectors, steps

        deadline = time.monotonic() + self.settings.timeout_s
        executor = self._executor()
        warnings: list[str] = []
        if executor is None:
            for index, doc in enumerate(pending):
                if time.monotonic() > deadline:
                    warnings.append(
                        f"Structural re-rank: {len(pending) - index} of {len(candidates)} candidates were not "
                        f"scored within {self.settings.timeout_s:g} s."
                    )
                    break
                result = score_pair(*job_args(doc))
                self._cache_put((query_key, doc["id"], index_version, steps), result)
                results[doc["id"]] = result
        else:
            futures: dict[Future, str] = {}
            for doc in pending:
                future = executor.submit(score_pair, *job_args(doc))
                key = (query_key, doc["id"], index_version, steps)
                with self._cache_lock:
                    self._outstanding.add(future)
                future.add_done_callback(lambda f, key=key: self._store_future(key, f))
                futures[future] = doc["id"]
            done, not_done = wait(futures, timeout=max(0.0, deadline - time.monotonic()))
            failed = 0
            for future in done:
                try:
                    results[futures[future]] = future.result()
                except Exception as exc:  # a failed pair is reported as unscored
                    failed += 1
                    logger.warning("Structural scoring failed for %s: %s", futures[future], type(exc).__name__)
                    if isinstance(exc, BrokenProcessPool):
                        self.close()
            if failed:
                warnings.append(f"Structural re-rank: scoring failed for {failed} of {len(candidates)} candidates.")
            timed_out = len(not_done)
            with self._cache_lock:
                over_backlog = len(self._outstanding) > self.settings.max_backlog
            if over_backlog:  # don't let abandoned work pile up behind new requests
                for future in not_done:
                    future.cancel()
            if timed_out:
                warnings.append(
                    f"Structural re-rank: {timed_out} of {len(candidates)} candidates were not scored within "
                    f"{self.settings.timeout_s:g} s."
                )
        if len(results) < len(candidates):
            warnings.append("Unscored candidates follow the scored ones in semantic order (score 0).")
        return results, warnings

    def _store_future(self, key, future: Future) -> None:
        with self._cache_lock:
            self._outstanding.discard(future)
        if not future.cancelled() and future.exception() is None:
            self._cache_put(key, future.result())
