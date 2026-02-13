import logging
from typing import List

import torch
from sentence_transformers import SentenceTransformer, util
from transformers import BitsAndBytesConfig

from uml_generator.core.data_loader import Experiment


class CodeEmbedding:
    def __init__(self, model_name="sentence-transformers/all-MiniLM-L6-v2"):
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
        
    def computer_text_diagram_embedding(self, group: List[Experiment]):
        ref_descriptions = [exp.reference_description for exp in group]
        gen_diagrams = [exp.generated_diagram for exp in group]
    
        E_ref = self.model.encode(
            ref_descriptions,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
    
        E_gen = self.model.encode(
            gen_diagrams,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        
        return torch.sum(E_ref * E_gen, dim=1).cpu().numpy()
    

    def compute_embedding_matrix(self, group: List[Experiment]):
        ref_diagrams = [exp.reference_diagram for exp in group]
        gen_diagrams = [exp.generated_diagram for exp in group]

        # Encode in batches on GPU
        E_ref = self.model.encode(
            ref_diagrams,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        E_gen = self.model.encode(
            gen_diagrams,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )

        # Since embeddings are normalized, cosine sim = dot product
        S = E_ref @ E_gen.T  # shape [n, n]

        return S.float().cpu().numpy()
