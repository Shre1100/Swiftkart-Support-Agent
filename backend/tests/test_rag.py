from app.config import settings
from app.rag.answer import answer_question, parse_and_check
from app.rag.query import boost_query
from app.rag.retrieve import make_retriever
from tests.fakes import HashingEmbedder, ScriptedLLM


def retriever(mode="section"):
    return make_retriever(settings.policy_path, HashingEmbedder(), mode)


def test_obvious_questions_find_the_right_section():
    r = retriever()
    assert r.search("How long do refunds take for prepaid orders?", k=3)[0].section_id == "5"
    assert r.search("Can I change my delivery address after dispatch?", k=3)[0].section_id == "7"
    assert r.search("after how many days is a parcel declared lost", k=3)[0].section_id == "3"


def test_clause_mode_returns_clause_labels():
    hits = retriever("clause").search("damage must be reported within 48 hours with a photo", k=3)
    assert hits[0].section_id == "4" and "." in hits[0].label


def test_scores_are_sorted_and_bounded():
    hits = retriever().search("where is my refund", k=5)
    scores = [h.score for h in hits]
    assert scores == sorted(scores, reverse=True) and all(-1.0 <= s <= 1.0 for s in scores)
    assert len(hits) == 5


def test_min_score_filters_weak_matches():
    r = retriever()
    assert r.search("zebra volcano saxophone", k=4, min_score=0.9) == []


def test_rebuilding_the_index_does_not_duplicate_chunks(tmp_path):
    emb = HashingEmbedder()
    make_retriever(settings.policy_path, emb, "section", chroma_dir=tmp_path)
    r = make_retriever(settings.policy_path, emb, "section", chroma_dir=tmp_path)
    assert r.collection.count() == 9


def test_query_boost_adds_category_hint():
    assert "refund" in boost_query("mera paisa kab milega", "refund_status")
    assert boost_query("hello", "other") == "hello"
    assert boost_query("hello", None) == "hello"


# ---------- answering ----------
HITS = retriever().search("refund prepaid timeline", k=3)
LABELS = [h.label for h in HITS]


def reply(answer="Refunds take 5-7 business days.", covered=True, citations=None):
    import json
    return json.dumps({"answer": answer, "covered": covered,
                       "citations": LABELS[:1] if citations is None else citations})


def test_good_answer_with_valid_citation():
    r = answer_question(ScriptedLLM([reply()]), "how long for a refund?", HITS)
    assert r.covered and r.citations == LABELS[:1] and r.attempts == 1 and not r.fallback


def test_citation_prefix_is_tolerated():
    r = answer_question(ScriptedLLM([reply(citations=[f"Section {LABELS[0]}"])]), "q", HITS)
    assert r.citations == [LABELS[0]]


def test_made_up_citation_is_repaired_once():
    llm = ScriptedLLM([reply(citations=["99"]), reply()])
    r = answer_question(llm, "q", HITS)
    assert r.attempts == 2 and not r.fallback and r.citations == LABELS[:1]
    assert "not among the provided" in llm.calls[1][-1]["content"]


def test_covered_without_citation_is_invalid():
    r = answer_question(ScriptedLLM([reply(citations=[])]), "q", HITS)
    assert r.fallback and not r.covered and r.attempts == 2


def test_not_covered_answer_needs_no_citation():
    r = answer_question(ScriptedLLM([reply("That is not covered; a human agent will help.", False, [])]), "q", HITS)
    assert not r.covered and not r.fallback and r.citations == []


def test_api_failure_is_a_handoff_not_a_crash():
    class Down:
        def complete(self, messages):
            raise ConnectionError("x")
    r = answer_question(Down(), "q", HITS)
    assert r.fallback and r.api_error and not r.covered


def test_parse_rejects_bad_shapes():
    import pytest
    for bad in ["no json here", '{"answer": "x"}', '{"answer": "", "covered": false, "citations": []}']:
        with pytest.raises(ValueError):
            parse_and_check(bad, HITS)
