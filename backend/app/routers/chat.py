from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.order_client import HTTPOrderSource
from app.agent.service import handle_message
from app.config import settings
from app.db import get_db
from app.models import AgentTrace, Conversation, Message
from app.routers.classify import get_llm
from app.routers.policy import get_retriever

router = APIRouter(prefix="/chat", tags=["chat"])
_orders = None


def get_order_source():
    global _orders
    if _orders is None:
        _orders = HTTPOrderSource(settings.order_api_url)
    return _orders


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    conversation_id: int | None = None


@router.post("")
def chat(body: ChatIn, db: Session = Depends(get_db), llm=Depends(get_llm),
         retriever=Depends(get_retriever), orders=Depends(get_order_source)):
    out = handle_message(db, llm, retriever, orders, body.message.strip(), body.conversation_id)
    if out["status"] == "error":
        raise HTTPException(503, out["reply"])
    return out


@router.get("/{conversation_id}")
def get_conversation(conversation_id: int, db: Session = Depends(get_db)):
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(404, "conversation not found")
    msgs = db.execute(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)).scalars()
    return {"conversation_id": conv.id, "status": conv.status,
            "messages": [{"role": m.role, "content": m.content, "citations": m.citations} for m in msgs]}


@router.get("/{conversation_id}/trace")
def get_trace(conversation_id: int, db: Session = Depends(get_db)):
    rows = db.execute(select(AgentTrace).where(AgentTrace.conversation_id == conversation_id)
                      .order_by(AgentTrace.step)).scalars()
    return {"conversation_id": conversation_id,
            "steps": [{"step": r.step, "kind": r.kind, "payload": r.payload} for r in rows]}
