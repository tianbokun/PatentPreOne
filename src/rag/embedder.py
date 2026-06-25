from typing import Optional


class Embedder:
    _instance: Optional["Embedder"] = None
    _model = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def _get_model(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer("BAAI/bge-base-zh-v1.5")
            except ImportError:
                self._model = None
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        model = self._get_model()
        if model is None:
            return [[0.0] * 768 for _ in texts]
        embeddings = model.encode(texts, normalize_embeddings=True)
        return embeddings.tolist()
