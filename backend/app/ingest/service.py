"""Database side of ingestion: store raw rows, clean everything, upsert tickets_clean."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest.pipeline import process_tickets
from app.ingest.report import build_report
from app.models import TicketClean, TicketRaw

REQUIRED_COLUMNS = {"ticket_id", "received_at", "customer_name", "channel", "message"}


def ingest_rows(db: Session, rows: list[dict]) -> dict:
    existing = {t for (t,) in db.execute(select(TicketRaw.ticket_id))}
    new = 0
    for r in rows:
        if r["ticket_id"] not in existing:
            db.add(TicketRaw(ticket_id=r["ticket_id"], received_at=r["received_at"],
                             customer_name=r["customer_name"], channel=r["channel"],
                             message=r["message"]))
            existing.add(r["ticket_id"])
            new += 1
    db.flush()

    # Re-clean ALL raw tickets so duplicates are found across uploads.
    raw_all = [
        {"ticket_id": t.ticket_id, "received_at": t.received_at, "customer_name": t.customer_name,
         "channel": t.channel, "message": t.message}
        for t in db.execute(select(TicketRaw)).scalars()
    ]
    cleaned, _ = process_tickets(raw_all)
    for c in cleaned:
        obj = db.get(TicketClean, c["ticket_id"]) or TicketClean(ticket_id=c["ticket_id"])
        obj.clean_text = c["clean_text"]
        obj.order_id = c["order_id"]
        obj.received_at = c["received_at"]
        obj.language_flag = c["language_flag"]
        obj.flags = c["flags"]
        obj.duplicate_of = c["duplicate_of"]
        # cleaning only fills category for rule-detected noise; never overwrites LLM results
        if obj.category is None and c["category"]:
            obj.category, obj.confidence, obj.reason = c["category"], c["confidence"], c["reason"]
        db.add(obj)
    db.commit()
    report = report_from_db(db)
    report["new_tickets_stored"] = new
    return report


def report_from_db(db: Session) -> dict:
    rows = [
        {"flags": t.flags or [], "language_flag": t.language_flag, "duplicate_of": t.duplicate_of,
         "order_id": t.order_id}
        for t in db.execute(select(TicketClean)).scalars()
    ]
    return build_report(rows)
