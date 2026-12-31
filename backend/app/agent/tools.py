"""The agent's tools. Every argument and result is checked by code, not by the model."""
import json
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.order_client import OrderSystemError
from app.ingest.clean import extract_order_ids
from app.models import Escalation

MAX_RESULT_CHARS = 3000


def _spec(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}}


TOOL_SPECS = [
    _spec("search_policy", "Search the SwiftKart support policy. Returns the best matching policy sections.",
          {"query": {"type": "string", "description": "What to look up, in plain English"}}, ["query"]),
    _spec("get_order_status", "Get the current status of one order. Only use an order ID the customer gave.",
          {"order_id": {"type": "string", "description": "Order ID like SK-100001"}}, ["order_id"]),
    _spec("create_escalation", "Hand this case to a human agent. Ends the turn.",
          {"reason": {"type": "string", "description": "Short reason, e.g. legal threat"},
           "summary": {"type": "string", "description": "What the customer wants and what you already checked"},
           "priority": {"type": "string", "enum": ["low", "medium", "high"]}}, ["reason", "summary", "priority"]),
    _spec("final_answer", "Send the reply to the customer. Ends the turn.",
          {"answer": {"type": "string"},
           "citations": {"type": "array", "items": {"type": "string"},
                         "description": "Policy labels from search_policy that support the answer"},
           "needs_customer_input": {"type": "boolean",
                                    "description": "true if you are asking the customer for information"}},
          ["answer"]),
]


class SearchArgs(BaseModel):
    query: str = Field(min_length=2, max_length=300)


class OrderArgs(BaseModel):
    order_id: str = Field(min_length=3, max_length=40)


class EscalateArgs(BaseModel):
    reason: str = Field(min_length=2, max_length=200)
    summary: str = Field(min_length=2, max_length=1500)
    priority: Literal["low", "medium", "high"] = "medium"


class FinalArgs(BaseModel):
    answer: str = Field(min_length=1, max_length=1500)
    citations: list[str] = []
    needs_customer_input: bool = False


ARG_MODELS = {"search_policy": SearchArgs, "get_order_status": OrderArgs,
              "create_escalation": EscalateArgs, "final_answer": FinalArgs}


@dataclass
class RunContext:
    """What happened so far in this one agent run."""
    known_order_ids: set = field(default_factory=set)       # ids the customer actually wrote
    retrieved_labels: set = field(default_factory=set)      # policy labels the agent has seen
    order_lookup_ok: bool = False
    actions: list = field(default_factory=list)             # human-readable log for the hand-over note

    def register_user_text(self, *texts: str) -> None:
        for t in texts:
            self.known_order_ids.update(extract_order_ids(t)["ids"])


@dataclass
class ToolResult:
    data: dict
    ok: bool = True
    terminal: str | None = None      # "final" | "escalated"
    kind: str | None = None          # e.g. "order_system_down"
    payload: dict = field(default_factory=dict)


class ToolBox:
    def __init__(self, db: Session, retriever, order_source, conversation_id: int | None):
        self.db, self.retriever, self.orders, self.conversation_id = db, retriever, order_source, conversation_id
        self.ctx = RunContext()

    def specs(self) -> list[dict]:
        return TOOL_SPECS

    # ---------- dispatcher ----------
    def execute(self, name: str, arguments: str) -> ToolResult:
        model = ARG_MODELS.get(name)
        if model is None:
            return ToolResult({"error": f"unknown tool '{name}'. Use one of {sorted(ARG_MODELS)}"}, ok=False)
        try:
            args = model.model_validate_json(arguments or "{}")
        except ValueError as exc:
            return ToolResult({"error": f"invalid arguments for {name}: {str(exc)[:300]}"}, ok=False)
        return getattr(self, f"_{name}")(args)

    # ---------- tools ----------
    def _search_policy(self, a: SearchArgs) -> ToolResult:
        hits = self.retriever.search(a.query, k=3)
        self.ctx.retrieved_labels.update(h.label for h in hits)
        self.ctx.actions.append(f"search_policy('{a.query[:60]}') -> sections {[h.label for h in hits]}")
        return ToolResult({"results": [{"label": h.label, "title": h.title, "text": h.text,
                                        "score": h.score} for h in hits]})

    def _get_order_status(self, a: OrderArgs) -> ToolResult:
        found = extract_order_ids(a.order_id)["ids"]
        if not found:
            return ToolResult({"error": "invalid order id format; it must look like SK-123456"}, ok=False)
        order_id = found[0]
        if order_id not in self.ctx.known_order_ids:        # the model may not invent or reuse ids
            return ToolResult({"error": f"{order_id} was not given by the customer. Ask the customer for "
                                        "their order ID using final_answer with needs_customer_input=true"}, ok=False)
        try:
            order = self.orders.get(order_id)
        except OrderSystemError as exc:
            self.ctx.actions.append(f"get_order_status({order_id}) -> order system unavailable ({exc})")
            return ToolResult({"error": "order system unavailable"}, ok=False, kind="order_system_down")
        if order is None:
            self.ctx.actions.append(f"get_order_status({order_id}) -> not found")
            return ToolResult({"found": False, "order_id": order_id})
        self.ctx.order_lookup_ok = True
        self.ctx.actions.append(f"get_order_status({order_id}) -> {order['status']}, amount {order['amount']}")
        return ToolResult({"found": True, "order": order})

    def _create_escalation(self, a: EscalateArgs) -> ToolResult:
        esc_id = self.escalate(a.reason, a.summary, a.priority)
        return ToolResult({"escalation_id": esc_id}, terminal="escalated", payload={"escalation_id": esc_id})

    def _final_answer(self, a: FinalArgs) -> ToolResult:
        cites = [c.strip().strip("[]").removeprefix("Section ").strip() for c in a.citations]
        unknown = [c for c in cites if c not in self.ctx.retrieved_labels]
        if unknown:
            return ToolResult({"error": f"citations {unknown} were never returned by search_policy. "
                                        f"Allowed labels: {sorted(self.ctx.retrieved_labels)}"}, ok=False)
        if not (cites or self.ctx.order_lookup_ok or a.needs_customer_input):
            return ToolResult({"error": "answer is not grounded. Call search_policy and cite its labels, "
                                        "or call get_order_status, or set needs_customer_input=true"}, ok=False)
        return ToolResult({"status": "sent"}, terminal="final",
                          payload={"answer": a.answer, "citations": cites,
                                   "needs_customer_input": a.needs_customer_input})

    # ---------- used by the loop too ----------
    def escalate(self, reason: str, summary: str, priority: str = "medium") -> int:
        note = summary.strip()
        if self.ctx.actions:
            note += "\n\nAgent already did:\n- " + "\n- ".join(self.ctx.actions)
        row = Escalation(conversation_id=self.conversation_id, reason=reason[:200], summary=note,
                         priority=priority)
        self.db.add(row)
        self.db.commit()
        return row.id


def to_json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False)[:MAX_RESULT_CHARS]
