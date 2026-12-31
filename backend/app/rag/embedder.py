"""Turn text into vectors. Wrapped in a small class so tests can swap in a fake."""


class FastEmbedder:
    """Runs a small embedding model on CPU (ONNX). The model is downloaded on first use (~130 MB)."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5"):
        from fastembed import TextEmbedding   # imported here so tests do not need the model
        self.model_name = model_name
        self._model = TextEmbedding(model_name=model_name)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.passage_embed(texts)]

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.query_embed(texts)]
