from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.rag.retrieve import make_retriever
from app.routers.policy import get_retriever
from tests.fakes import HashingEmbedder


def test_policy_search_endpoint():
    app.dependency_overrides[get_retriever] = lambda: make_retriever(settings.policy_path, HashingEmbedder())
    try:
        with TestClient(app) as client:
            r = client.get("/policy/search", params={"q": "can I cancel an order in transit", "k": 2})
            assert r.status_code == 200
            body = r.json()
            assert len(body["hits"]) == 2 and body["hits"][0]["label"] == "8"
            assert client.get("/policy/search", params={"q": "x"}).status_code == 422   # too short
    finally:
        app.dependency_overrides.clear()
