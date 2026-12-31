import pytest
from sqlalchemy import select

from app.agent.loop import run_agent
from app.agent.tools import ToolBox
from app.config import settings
from app.db import SessionLocal
from app.models import Escalation
from app.rag.retrieve import make_retriever
from tests.fakes import DictOrders, HashingEmbedder, ScriptedChat, order, tc, turn


@pytest.fixture
def parts():
    db = SessionLocal()
    retriever = make_retriever(settings.policy_path, HashingEmbedder())
    orders = DictOrders({"SK-100001": order(), "SK-100009": order("SK-100009", "delivered", 8999)},
                        down={"SK-100003"})
    yield db, retriever, orders
    db.close()


def go(parts, llm, text, history=None):
    db, retriever, orders = parts
    return run_agent(llm, ToolBox(db, retriever, orders, None), history or [], text)


def test_policy_question_search_then_answer(parts):
    llm = ScriptedChat([
        turn(tc("search_policy", query="refund time prepaid")),
        turn(tc("final_answer", answer="Prepaid refunds take 5-7 business days.", citations=["5"])),
    ])
    r = go(parts, llm, "How long do refunds take for prepaid orders?")
    assert r.status == "answered" and r.citations == ["5"] and r.llm_calls == 2
    assert [s["kind"] for s in r.steps] == ["llm", "tool_call", "tool_result", "llm", "tool_call", "tool_result", "final"]


def test_order_question_uses_order_tool_and_parallel_calls(parts):
    llm = ScriptedChat([
        turn(tc("get_order_status", "a", order_id="SK-100001"), tc("search_policy", "b", query="delayed shipment")),
        turn(tc("final_answer", answer="Your order is delayed; last scan Delhi Hub.", citations=["2"])),
    ])
    r = go(parts, llm, "where is my order sk 100001?")
    assert r.status == "answered" and r.llm_calls == 2
    tool_msgs = [m for m in llm.calls[1] if m["role"] == "tool"]
    assert len(tool_msgs) == 2 and "Delhi Hub" in tool_msgs[0]["content"]      # results were fed back


def test_model_cannot_invent_an_order_id(parts):
    llm = ScriptedChat([
        turn(tc("get_order_status", order_id="SK-999999")),                       # customer never gave it
        turn(tc("final_answer", answer="Could you share your order ID?", needs_customer_input=True)),
    ])
    r = go(parts, llm, "where is my parcel?")
    assert r.status == "needs_info" and parts[2].calls == []


def test_escalation_ends_the_turn_and_is_saved(parts):
    llm = ScriptedChat([turn(tc("create_escalation", reason="legal threat",
                                summary="Threatens consumer court over SK-100001", priority="high"))])
    r = go(parts, llm, "I will go to consumer court about SK-100001")
    assert r.status == "escalated" and r.escalation_id and f"#{r.escalation_id}" in r.reply and r.llm_calls == 1
    with SessionLocal() as db:
        assert db.execute(select(Escalation)).scalars().one().reason == "legal threat"


def test_plain_text_is_pushed_back_to_use_a_tool(parts):
    llm = ScriptedChat([
        turn(content="Sure, happy to help!"),
        turn(tc("final_answer", answer="What is your order ID?", needs_customer_input=True)),
    ])
    r = go(parts, llm, "hello")
    assert r.status == "needs_info" and "plain_text_reply" in r.flags
    assert "Reply only by calling a tool" in llm.calls[1][-1]["content"]


def test_bad_arguments_are_returned_to_the_model_to_fix(parts):
    llm = ScriptedChat([
        turn({"id": "c1", "name": "search_policy", "arguments": "{broken json"}),
        turn(tc("search_policy", query="cancel order")),
        turn(tc("final_answer", answer="You can cancel before dispatch.", citations=["8"])),
    ])
    r = go(parts, llm, "can I cancel?")
    assert r.status == "answered" and r.llm_calls == 3


def test_loop_limit_escalates_instead_of_hanging(parts):
    llm = ScriptedChat([turn(tc("search_policy", query="refund")) for _ in range(4)])
    r = go(parts, llm, "refund?")
    assert r.status == "escalated" and "loop_limit" in r.flags and r.llm_calls == 4


def test_order_system_down_hands_over_without_guessing(parts):
    llm = ScriptedChat([turn(tc("get_order_status", order_id="SK-100003"))])
    r = go(parts, llm, "where is SK-100003")
    assert r.status == "escalated" and "order_system_down" in r.flags and r.llm_calls == 1
    with SessionLoc() as db:
        assert "order system" in db.execute(select(Escalation)).scalars().one().reason


SessionLoc = SessionLocal


def test_llm_outage_is_an_error_not_a_fake_answer(parts):
    class Down:
        def chat(self, messages, tools):
            raise ConnectionError("x")
    r = go(parts, Down(), "hi")
    assert r.status == "error" and r.api_error and "llm_unavailable" in r.flags


def test_order_id_from_earlier_message_is_allowed(parts):
    llm = ScriptedChat([
        turn(tc("get_order_status", order_id="SK-100001")),
        turn(tc("final_answer", answer="It is delayed.")),
    ])
    history = [{"role": "user", "content": "my order is SK-100001"},
               {"role": "assistant", "content": "What would you like to know?"}]
    r = go(parts, llm, "where is it?", history)
    assert r.status == "answered" and parts[2].calls == ["SK-100001"]
