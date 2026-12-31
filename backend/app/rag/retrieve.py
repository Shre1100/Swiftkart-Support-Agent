"""Find the policy chunks closest to a question."""
from dataclasses import dataclass

from app.rag.chunk import Chunk, load_chunks
from app.rag.index import build_index, make_client


@dataclass(frozen=True)
class Hit:
    label: str
    section_id: str
    clause_id: str
    title: str
    text: str
    score: float          # cosine similarity: 1.0 = identical direction, lower = less related


class Retriever:
    def __init__(self, collection, embedder):
        self.collection, self.embedder = collection, embedder

    def search(self, query: str, k: int = 4, min_score: float | None = None) -> list[Hit]:
        vec = self.embedder.embed_queries([query])[0]
        res = self.collection.query(query_embeddings=[vec], n_results=min(k, self.collection.count()))
        hits = []
        for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
            hits.append(Hit(meta["label"], meta["section_id"], meta["clause_id"], meta["title"], doc,
                            round(1.0 - float(dist), 4)))
        if min_score is not None:
            hits = [h for h in hits if h.score >= min_score]
        return hits


def make_retriever(policy_path, embedder, mode: str = "section", chroma_dir=None) -> Retriever:
    chunks: list[Chunk] = load_chunks(policy_path, mode)
    col = build_index(chunks, embedder, make_client(chroma_dir))
    return Retriever(col, embedder)
