from fastapi.testclient import TestClient

from app.main import app
from app.routers.classify import get_llm
from tests.fakes import KeywordLLM

CSV = ("ticket_id,received_at,customer_name,channel,message\n"
       "A1,2026-11-20 10:00,Aarav,email,Where is SK-100001? late\n"
       "A2,2026-11-20 11:00,Neha,email,I want a refund for SK-100002\n")


def test_classify_endpoint_and_status():
    app.dependency_overrides[get_llm] = lambda: KeywordLLM()
    try:
        with TestClient(app) as client:
            assert client.post("/ingest", files={"file": ("t.csv", CSV, "text/csv")}).status_code == 200
            before = client.get("/classify/status").json()["by_category"]
            assert before.get("unclassified", 0) >= 2
            out = client.post("/classify").json()
            assert out["classified"] >= 2 and "refund_status" in out["by_category"]
            assert "unclassified" not in client.get("/classify/status").json()["by_category"]
    finally:
        app.dependency_overrides.clear()


def test_classify_without_api_key_gives_clear_error(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "groq_api_key", "")
    import app.routers.classify as mod
    monkeypatch.setattr(mod, "_llm", None)
    with TestClient(app) as client:
        assert client.post("/classify").status_code == 503
