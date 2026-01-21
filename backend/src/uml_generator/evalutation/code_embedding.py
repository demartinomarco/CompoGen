import logging

from sentence_transformers import SentenceTransformer, util


class CodeEmbedding:
    def __init__(self, model_name="sentence-transformers/all-MiniLM-L6-v2"):
        logger = logging.getLogger(__name__)
        logger.info(f"Loading embedding model: {model_name}")
        self.model = SentenceTransformer(model_name)

    def embed(self, text: str):
        return self.model.encode(text, convert_to_tensor=True, show_progress_bar=False)

    def similarity(self, code1: str, code2: str) -> float:
        emb1 = self.embed(code1)
        emb2 = self.embed(code2)
        return float(util.cos_sim(emb1, emb2))
