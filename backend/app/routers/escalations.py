from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Conversation, Escalation

router = APIRouter(prefix="/escalations", tags=["escalations"])


@router.get("")
def list_escalations(status: str | None = None, db: Session = Depends(get_db)):
    q = select(Escalation).order_by(Escalation.id.desc())
    if status:
        q = q.where(Escalation.status == status)
    return {"items": [{"id": e.id, "conversation_id": e.conversation_id, "reason": e.reason,
                       "priority": e.priority, "status": e.status, "summary": e.summary,
                       "created_at": e.created_at} for e in db.execute(q).scalars()]}


@router.post("/{escalation_id}/resolve")
def resolve(escalation_id: int, db: Session = Depends(get_db)):
    e = db.get(Escalation, escalation_id)
    if e is None:
        raise HTTPException(404, "escalation not found")
    e.status = "resolved"
    conv = db.get(Conversation, e.conversation_id) if e.conversation_id else None
    if conv:
        conv.status = "closed"
    db.commit()
    return {"id": e.id, "status": e.status}
