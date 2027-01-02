from datetime import datetime, timedelta

import pytest

from app.agent.rules import (check_message_rules, check_order_rules, check_reply, detect_intents,
                             repeat_contacts)
from app.db import SessionLocal
from app.models import Conversation, Message
from tests.fakes import order


def rules_of(text):
    return {h.rule for h in check_message_rules(text)}


@pytest.mark.parametrize("text,expected", [
    ("I will take this to consumer court", "legal_threat"),
    ("my lawyer will write to you", "legal_threat"),
    ("I will call the police", "legal_threat"),
    ("police complaint kar dunga", "legal_threat"),
    ("vakil se baat karunga", "legal_threat"),
    ("going to court over this", "legal_threat"),
    ("the box fell on my foot", "injury"),
    ("my son got hurt by the falling parcel", "injury"),
    ("we went to the hospital", "injury"),
    ("I never ordered this, it is fraud", "fraud"),
    ("I did not place order SK-100001", "fraud"),
    ("someone used my name to order", "fraud"),
    ("YOUR SERVICE IS GARBAGE, you idiots", "abusive_language"),
    ("this is pathetic and worthless", "abusive_language"),
    ("bakwas service hai", "abusive_language"),
])
def test_word_rules_fire(text, expected):
    assert expected in rules_of(text)


@pytest.mark.parametrize("text", [
    "where is my order SK-100001", "I want to cancel", "it hurt my feelings a little",
    "deliver to the court road address", "deliver to City Hospital gate", "near the police station gate",
    "I am such an idiot, I typed the wrong address", "can I change my address?", "ok thanks",
    "how long do refunds take", "the parcel is damaged",
])
def test_word_rules_stay_quiet_on_normal_messages(text):
    assert rules_of(text) == set()


def test_intents():
    assert detect_intents("refund status please") == {"refund"}
    assert "damage" in detect_intents("the item is broken") and "damage" in detect_intents("mera saaman toota hai")
    assert "charge" in detect_intents("he took Rs 1499 from me") and "charge" in detect_intents("charged extra")
    assert detect_intents("where is my order SK-100001") == set()


# ----------------------------------------------------------------- order data rules
def hits(text, orders, reference=None):
    return {h.rule for h in check_order_rules(text, orders, reference)}


def test_refund_over_limit():
    assert hits("refund status please", {"SK-1": order("SK-100001", amount=6999)}) == {"refund_over_limit"}
    assert hits("refund status please", {"SK-1": order("SK-100001", amount=5000)}) == set()    # exactly the limit
    assert hits("refund status please", {"SK-1": order("SK-100001", amount=4499)}) == set()
    assert hits("where is it", {"SK-1": order("SK-100001", amount=9999)}) == set()            # no refund intent
    assert hits("refund please", {"SK-1": None}) == set()                                     # order not found


def test_cod_overcharge_by_numbers_and_by_words():
    cod = order("SK-100001", amount=1299, payment_mode="COD")
    assert hits("The delivery person took Rs 1499 from me but my COD order SK-100001 was only Rs 1299", {"a": cod}) == {"cod_overcharge"}
    assert hits("he charged extra at delivery", {"a": cod}) == {"cod_overcharge"}
    assert hits("he took the exact amount of Rs 1299", {"a": cod}) == set()
    assert hits("he charged extra at delivery", {"a": order("SK-100001", payment_mode="prepaid")}) == set()


def test_late_damage_from_message_words_and_from_delivery_scan():
    delivered = order("SK-100001", status="delivered", last_scan_time="2026-11-20 10:00")
    assert hits("received it last week and it is broken", {"a": delivered}) == {"late_damage_report"}
    assert hits("got it 5 days ago, it is damaged", {"a": delivered}) == {"late_damage_report"}
    assert hits("got it 2 days ago, it is damaged", {"a": delivered}) == set()
    ref = datetime(2026, 12, 1, 12, 0)                                   # 11 days after the delivery scan
    assert hits("the item is broken", {"a": delivered}, ref) == {"late_damage_report"}
    fresh = order("SK-100001", status="delivered", last_scan_time="2026-11-30 18:00")   # 18 hours before
    assert hits("the item is broken", {"a": fresh}, ref) == set()
    assert hits("the item is broken", {"a": order("SK-100001", status="in_transit")}, ref) == set()


