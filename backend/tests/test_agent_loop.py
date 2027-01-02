import pytest
from sqlalchemy import select

from app.agent.loop import parse_answer, run_agent
from app.agent.tools import RunContext, ToolBox
from app.config import settings
from app.db import SessionLocal
from app.models import Escalation
from app.rag.retrieve import make_retriever
from tests.fakes import DONE, DictOrders, HashingEmbedder, ScriptedAgentLLM, answer_json, order, tc, turn


class BadRequest(Exception):
    """Looks like groq.BadRequestError: HTTP 400 with a message."""
    status_code = 400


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


def test_policy_question_gather_then_answer(parts):
    llm = ScriptedAgentLLM([turn(tc("search_policy", query="refund time prepaid")), DONE],
                           [answer_json("Prepaid refunds take 5-7 business days.", citations=["5"])])
    r = go(parts, llm, "How long do refunds take for prepaid orders?")
    assert r.status == "answered" and r.citations == ["5"] and r.llm_calls == 3
    assert [s["kind"] for s in r.steps] == ["llm", "tool_call", "tool_result", "llm", "answer", "final"]
    assert "[5]" in llm.answer_calls[0][-1]["content"]           # the evidence reached the answer step


def test_empty_reply_after_tools_is_normal_not_an_error(parts):
    """What gpt-oss really does: after the tool results it writes nothing."""
    llm = ScriptedAgentLLM([turn(tc("get_order_status", order_id="SK-100001")), DONE],
                           [answer_json("Your order is delayed; last scan at Delhi Hub.")])
    r = go(parts, llm, "where is my order sk 100001?? very late")
    assert r.status == "answered" and not r.flags
    assert "Delhi Hub" in llm.answer_calls[0][-1]["content"]      # real order data, not invented
    assert f"TODAY: {settings.simulated_today}" in llm.answer_calls[0][-1]["content"]


def test_parallel_tool_calls(parts):
    llm = ScriptedAgentLLM([turn(tc("get_order_status", "a", order_id="SK-100001"),
                                 tc("search_policy", "b", query="delayed shipment")), DONE],
                           [answer_json("It is delayed.", citations=["2"])])
    r = go(parts, llm, "where is SK-100001")
    assert r.status == "answered" and r.llm_calls == 3
    assert len([m for m in llm.calls[1] if m["role"] == "tool"]) == 2


def test_model_cannot_invent_an_order_id(parts):
    llm = ScriptedAgentLLM([turn(tc("get_order_status", order_id="SK-999999")), DONE],
                           [answer_json("Could you share your order ID?", needs_input=True)])
    r = go(parts, llm, "where is my parcel?")
    assert r.status == "needs_info" and parts[2].calls == []


def test_no_order_id_given_needs_info_without_tools(parts):
    llm = ScriptedAgentLLM([DONE], [answer_json("Kripya apna order ID share karein.", needs_input=True)])
    r = go(parts, llm, "mera parcel nahi aaya")
    assert r.status == "needs_info" and r.llm_calls == 2


def test_escalation_tool_ends_the_turn_and_is_saved(parts):
    """A case the rules do not cover: the MODEL decides to hand over."""
    llm = ScriptedAgentLLM([turn(tc("create_escalation", reason="wrong item",
                                    summary="Customer received a wrong item and wants a manager", priority="medium"))])
    r = go(parts, llm, "I got a wrong item in SK-100001, I want to talk to a manager")
    assert r.status == "escalated" and f"#{r.escalation_id}" in r.reply and r.llm_calls == 1
    with SessionLocal() as db:
        assert db.execute(select(Escalation)).scalars().one().reason == "wrong item"


def test_evidence_that_does_not_answer_goes_to_a_human(parts):
    llm = ScriptedAgentLLM([turn(tc("search_policy", query="ship to dubai")), DONE],
                           [answer_json("That is not covered.", covered=False)])
    r = go(parts, llm, "Do you ship to Dubai?")
    assert r.status == "escalated" and "not_covered" in r.flags
    with SessionLocal() as db:
        assert "not answerable" in db.execute(select(Escalation)).scalars().one().reason


