"""Fakes shared by the M3 tests (no endpoint, no model weights)."""
from __future__ import annotations

import hashlib
import re

import numpy as np
import torch

from uml_generator.domains.evaluation_payloads import LLMBinaryResult
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor

DIM = 64


def _vector(text: str) -> np.ndarray:
    """Bag-of-words hashing vector: texts sharing words are similar."""
    v = np.zeros(DIM, dtype=np.float32)
    for word in re.findall(r"[A-Za-z]+", text.lower()):
        v[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1.0
    if not v.any():
        v[0] = 1.0
    return v


class FakeEmbedder:
    """Implements the `TextEmbedder` interface used by the metrics."""

    backend_id = "llamacpp-gguf"
    cache_key = "fake|fake-embed"

    def __init__(self) -> None:
        self.calls = 0

    def encode(self, sentences, *, convert_to_tensor=False, show_progress_bar=False, normalize_embeddings=False):
        self.calls += 1
        single = isinstance(sentences, str)
        vectors = np.vstack([_vector(s) for s in ([sentences] if single else sentences)])
        if normalize_embeddings:
            vectors = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
        result = vectors[0] if single else vectors
        return torch.from_numpy(np.ascontiguousarray(result)) if convert_to_tensor else result

    def embed(self, text):
        return self.encode(text)

    def similarity(self, a, b):
        v = self.encode([a, b], normalize_embeddings=True)
        return float(v[0] @ v[1])

    def compute_embedding_matrix(self, experiments, references):
        generated = [PlantUMLExtractor.extract(e.generated_diagram) for e in experiments]
        r = self.encode(references, normalize_embeddings=True)
        g = self.encode(generated, normalize_embeddings=True)
        return (r @ g.T).astype(np.float32).tolist()


class FakeJudge:
    """Accepts a candidate iff it shares most words with the reference (extrinsic) or the spec (intrinsic)."""

    def __init__(self, model: str = "fake-judge", answer: str | None = None) -> None:
        self.model = model
        self.answer = answer
        self.calls = 0

    def judge(self, specification, candidate, eval_type, reference=None):
        self.calls += 1
        if self.answer is not None:
            raw = self.answer
        else:
            other = reference if eval_type == "extrinsic" else specification
            a, b = _vector(candidate), _vector(other)
            raw = "True" if float(a @ b / np.linalg.norm(a) / np.linalg.norm(b)) > 0.5 else "False"
        from uml_generator.inference.llm_evaluator import LLMEvaluator

        return LLMBinaryResult(eval_type=eval_type, reference_id=None, decision=LLMEvaluator._parse_bool(raw),
                               raw_response=raw, prompt="")


class FakeGraphSimilarity:
    """Stands in for the (slow) matching: score from the node-name overlap of the two graphs."""

    def __init__(self) -> None:
        self.calls = 0

    def compute_similarity_pair(self, first_graph, second_graph, mask_soft) -> float:
        self.calls += 1
        a, b = set(first_graph.node_names), set(second_graph.node_names)
        return len(a & b) / max(1, len(a | b))


DIAGRAM = """@startuml
[Order Service] -- Order_API_I
[Payment Service] -- Payment_API_I
[Order Service] --( Payment_API_I
[Web Frontend] --( Order_API_I
@enduml"""

BROKEN = "@startuml\n[Order Service] -> Order_API_I\n@enduml"
