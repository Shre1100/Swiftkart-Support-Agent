import json

from app.ingest.classify import build_messages, classify_ticket, parse_output
from tests.fakes import ScriptedLLM, good


def test_valid_json_is_parsed_first_try():
    r = classify_ticket(ScriptedLLM([good("lost_parcel")]), "my parcel is lost")
    assert r.classification.category == "lost_parcel" and r.attempts == 1 and not r.fallback


def test_code_fences_and_extra_text_are_tolerated():
    raw = "Sure!\n```json\n" + good("refund_status") + "\n```"
    assert parse_output(raw).category == "refund_status"


def test_invalid_json_then_valid_uses_one_repair_attempt():
    llm = ScriptedLLM(["not json at all", good("cancellation")])
    r = classify_ticket(llm, "cancel it")
    assert r.classification.category == "cancellation" and r.attempts == 2 and not r.fallback
    repair = llm.calls[1]
    assert repair[-2]["role"] == "assistant" and "invalid" in repair[-1]["content"]


def test_unknown_category_is_rejected_and_repaired():
    llm = ScriptedLLM([good("shipping_question"), good("other", needs_human=True)])
    r = classify_ticket(llm, "do you ship abroad?")
    assert r.classification.category == "other" and r.attempts == 2


def test_confidence_out_of_range_is_rejected():
    llm = ScriptedLLM([good(confidence=1.7), good(confidence=0.8)])
    r = classify_ticket(llm, "where is it")
    assert r.classification.confidence == 0.8 and r.attempts == 2


def test_missing_key_is_rejected():
    bad = json.dumps({"category": "other"})
    r = classify_ticket(ScriptedLLM([bad, good()]), "hello there")
    assert r.attempts == 2 and not r.fallback


def test_two_bad_replies_trigger_safe_fallback():
    r = classify_ticket(ScriptedLLM(["nope", "still nope"]), "anything")
    c = r.classification
    assert r.fallback and r.attempts == 2
    assert c.category == "other" and c.needs_human is True and c.confidence == 0.0
    assert c.reason.startswith("fallback")


def test_api_failure_triggers_fallback_not_a_crash():
    class Boom:
        def complete(self, messages):
            raise ConnectionError("down")
    r = classify_ticket(Boom(), "anything")
    assert r.fallback and r.classification.needs_human
    assert r.api_error is True


def test_long_text_is_truncated_in_prompt():
    msgs = build_messages("x" * 10_000)
    assert len(msgs[1]["content"]) < 2200