def test_made_up_citation_is_repaired_once(parts):
    llm = ScriptedAgentLLM([turn(tc("search_policy", query="refund prepaid")), DONE],
                           [answer_json("5-7 days.", citations=["99"]), answer_json("5-7 days.", citations=["5"])])
    r = go(parts, llm, "refund time?")
    assert r.status == "answered" and "answer_repaired" in r.flags and r.llm_calls == 4
    assert "not in the evidence" in llm.answer_calls[1][-1]["content"]


def test_two_invalid_answers_escalate(parts):
    llm = ScriptedAgentLLM([DONE], ["not json", answer_json("Trust me.", citations=[])])
    r = go(parts, llm, "anything")
    assert r.status == "escalated" and "answer_invalid" in r.flags


def test_order_system_down_hands_over_without_guessing(parts):
    llm = ScriptedAgentLLM([turn(tc("get_order_status", order_id="SK-100003"))])
    r = go(parts, llm, "where is SK-100003")
    assert r.status == "escalated" and "order_system_down" in r.flags and r.llm_calls == 1


def test_tool_budget_used_still_answers_from_evidence(parts):
    llm = ScriptedAgentLLM([turn(tc("search_policy", query="refund")) for _ in range(3)],
                           [answer_json("5-7 days.", citations=["5"])])
    r = go(parts, llm, "refund?")
    assert r.status == "answered" and "tool_budget_used" in r.flags and r.llm_calls == 4


def test_malformed_tool_call_is_recovered(parts):
    llm = ScriptedAgentLLM([turn(tc("get_order_status", order_id="SK-100001")),
                            BadRequest("Error code: 400 - {'error': {'code': 'tool_use_failed'}}"), DONE],
                           [answer_json("It is delayed.")])
    r = go(parts, llm, "where is SK-100001")
    assert r.status == "answered" and "tool_use_failed" in r.flags
    assert "malformed" in llm.calls[2][-1]["content"]


def test_other_400_errors_stay_errors_and_keep_the_message(parts):
    r = go(parts, ScriptedAgentLLM([BadRequest("model does not support tools")]), "hi")
    assert r.status == "error" and r.api_error and r.steps[-1]["payload"]["message"] == "model does not support tools"


def test_outage_in_the_answer_step_is_an_error_not_a_fake_answer(parts):
    llm = ScriptedAgentLLM([DONE], [ConnectionError("down")])
    r = go(parts, llm, "hello")
    assert r.status == "error" and r.api_error


def test_order_id_from_earlier_message_is_allowed(parts):
    llm = ScriptedAgentLLM([turn(tc("get_order_status", order_id="SK-100001")), DONE],
                           [answer_json("It is delayed.")])
    history = [{"role": "user", "content": "my order is SK-100001"},
               {"role": "assistant", "content": "What would you like to know?"}]
    r = go(parts, llm, "where is it?", history)
    assert r.status == "answered" and parts[2].calls == ["SK-100001"]


# ---------- the answer checks on their own ----------
def ctx_with(labels=(), order_ok=False):
    c = RunContext()
    c.retrieved_labels.update(labels)
    c.order_lookup_ok = order_ok
    return c


def test_parse_answer_rules():
    assert parse_answer(answer_json("ok", citations=["Section 5"]), ctx_with(["5"])).citations == ["5"]
    assert parse_answer(answer_json("order status"), ctx_with(order_ok=True)).covered
    assert parse_answer(answer_json("ask", needs_input=True), ctx_with()).needs_customer_input
    for bad, ctx in [(answer_json("x", citations=["9"]), ctx_with(["5"])),     # unknown label
                     (answer_json("x"), ctx_with()),                           # not grounded
                     ("no json", ctx_with()), (answer_json(""), ctx_with(["5"], True))]:
        with pytest.raises(ValueError):
            parse_answer(bad, ctx)



