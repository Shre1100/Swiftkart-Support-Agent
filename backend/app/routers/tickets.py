from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import TicketClean, TicketRaw

router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.get("")
def list_tickets(
    flag: str | None = None,
    category: str | None = None,
    include_duplicates: bool = True,
    limit: int = Query(50, le=500),
    offset: int = 0,
    db: Session = Depends(get_db),
):
    q = select(TicketClean, TicketRaw).join(TicketRaw, TicketRaw.ticket_id == TicketClean.ticket_id)
    if category:
        q = q.where(TicketClean.category == category)
    if not include_duplicates:
        q = q.where(TicketClean.duplicate_of.is_(None))
    q = q.order_by(TicketClean.received_at, TicketClean.ticket_id)
    items = []
    for clean, raw in db.execute(q):
        if flag and flag not in (clean.flags or []):
            continue
        items.append({
            "ticket_id": clean.ticket_id, "received_at": clean.received_at,
            "customer_name": raw.customer_name, "channel": raw.channel,
            "raw_message": raw.message, "clean_text": clean.clean_text, "order_id": clean.order_id,
            "language": clean.language_flag, "flags": clean.flags, "duplicate_of": clean.duplicate_of,
            "category": clean.category,
        })
    return {"total": len(items), "items": items[offset: offset + limit]}
