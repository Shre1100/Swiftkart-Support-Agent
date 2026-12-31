import json

import pytest
from sqlalchemy import select

from app.agent.tools import ToolBox
from app.config import settings
from app.db import SessionLocal
from app.models import Escalation
from app.rag.retrieve import make_retriever
from tests.fakes import DictOrders, HashingEmbedder, order


@pytest.fixture
def box():
    db = SessionLocal()
    retriever = make_retriever(settings.policy_path, HashingEmbedder())
    orders = DictOrders({"SK-100001": order()}, down={"SK-100003"})
    tb = ToolBox(db, retriever, orders, conversation_id=None)
    tb.ctx.register_user_text("where is sk 100001 ? also SK-100003")
    yield tb
    db.close()


def run(box, name, **args):
    return box.execute(name, json.dumps(args))


def test_unknown_tool_and_bad_arguments(box):
    assert not box.execute("delete_everything", "{}").ok
    assert not box.execute("get_order_status", "not json").ok
    assert not run(box, "get_order_status").ok                 # missing order_id
    assert not run(box, "create_escalation", reason="x", summary="y", priority="urgent").ok


def test_search_policy_remembers_labels(box):
    r = run(box, "search_policy", query="refund timeline for prepaid orders")
    assert r.ok and r.data["results"] and box.ctx.retrieved_labels


def test_order_lookup_normalises_messy_ids_and_returns_data(box):
    r = run(box, "get_order_status", order_id="sk 100001")
    assert r.ok and r.data["found"] and r.data["order"]["status"] == "delayed"
    assert box.ctx.order_lookup_ok and box.orders.calls == ["SK-100001"]


def test_invalid_format_never_reaches_the_order_system(box):
    r = run(box, "get_order_status", order_id="SK-1234")
    assert not r.ok and box.orders.calls == []


def test_invented_order_id_is_blocked(box):
    r = run(box, "get_order_status", order_id="SK-555555")     # customer never wrote this
    assert not r.ok and "not given by the customer" in r.data["error"] and box.orders.calls == []


def test_order_not_found(box):
    box.ctx.known_order_ids.add("SK-100002")
    r = run(box, "get_order_status", order_id="SK-100002")
    assert r.ok and r.data == {"found": False, "order_id": "SK-100002"} and not box.ctx.order_lookup_ok


def test_order_system_down_is_flagged(box):
    r = run(box, "get_order_status", order_id="SK-100003")
    assert not r.ok and r.kind == "order_system_down"


def test_escalation_is_saved_with_what_the_agent_did(box):
    run(box, "get_order_status", order_id="SK-100001")
    r = run(box, "create_escalation", reason="legal threat", summary="Customer threatens court", priority="high")
    assert r.terminal == "escalated"
    with SessionLocal() as db:
        e = db.execute(select(Escalation)).scalars().one()
        assert e.priority == "high" and "Customer threatens court" in e.summary
        assert "get_order_status(SK-100001)" in e.summary        # hand-over includes what was tried


def test_final_answer_rejects_made_up_citations(box):
    r = run(box, "final_answer", answer="Refunds take 5 days.", citations=["99"])
    assert not r.ok and "never returned" in r.data["error"]


def test_final_answer_must_be_grounded(box):
    assert not run(box, "final_answer", answer="Trust me, it is fine.").ok
    assert run(box, "final_answer", answer="What is your order ID?", needs_customer_input=True).terminal == "final"


def test_final_answer_with_real_citation(box):
    labels = [x["label"] for x in run(box, "search_policy", query="refund prepaid").data["results"]]
    r = run(box, "final_answer", answer="Refunds take 5-7 days.", citations=[f"Section {labels[0]}"])
    assert r.terminal == "final" and r.payload["citations"] == [labels[0]]


def test_final_answer_grounded_by_order_lookup_alone(box):
    run(box, "get_order_status", order_id="SK-100001")
    assert run(box, "final_answer", answer="Your order is delayed.").terminal == "final"