# ----------------------------------------------------------------- repeat contacts
def test_repeat_contacts_counts_other_conversations_in_the_window():
    now = datetime(2026, 12, 10, 12, 0)
    with SessionLocal() as db:
        def conv(text, when):
            c = Conversation()
            db.add(c)
            db.flush()
            db.add(Message(conversation_id=c.id, role="user", content=text, created_at=when))
            return c.id
        a = conv("where is sk 100001?", now - timedelta(days=2))
        conv("where is SK-100001", now - timedelta(days=30))            # outside the window
        conv("about SK-100002 only", now - timedelta(days=1))           # different order
        current = conv("SK-100001 again", now)
        db.commit()
        got = repeat_contacts(db, ["SK-100001", "SK-100002", "SK-100003"], current, now, 7)
        assert got == {"SK-100001": 1, "SK-100002": 1, "SK-100003": 0} and a != current
        assert repeat_contacts(db, [], None, now) == {}


# ----------------------------------------------------------------- reply checks
EVIDENCE = "[5] Prepaid orders are refunded within 5\u20117 business days. Refunds above Rs. 5,000 need a human.\n" \
           "SK-100008: delayed, expected 2026-11-25, last scan 2026-11-22 17:40 at Gurgaon Hub"


@pytest.mark.parametrize("reply", [
    "Refunds take 5-7 business days.",                      # dash variants are normalised
    "Your order SK-100008 was expected on 2026-11-25 and last scanned on 2026-11-22.",
    "Refunds above Rs. 5,000 need a human.", "Please share your order ID.",
])
def test_grounded_replies_pass(reply):
    assert check_reply(reply, EVIDENCE) == []


@pytest.mark.parametrize("reply,needle", [
    ("Refunds take 30 business days.", "numbers"),
    ("Your order will arrive on 2026-12-05.", "numbers"),
    ("We are working to get it to you soon.", "commitments"),
    ("We guarantee a full refund.", "commitments"),
])
def test_invented_details_are_flagged(reply, needle):
    problems = check_reply(reply, EVIDENCE)
    assert problems and needle in problems[0]


def test_a_promise_word_is_fine_when_the_evidence_contains_it():
    ev = EVIDENCE + "\nCompensation beyond the order value is not offered."
    assert check_reply("Compensation beyond the order value is not offered.", ev) == []
    assert check_reply("We offer compensation.", EVIDENCE) != []


@pytest.mark.parametrize("reply", [
    "We are tracking it and will keep you updated.",
    "Your order is delayed. We will get back to you.",
    "Rest assured, it will arrive.",
    "Refunds take thirty business days.",              # written-out number that is not in the evidence
    "It arrives within ten business days.",
])
def test_more_invented_details_are_flagged(reply):
    assert check_reply(reply, EVIDENCE) != []


def test_written_out_numbers_that_match_the_evidence_pass():
    assert check_reply("Refunds are processed within five to seven business days.", EVIDENCE) == []
    assert check_reply("Refunds above five thousand rupees need a human.", EVIDENCE) == []
    assert check_reply("Remote areas can take up to ten business days.", EVIDENCE + "\nRemote areas: 7-10 business days.") == []


def test_numbers_must_match_whole_numbers_in_the_evidence():
    assert check_reply("It arrives within 10 business days.", EVIDENCE) != []      # "10" is inside 100008 only
    assert check_reply("Refunds above Rs. 5000 need a human.", EVIDENCE) == []     # 5,000 written without a comma
