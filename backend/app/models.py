from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)   # naive UTC, as stored in the database


class Order(Base):
    __tablename__ = "orders"

    order_id: Mapped[str] = mapped_column(String(12), primary_key=True)  # SK-100001
    customer_name: Mapped[str] = mapped_column(String(100))
    city: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(30))
    expected_date: Mapped[str] = mapped_column(String(10))  # YYYY-MM-DD
    last_scan_location: Mapped[str] = mapped_column(String(60))
    last_scan_time: Mapped[str] = mapped_column(String(20))
    amount: Mapped[float] = mapped_column(Float)
    payment_mode: Mapped[str] = mapped_column(String(10))  # prepaid | COD


class TicketRaw(Base):
    """Exactly as received. Never modified after insert."""
    __tablename__ = "tickets_raw"

    ticket_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    received_at: Mapped[str] = mapped_column(String(40))
    customer_name: Mapped[str] = mapped_column(String(100), default="")
    channel: Mapped[str] = mapped_column(String(20), default="")
    message: Mapped[str] = mapped_column(Text, default="")


class TicketClean(Base):
    __tablename__ = "tickets_clean"

    ticket_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("tickets_raw.ticket_id"), primary_key=True
    )
    clean_text: Mapped[str] = mapped_column(Text, default="")
    order_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    language_flag: Mapped[str] = mapped_column(String(20), default="english")
    flags: Mapped[list] = mapped_column(JSON, default=list)  # missing_order_id, duplicate, spam...
    duplicate_of: Mapped[str | None] = mapped_column(String(20), nullable=True)
    category: Mapped[str | None] = mapped_column(String(30), nullable=True)
    urgency: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sentiment: Mapped[str | None] = mapped_column(String(15), nullable=True)
    needs_human: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | escalated | closed
    messages: Mapped[list["Message"]] = relationship(back_populates="conversation")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"))
    role: Mapped[str] = mapped_column(String(15))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    conversation: Mapped["Conversation"] = relationship(back_populates="messages")


class Escalation(Base):
    __tablename__ = "escalations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"), nullable=True)
    ticket_id: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reason: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    status: Mapped[str] = mapped_column(String(15), default="open")  # open | resolved
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AgentTrace(Base):
    __tablename__ = "agent_traces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, index=True)
    step: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))  # llm | tool_call | tool_result | final
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
