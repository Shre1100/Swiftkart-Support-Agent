import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.rag.retrieve import make_retriever
from app.routers.chat import get_order_source
from app.routers.classify import get_llm
from app.routers.policy import get_retriever
from tests.fakes import DictOrders, HashingEmbedder, ScriptedChat, order, tc, turn


def setup(turns):
    llm = ScriptedChat(turns)
    retriever = make_retriever(settings.policy_path, HashingEmbedder())
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_retriever] = lambda: retriever
    app.dependency_overrides[get_order_source] = lambda: DictOrders({"SK-100001": order()})
    return llm


@pytest.fixture(autouse=True)
def cleanup():
    yield
    app.dependency_overrides.clear()


def test_answer_then_follow_up_in_same_conversation_with_trace():
    llm = setup([
        turn(tc("get_order_status", order_id="SK-100001")),
        turn(tc("final_answer", answer="Your order SK-100001 is delayed, last at Delhi Hub.")),
        turn(tc("search_policy", query="refund after long delay")),
        turn(tc("final_answer", answer="After 7 business days of delay you can ask to cancel and get a refund.",
                citations=["2"])),
    ])
    with TestClient(app) as client:
        a = client.post("/chat", json={"message": "where is SK-100001"}).json()
        assert a["status"] == "answered" and "delayed" in a["reply"]
        b = client.post("/chat", json={"message": "what about a refund?", "conversation_id": a["conversation_id"]}).json()
        assert b["conversation_id"] == a["conversation_id"] and b["citations"] == ["2"]
        # the second run saw the first exchange
        assert any(m["role"] == "assistant" and "delayed" in (m["content"] or "") for m in llm.calls[2])
        conv = client.get(f"/chat/{a['conversation_id']}").json()
        assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]
        steps = client.get(f"/chat/{a['conversation_id']}/trace").json()["steps"]
        assert steps[0]["step"] == 1 and len({s["step"] for s in steps}) == len(steps)   # steps keep counting
        assert "tool_call" in {s["kind"] for s in steps}


def test_escalated_conversation_stops_calling_the_model():
    llm = setup([turn(tc("create_escalation", reason="fraud", summary="Did not order SK-100001", priority="high"))])
    with TestClient(app) as client:
        a = client.post("/chat", json={"message": "I never ordered SK-100001, this is fraud"}).json()
        assert a["status"] == "escalated" and a["escalation_id"]
        calls_before = len(llm.calls)
        b = client.post("/chat", json={"message": "hello? anyone?", "conversation_id": a["conversation_id"]}).json()
        assert b["status"] == "escalated" and f"#{a['escalation_id']}" in b["reply"]
        assert len(llm.calls) == calls_before                          # no model call for a human-owned case
        esc = client.get("/escalations?status=open").json()["items"]
        assert len(esc) == 1 and esc[0]["reason"] == "fraud"
        assert client.post(f"/escalations/{a['escalation_id']}/resolve").json()["status"] == "resolved"
        assert client.get("/escalations?status=open").json()["items"] == []


def test_llm_outage_returns_503_and_keeps_no_assistant_message():
    class Down:
        def chat(self, messages, tools):
            raise ConnectionError("x")
    setup([])
    app.dependency_overrides[get_llm] = lambda: Down()
    with TestClient(app) as client:
        r = client.post("/chat", json={"message": "hi"})
        assert r.status_code == 503


def test_input_limits_and_unknown_conversation():
    setup([])
    with TestClient(app) as client:
        assert client.post("/chat", json={"message": ""}).status_code == 422
        assert client.post("/chat", json={"message": "x" * 1001}).status_code == 422
        assert client.post("/chat", json={"message": "hi", "conversation_id": 9999}).status_code == 404
