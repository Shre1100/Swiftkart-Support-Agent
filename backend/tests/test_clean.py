from datetime import datetime

import pytest

from app.ingest.clean import (detect_language, extract_order_ids, is_all_caps, normalize_text,
                              parse_date, strip_signatures)
from app.ingest.spam import detect_noise


@pytest.mark.parametrize("text,expected", [
    ("Where is SK-100001?", "SK-100001"),
    ("Where is SK100001?", "SK-100001"),
    ("order sk 100001 not here", "SK-100001"),
    ("sk-100001... please help", "SK-100001"),
    ("SK 100001", "SK-100001"),
    ("check #SK-100001 now", "SK-100001"),
    ("sk100001.", "SK-100001"),
    ("PLEASE CANCEL ORDER SK 100172.", "SK-100172"),
    ("Order SK-100001, also SK-100002", "SK-100001"),     # first one wins
])
def test_valid_order_ids(text, expected):
    assert extract_order_ids(text)["ids"][0] == expected


@pytest.mark.parametrize("text", [
    "My order SK-4521 is late",          # too short
    "My order SK-12345678 is late",      # too long
    "my order sk 99 is late",
])
def test_malformed_order_ids_are_flagged_not_fixed(text):
    found = extract_order_ids(text)
    assert found["ids"] == []
    assert len(found["malformed"]) == 1


@pytest.mark.parametrize("text", [
    "I asked 100001 times", "where is my parcel", "task 100001 done", "Rs 4649 was charged",
])
def test_no_false_positives(text):
    found = extract_order_ids(text)
    assert found["ids"] == [] and found["malformed"] == []


def test_text_is_rewritten_with_canonical_id():
    assert "SK-100001" in extract_order_ids("where is sk 100001?")["text"]


def test_signatures_removed():
    t, removed = strip_signatures("Where is SK-100001?\n\nRegards,\nAarav Sharma\nMob: 9812345678")
    assert removed and t == "Where is SK-100001?"
    t, removed = strip_signatures("hello there\n\nSent from my iPhone")
    assert removed and t == "hello there"
    assert strip_signatures("no signature here") == ("no signature here", False)


def test_normalize_collapses_punctuation_and_space():
    assert normalize_text("Where is it???   Help...  now!!") == "Where is it? Help. now!"


def test_all_caps():
    assert is_all_caps("WHERE IS MY PARCEL SK-100001")
    assert not is_all_caps("Where is my parcel")


@pytest.mark.parametrize("raw,expected", [
    ("2026-11-14 09:32", datetime(2026, 11, 14, 9, 32)),
    ("14/11/2026 9:32 AM", datetime(2026, 11, 14, 9, 32)),
    ("Nov 14, 2026", datetime(2026, 11, 14)),
    ("14-11-26", datetime(2026, 11, 14)),
    ("not a date", None),
    ("", None),
])
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected


def test_language():
    assert detect_language("mera parcel abhi tak nahi aaya") == "hinglish"
    assert detect_language("Where is my parcel? It is late.") == "english"


@pytest.mark.parametrize("text,expected", [
    ("", "empty"), ("  ", "empty"),
    ("WIN a FREE iPhone 15!!! Click http://bit.ly/free-prize-now to claim", "spam"),
    ("Dear Sir, we offer cheap SEO services. Reply for a quote.", "spam"),
    ("Earn Rs 50,000 per week from home, no investment!", "spam"),
    ("ok thanks", "acknowledgement"), ("Thank you so much, got it", "acknowledgement"),
    ("hello", "acknowledgement"), ("test", "acknowledgement"),
    ("Thank you but where is my refund for SK-100001?", None),
    ("My order SK-100001 is late, tracking here http://track.example.com", None),
])
def test_noise_detection(text, expected):
    assert detect_noise(text) == expected


def test_noise_ignores_emojis():
    assert detect_noise("ok thanks 😡") == "acknowledgement"
    assert detect_noise("Where is SK-100001 😡") is None