# =========================== Phase 6: rules that run in code ===========================
def test_legal_threat_escalates_before_any_model_call(parts):
    llm = ScriptedAgentLLM()                      # no turns queued: any model call would raise
    r = go(parts, llm, "Third time writing. If SK-100001 is not delivered I will go to consumer court.")
    assert r.status == "escalated" and r.llm_calls == 0 and "rule:legal_threat" in r.flags
    with SessionLocal() as db:
        e = db.execute(select(Escalation)).scalars().one()
        assert e.reason == "legal_threat" and e.priority == "high"
        assert "get_order_status(SK-100001) -> delayed" in e.summary      # the human gets the order status too


def test_rule_escalation_still_works_when_the_order_system_is_down(parts):
    r = go(parts, ScriptedAgentLLM(), "my lawyer will contact you about SK-100003")
    assert r.status == "escalated" and r.llm_calls == 0


def test_abusive_message_escalates_without_calling_the_model(parts):
    r = go(parts, ScriptedAgentLLM(), "you idiots, where is my parcel")
    assert r.status == "escalated" and "rule:abusive_language" in r.flags and r.llm_calls == 0


def test_refund_over_limit_is_caught_even_if_the_model_never_looks_up_the_order(parts):
    llm = ScriptedAgentLLM([DONE])                # the model does nothing useful
    r = go(parts, llm, "refund status of SK-100009 please")        # that order is Rs. 8,999
    assert r.status == "escalated" and "rule:refund_over_limit" in r.flags
    assert parts[2].calls == ["SK-100009"]        # the CODE fetched the order it needed
    assert r.llm_calls == 1                       # and no answer-step call was wasted


def test_refund_under_limit_is_answered_normally(parts):
    llm = ScriptedAgentLLM([turn(tc("get_order_status", order_id="SK-100001")), DONE],
                           [answer_json("Your order SK-100001 is delayed; last scan at Delhi Hub.")])
    r = go(parts, llm, "refund status of SK-100001 please")         # Rs. 1,299: the system may handle it
    assert r.status == "answered" and not any(f.startswith("rule:") for f in r.flags)


def test_late_damage_escalates_from_the_message_alone(parts):
    r = go(parts, ScriptedAgentLLM([DONE]), "I received SK-100009 last week, opened it today and it is broken")
    assert r.status == "escalated" and "rule:late_damage_report" in r.flags


def test_repeat_contact_escalates(parts):
    from app.models import Conversation, Message
    db = parts[0]
    conv = Conversation()
    db.add(conv)
    db.flush()
    db.add(Message(conversation_id=conv.id, role="user", content="where is sk 100001?"))
    db.commit()
    llm = ScriptedAgentLLM([turn(tc("get_order_status", order_id="SK-100001")), DONE])
    r = go(parts, llm, "still no update on SK-100001")
    assert r.status == "escalated" and "rule:repeat_contact" in r.flags


def test_hinglish_is_passed_to_the_answer_step(parts):
    llm = ScriptedAgentLLM([DONE], [answer_json("Kripya apna order ID share karein.", needs_input=True)])
    go(parts, llm, "mera parcel abhi tak nahi aaya")
    assert "CUSTOMER LANGUAGE: hinglish" in llm.answer_calls[0][-1]["content"]


def test_reply_with_an_invented_promise_is_repaired(parts):
    llm = ScriptedAgentLLM([turn(tc("get_order_status", order_id="SK-100001")), DONE],
                           [answer_json("Your order is delayed. We are working to get it to you soon."),
                            answer_json("Your order is delayed; its last scan was at Delhi Hub.")])
    r = go(parts, llm, "where is SK-100001")
    assert r.status == "answered" and "answer_repaired" in r.flags and "soon" not in r.reply
    assert "commitments that are not in the evidence" in llm.answer_calls[1][-1]["content"]


def test_reply_with_an_invented_number_is_repaired(parts):
    llm = ScriptedAgentLLM([turn(tc("search_policy", query="refund prepaid")), DONE],
                           [answer_json("Refunds take 30 business days.", citations=["5"]),
                            answer_json("Refunds take 5-7 business days.", citations=["5"])])
    r = go(parts, llm, "how long do refunds take?")
    assert r.status == "answered" and "5-7" in r.reply
    assert "numbers or dates that are not in the evidence" in llm.answer_calls[1][-1]["content"]
