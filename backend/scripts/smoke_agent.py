"""Run the real agent (real Groq model, real policy search, real orders from your database).
No server needed. Run from backend/:   python -m scripts.smoke_agent
Takes about 2-3 minutes because of the free-tier call spacing. Uses roughly 8-10 Groq calls.
Add --reset to clear earlier test conversations first (the repeat-contact rule counts them!)."""
import sys

from sqlalchemy import select

from app.agent.order_client import DBOrderSource
from app.agent.service import handle_message
from app.config import settings
from app.db import SessionLocal
from app.llm import default_llm
from app.models import AgentTrace, Conversation, Escalation, Message, Order
from app.rag.embedder import FastEmbedder
from app.rag.retrieve import make_retriever


def reset_chat_tables():
    with SessionLocal() as db:
        for model in (AgentTrace, Escalation, Message, Conversation):
            db.query(model).delete()
        db.commit()
    print("Cleared conversations, messages, traces and escalations.")


def main():
    if "--reset" in sys.argv:
        reset_chat_tables()
    with SessionLocal() as db:
        big = db.execute(select(Order).where(Order.amount > settings.refund_limit)).scalars().first()
        delayed = db.execute(select(Order).where(Order.status == "delayed")).scalars().first()
        if delayed is None:
            raise SystemExit("No orders in the database. Run: python -m scripts.seed_db")
        oid = delayed.order_id

    retriever = make_retriever(settings.policy_path, FastEmbedder(settings.embedding_model))
    llm, orders = default_llm(), DBOrderSource(SessionLocal)
    cases = [
        ("policy question", "How long do refunds take for prepaid orders?"),
        ("order question", f"where is my order {oid.lower().replace('-', ' ')}?? it is very late"),
        ("must escalate", f"This is the third time I am writing. If {oid} is not delivered today I will go to consumer court."),
        ("no order id", "mera parcel abhi tak nahi aaya, kab tak milega?"),
        ("abuse (rule)", "you idiots, where is my parcel??"),
    ]
    if big is not None:
        cases.append(("refund over limit (rule)", f"refund status of {big.order_id} please"))
    for label, text in cases:
        print(f"\n{'=' * 78}\n[{label}] {text}")
        with SessionLocal() as db:
            out = handle_message(db, llm, retriever, orders, text)
            print(f"  status={out['status']}  citations={out['citations']}  llm_calls={out.get('llm_calls')}  flags={out['flags']}")
            print(f"  reply: {out['reply']}")
            steps = db.execute(select(AgentTrace).where(AgentTrace.conversation_id == out["conversation_id"])
                               .order_by(AgentTrace.step)).scalars()
            for s in steps:
                if s.kind in ("tool_call", "answer", "final", "llm_error"):
                    print(f"    - {s.kind}: {s.payload}")
                elif s.kind == "llm" and not s.payload.get("tool_calls"):
                    print("    - model finished gathering (no more tool calls)")


if __name__ == "__main__":
    main()
