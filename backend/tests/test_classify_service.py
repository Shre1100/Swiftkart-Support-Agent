from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Base, engine
from app.ingest.classify_service import classify_pending
from app.ingest.service import ingest_rows
from app.models import TicketClean
from tests.fakes import KeywordLLM, ScriptedLLM, good

ROWS = [
    dict(ticket_id="C1", received_at="2026-11-20 10:00", customer_name="Aarav", channel="email",
         message="Where is SK-100001? it is late"),
    dict(ticket_id="C2", received_at="2026-11-20 12:00", customer_name="Aarav", channel="email",
         message="Any update? Where is SK-100001? it is late"),                  # duplicate of C1
    dict(ticket_id="C3", received_at="2026-11-20 13:00", customer_name="Neha", channel="web_form",
         message="ok thanks"),                                                    # handled by rules
    dict(ticket_id="C4", received_at="2026-11-20 14:00", customer_name="Zoya", channel="email",
         message="Please cancel order SK-100002"),
]


def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def test_only_real_non_duplicate_tickets_are_sent_to_the_llm():
    fresh_db()
    with Session(engine) as db:
        ingest_rows(db, ROWS)
        out = classify_pending(db, KeywordLLM(), workers=2)
        assert out["classified"] == 2                       # C1 and C4 only
        got = {t.ticket_id: t for t in db.execute(select(TicketClean)).scalars()}
        assert got["C1"].category == "delivery_delay"
        assert got["C4"].category == "cancellation"
        assert got["C2"].category is None                   # duplicate: skipped
        assert got["C3"].category == "not_a_complaint"      # set by rules, not overwritten
        again = classify_pending(db, KeywordLLM())
        assert again["classified"] == 0                     # nothing pending any more


def test_fallback_is_flagged_on_the_ticket():
    fresh_db()
    with Session(engine) as db:
        ingest_rows(db, ROWS)
        out = classify_pending(db, ScriptedLLM(["garbage"]))
        assert out["fallbacks"] == 2
        t = db.get(TicketClean, "C1")
        assert "classification_fallback" in t.flags and t.needs_human is True


def test_reingest_does_not_wipe_llm_results():
    fresh_db()
    with Session(engine) as db:
        ingest_rows(db, ROWS)
        classify_pending(db, ScriptedLLM([good("lost_parcel")]))
        ingest_rows(db, ROWS)                               # re-run cleaning
        assert db.get(TicketClean, "C1").category == "lost_parcel"


def test_api_failure_leaves_tickets_pending_instead_of_saving_fake_results():
    class Down:
        def complete(self, messages):
            raise ConnectionError("rate limited")

    fresh_db()
    with Session(engine) as db:
        ingest_rows(db, ROWS)
        out = classify_pending(db, Down())
        assert out["api_errors"] == 2 and out["classified"] == 0
        assert db.get(TicketClean, "C1").category is None          # still pending
        assert classify_pending(db, KeywordLLM())["classified"] == 2   # next run succeeds
