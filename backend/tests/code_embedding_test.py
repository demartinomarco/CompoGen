"""Embedding similarity must embed the extracted diagram, not the raw model output."""

from __future__ import annotations

import unittest
from datetime import datetime

import torch

from uml_generator.domains.models import Experiment, ModelConfig, ModelHost, PromptFormat, TaskType
from uml_generator.evalutation.code_embedding import CodeEmbedding

DIAGRAM = "@startuml\n[Web App] -- Login_I\n@enduml"


class RecordingModel:
    """Stands in for the SentenceTransformer: records the texts it is asked to embed."""

    def __init__(self):
        self.encoded: list[list[str]] = []

    def encode(self, texts, **kwargs):
        self.encoded.append(list(texts))
        return torch.ones(len(texts), 3) / 3 ** 0.5


def experiment(output: str) -> Experiment:
    config = ModelConfig(task_type=TaskType.GENERATION, prompt_format=PromptFormat.TEXT, model_host=ModelHost.LLAMACPP,
                         model="m", few_shot_k=0, grammar_prompting=False, dataset_item="x", seed=21)
    return Experiment(run_id="r", group_id="g", generated_diagram=output, date=datetime.now(), model_config=config)


class TestEmbeddingInput(unittest.TestCase):
    def test_generated_output_is_reduced_to_the_diagram(self):
        embedder = CodeEmbedding.__new__(CodeEmbedding)  # skip loading a real model
        embedder.model = RecordingModel()
        outputs = [
            f"```plantuml\n{DIAGRAM}\n```\nThe Web App provides Login_I.",
            f"{DIAGRAM}\n```\n\n## System ID 4\nA second, invented system...",
        ]

        matrix = embedder.compute_embedding_matrix([experiment(o) for o in outputs], references=[DIAGRAM])

        references, generated = embedder.model.encoded
        self.assertEqual(references, [DIAGRAM])
        self.assertEqual(generated, [DIAGRAM, DIAGRAM])
        self.assertEqual(len(matrix), 1)
        self.assertEqual(len(matrix[0]), 2)


if __name__ == "__main__":
    unittest.main()
