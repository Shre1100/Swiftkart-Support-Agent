from fastapi import APIRouter, Depends, Query

from app.config import settings
from app.rag.embedder import FastEmbedder
from app.rag.retrieve import Retriever, make_retriever

router = APIRouter(prefix="/policy", tags=["policy"])

_retriever: Retriever | None = None


def get_retriever() -> Retriever:
    """Built on first use (loading the embedding model takes a few seconds), then reused."""
    global _retriever
    if _retriever is None:
        _retriever = make_retriever(settings.policy_path, FastEmbedder(settings.embedding_model),
                                    mode="section", chroma_dir=settings.chroma_dir)
    return _retriever


@router.get("/search")
def search(q: str = Query(min_length=2), k: int = Query(4, ge=1, le=10), r: Retriever = Depends(get_retriever)):
    """Debug endpoint: which policy sections match this text, and how strongly?"""
    return {"query": q, "hits": [{"label": h.label, "title": h.title, "score": h.score, "text": h.text}
                                 for h in r.search(q, k)]}
