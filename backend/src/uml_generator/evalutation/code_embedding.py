import logging

import torch
from sentence_transformers import SentenceTransformer, util
from transformers import BitsAndBytesConfig

from uml_generator.domains.models import Experiment
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor


class CodeEmbedding:
    def __init__(self, model_name):
        logger = logging.getLogger(__name__)
        logger.info(f"Loading embedding model (4-bit): {model_name}")

        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.float16,
            bnb_4bit_use_double_quant=True,
        )

        self.model = SentenceTransformer(
            model_name,
            model_kwargs={
                "quantization_config": bnb_config,
                "device_map": "auto",
            },
        )

    def embed(self, text: str):
        return self.model.encode(text, convert_to_tensor=True, show_progress_bar=False)

    def similarity(self, code1: str, code2: str) -> float:
        emb1 = self.embed(code1)
        emb2 = self.embed(code2)
        return float(util.cos_sim(emb1, emb2))

    def compute_embedding_matrix(
            self,
            experiments: list[Experiment],
            references: list[str],
    ) -> list[list[float]]:
        # embed only the diagram, like the other metrics: raw outputs may carry markdown fences,
        # explanations or continued prompt text (e.g. an invented next example) around it
        generated_diagrams = [
            PlantUMLExtractor.extract(experiment.generated_diagram)
            for experiment in experiments
        ]

        reference_embeddings = self.model.encode(
            references,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )

        generated_embeddings = self.model.encode(
            generated_diagrams,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )

        similarity_matrix = reference_embeddings @ generated_embeddings.T
        return similarity_matrix.float().cpu().numpy().tolist()
