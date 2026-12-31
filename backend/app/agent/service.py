"""One customer message in -> one reply out. Stores the conversation and the agent's trace."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.loop import HANDOFF, run_agent
from app.agent.tools import ToolBox
from app.models import AgentTrace, Conversation, Escalation, Message

HISTORY_LIMIT = 8


def handle_message(db: Session, llm, retriever, order_source, text: str, conversation_id: int | None = None) -> dict:
    if conversation_id is None:
        conv = Conversation()
        db.add(conv)
        db.flush()
    else:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            raise HTTPException(404, "conversation not found")

    previous = list(db.execute(select(Message).where(Message.conversation_id == conv.id)
                               .order_by(Message.id)).scalars())
    db.add(Message(conversation_id=conv.id, role="user", content=text))
    db.commit()

    if conv.status == "escalated":      # a human owns this case now: do not run the agent (saves calls)
        esc = db.execute(select(Escalation).where(Escalation.conversation_id == conv.id)
                         .order_by(Escalation.id.desc())).scalars().first()
        reply = (f"Your case is with a human agent (reference #{esc.id}). They will get back to you; "
                 "I've added your new message to the case.") if esc else HANDOFF.format(id="?")
        db.add(Message(conversation_id=conv.id, role="assistant", content=reply))
        db.commit()
        return {"conversation_id": conv.id, "reply": reply, "status": "escalated", "citations": [],
                "escalation_id": esc.id if esc else None, "flags": ["already_escalated"]}

    history = [{"role": m.role, "content": m.content} for m in previous][-HISTORY_LIMIT:]
    result = run_agent(llm, ToolBox(db, retriever, order_source, conv.id), history, text)

    base = db.execute(select(AgentTrace.step).where(AgentTrace.conversation_id == conv.id)
                      .order_by(AgentTrace.step.desc())).scalars().first() or 0
    for s in result.steps:
        db.add(AgentTrace(conversation_id=conv.id, step=base + s["step"], kind=s["kind"], payload=s["payload"]))
    if result.status != "error":
        db.add(Message(conversation_id=conv.id, role="assistant", content=result.reply, citations=result.citations))
        conv.status = "escalated" if result.status == "escalated" else "open"
    db.commit()
    return {"conversation_id": conv.id, "reply": result.reply, "status": result.status,
            "citations": result.citations, "escalation_id": result.escalation_id, "flags": result.flags,
            "llm_calls": result.llm_calls}
