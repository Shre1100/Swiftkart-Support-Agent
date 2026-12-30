"""Classify every ticket that has no category yet and save the results."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest.classify import classify_ticket
from app.models import TicketClean


def classify_pending(db: Session, llm, limit: int | None = None, workers: int = 2) -> dict:
    q = (select(TicketClean)
         .where(TicketClean.category.is_(None), TicketClean.duplicate_of.is_(None))
         .order_by(TicketClean.ticket_id))
    if limit:
        q = q.limit(limit)
    tickets = list(db.execute(q).scalars())

    # LLM calls run in threads; database writes stay in this thread.
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(lambda t: classify_ticket(llm, t.clean_text), tickets))

    fallbacks = api_errors = 0
    counts: Counter = Counter()
    for t, r in zip(tickets, results):
        if r.api_error:      # API failure (e.g. daily limit): leave the ticket pending for the next run
            api_errors += 1
            continue
        c = r.classification
        t.category, t.urgency, t.sentiment = c.category, c.urgency, c.sentiment
        t.needs_human, t.confidence, t.reason = c.needs_human, c.confidence, c.reason[:300]
        if r.fallback:
            fallbacks += 1
            t.flags = list(t.flags or []) + ["classification_fallback"]
        counts[c.category] += 1
    db.commit()
    return {"classified": len(tickets) - api_errors, "fallbacks": fallbacks, "api_errors": api_errors,
            "still_pending": api_errors, "by_category": dict(counts)}
