"""Store policy chunks and their embeddings in Chroma (a vector database)."""
import chromadb

from app.rag.chunk import Chunk

COLLECTION = "policy_chunks"


def make_client(path=None):
    """path=None -> in-memory (tests). A folder path -> saved on disk."""
    return chromadb.EphemeralClient() if path is None else chromadb.PersistentClient(path=str(path))


def build_index(chunks: list[Chunk], embedder, client=None):
    """Drop and recreate the collection, so running it twice never creates duplicates."""
    client = client or make_client()
    try:
        client.delete_collection(COLLECTION)
    except Exception:  # noqa: BLE001  (collection did not exist yet)
        pass
    col = client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
    col.add(
        ids=[f"chunk-{c.label}" for c in chunks],
        documents=[c.text for c in chunks],
        embeddings=embedder.embed_passages([c.text for c in chunks]),
        metadatas=[{"label": c.label, "section_id": c.section_id, "clause_id": c.clause_id,
                    "title": c.title} for c in chunks],
    )
    return col
