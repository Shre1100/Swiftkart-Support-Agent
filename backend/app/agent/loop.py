"""The agent: a GATHER step (the model calls tools) and an ANSWER step (JSON reply, checked by code)."""
import json
import re
from dataclasses import dataclass, field
from datetime import datetime

from app.agent import rules
from app.agent.agent_prompt import AGENT_SYSTEM, ANSWER_SYSTEM, MALFORMED
from app.agent.tools import ToolBox, to_json
from app.config import settings
from app.ingest.clean import detect_language
from app.models import utcnow
from app.schemas import AgentAnswer

HANDOFF = ("I'm passing this to a human agent so they can help you properly. Your reference number is "
           "#{id}. I've shared the details with them, so you won't need to repeat anything.")
ERROR_REPLY = "Sorry, I can't process this right now. Please try again in a minute."


@dataclass
class AgentResult:
    reply: str
    status: str                      # answered | needs_info | escalated | error
    citations: list = field(default_factory=list)
    escalation_id: int | None = None
    flags: list = field(default_factory=list)
    llm_calls: int = 0
    steps: list = field(default_factory=list)
    api_error: bool = False


def is_tool_use_failed(exc: Exception) -> bool:
    """Groq answers HTTP 400 'tool_use_failed' when the model wrote a malformed tool call."""
    if getattr(exc, "status_code", None) != 400:
        return False
    text = str(exc).lower()
    body = getattr(exc, "body", None)
    code = ""
    if isinstance(body, dict):
        err = body.get("error", body)
        code = str(err.get("code", "")) if isinstance(err, dict) else ""
    return ("tool_use_failed" in text or code == "tool_use_failed" or "failed to call a function" in text
            or "tool call validation failed" in text)


def _short(value, limit=1500):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text[:limit]


def parse_answer(raw: str, ctx, allowed_text: str = "") -> AgentAnswer:
    """Raises ValueError for bad JSON, made-up citations, no grounding, or invented numbers and promises.
    allowed_text: everything the reply may legitimately contain (evidence + the customer's own words)."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object found in the reply")
    ans = AgentAnswer.model_validate(json.loads(text[start:end + 1]))
    ans.citations = [c.strip().strip("[]").removeprefix("Section ").strip() for c in ans.citations]
    unknown = [c for c in ans.citations if c not in ctx.retrieved_labels]
    if unknown:
        raise ValueError(f"citations {unknown} are not in the evidence. Allowed labels: {sorted(ctx.retrieved_labels)}")
    if not ans.answer.strip():
        raise ValueError("empty answer")
    if ans.covered and not ans.needs_customer_input and not ans.citations and not ctx.order_lookup_ok:
        raise ValueError("answer is not grounded: cite policy labels from the evidence, or use order data")
    if allowed_text:
        problems = rules.check_reply(ans.answer, allowed_text)
        if problems:
            raise ValueError("the reply contains " + "; ".join(problems) + ". Remove them")
    return ans


def evidence_text(ctx, language: str = "english") -> str:
    policy = "\n\n".join(f"[{label}] {text}" for label, text in ctx.policy_texts.items()) or "(no policy search was made)"
    if ctx.orders:
        orders = "\n".join(f"{oid}: " + (json.dumps(o, ensure_ascii=False) if o else "NOT FOUND in the order system")
                           for oid, o in ctx.orders.items())
    else:
        orders = "(no order lookup was made)"
    given = ", ".join(sorted(ctx.known_order_ids)) or "none"
    return (f"TODAY: {settings.simulated_today}\nCUSTOMER LANGUAGE: {language}\n\nPOLICY EXCERPTS:\n{policy}\n\nORDER DATA:\n{orders}\n\n"
            f"ORDER IDS THE CUSTOMER HAS GIVEN: {given}")


class AgentRun:
    def __init__(self, llm, toolbox: ToolBox, history: list[dict], user_text: str):
        self.llm, self.tb, self.history, self.user_text = llm, toolbox, history, user_text
        self.steps: list = []
        self.flags: list = []
        self.llm_calls = 0
        self.language = detect_language(user_text)
        self.reference = datetime.fromisoformat(f"{settings.simulated_today}T12:00")
        toolbox.ctx.register_user_text(*[m["content"] for m in history if m["role"] == "user"], user_text)

    # ----- helpers -----
    def log(self, kind, payload):
        self.steps.append({"step": len(self.steps) + 1, "kind": kind, "payload": payload})

    def result(self, reply, status, **kw) -> AgentResult:
        return AgentResult(reply, status, flags=self.flags, llm_calls=self.llm_calls, steps=self.steps, **kw)

    def error(self, exc) -> AgentResult:
        self.log("final", {"status": "error", "error": type(exc).__name__, "message": str(exc)[:500]})
        self.flags.append("llm_unavailable")
        return self.result(ERROR_REPLY, "error", api_error=True)

    def hand_over(self, reason, summary, flag, priority="high") -> AgentResult:
        esc_id = self.tb.escalate(reason, summary, priority)
        self.flags.append(flag)
        self.log("final", {"status": "escalated", "reason": reason, "escalation_id": esc_id})
        return self.result(HANDOFF.format(id=esc_id), "escalated", escalation_id=esc_id)

    def lookup(self, order_id: str):
        """Look up an order from code (not because the model asked), and record it in the trace."""
        self.log("tool_call", {"name": "get_order_status", "arguments": _short({"order_id": order_id}), "by": "rule"})
        result = self.tb.execute("get_order_status", json.dumps({"order_id": order_id}))
        self.log("tool_result", {"name": "get_order_status", "ok": result.ok, "data": _short(result.data, 800)})
        return result

    def rule_handover(self, hits: list) -> AgentResult:
        names = sorted({h.rule for h in hits})
        priority = max((h.priority for h in hits), key=lambda x: rules.PRIORITY_RANK[x])
        summary = (f"Escalated by rule: {', '.join(names)}.\nCustomer message: {self.user_text[:500]}\n\n"
                   + "\n".join(f"- {h.note} (matched: {h.detail})" for h in hits))
        self.flags += [f"rule:{n}" for n in names]
        return self.hand_over(", ".join(names)[:200], summary, "rule_escalation", priority)

    # ----- step 0: rules that need only the customer's words -----
    def precheck(self) -> AgentResult | None:
        hits = rules.check_message_rules(self.user_text)
        if not hits:
            return None
        for oid in sorted(self.tb.ctx.known_order_ids)[:1]:     # add the order status to the human's note
            self.lookup(oid)
        return self.rule_handover(hits)

    # ----- step 1: gather -----
    def gather(self, max_iters: int) -> AgentResult | None:
        messages = [{"role": "system", "content": AGENT_SYSTEM}, *self.history,
                    {"role": "user", "content": self.user_text}]
        for _ in range(max_iters):
            try:
                resp = self.llm.chat(messages, self.tb.specs())
            except Exception as exc:  # noqa: BLE001
                if is_tool_use_failed(exc):       # the model wrote a broken tool call: say so and retry
                    self.llm_calls += 1
                    if "tool_use_failed" not in self.flags:
                        self.flags.append("tool_use_failed")
                    self.log("llm_error", {"error": type(exc).__name__, "message": str(exc)[:500]})
                    messages.append({"role": "user", "content": MALFORMED})
                    continue
                return self.error(exc)
            self.llm_calls += 1
            calls = resp["tool_calls"]
            self.log("llm", {"content": _short(resp["content"], 300), "tool_calls": [c["name"] for c in calls]})
            if not calls:                          # no more tools needed: this is how the model says "done"
                return None
            messages.append({"role": "assistant", "content": resp["content"] or None, "tool_calls": [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
                for c in calls]})
            for c in calls:
                self.log("tool_call", {"name": c["name"], "arguments": _short(c["arguments"], 800)})
                result = self.tb.execute(c["name"], c["arguments"])
                self.log("tool_result", {"name": c["name"], "ok": result.ok, "data": _short(result.data, 800)})
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": to_json(result.data)})
                if result.terminal == "escalated":
                    esc_id = result.payload["escalation_id"]
                    self.log("final", {"status": "escalated", "escalation_id": esc_id})
                    return self.result(HANDOFF.format(id=esc_id), "escalated", escalation_id=esc_id)
                if result.kind == "order_system_down":   # already retried once: a human checks, no guessing
                    return self.hand_over("order system unavailable",
                                          f"Customer message: {self.user_text[:500]}\nThe order system did not "
                                          "respond, so the order could not be checked.", "order_system_down")
        self.flags.append("tool_budget_used")
        return None

    # ----- step 1b: rules that need order data or history (they never depend on the model) -----
    def postcheck(self) -> AgentResult | None:
        ctx = self.tb.ctx
        intents = rules.detect_intents(self.user_text)
        ids = sorted(ctx.known_order_ids)[:2]
        if intents:
            for oid in ids:
                if oid not in ctx.orders:               # the rules need this order's data: fetch it ourselves
                    if self.lookup(oid).kind == "order_system_down":
                        return self.hand_over("order system unavailable",
                                              f"Customer message: {self.user_text[:500]}\nThe order system did not "
                                              "respond, so the order could not be checked.", "order_system_down")
        hits = rules.check_order_rules(self.user_text, ctx.orders, self.reference, settings.refund_limit,
                                       settings.damage_window_hours)
        for oid, n in rules.repeat_contacts(self.tb.db, ids, self.tb.conversation_id, utcnow(),
                                            settings.repeat_window_days).items():
            if n >= 1:
                hits.append(rules.RuleHit("repeat_contact", oid, "medium",
                                          f"{oid} was already raised in {n} other conversation(s) within "
                                          f"{settings.repeat_window_days} days (policy 9.1)."))
        return self.rule_handover(hits) if hits else None

    # ----- step 2: answer -----
    def respond(self) -> AgentResult:
        evidence = evidence_text(self.tb.ctx, self.language)
        allowed = f"{evidence}\n{self.user_text}"
        base = [{"role": "system", "content": ANSWER_SYSTEM}, *self.history,
                {"role": "user", "content": f"EVIDENCE\n{evidence}\n\nCustomer message:\n\"\"\"\n"
                                            f"{self.user_text[:2000]}\n\"\"\"\nReturn the JSON now."}]
        messages, problem = base, ""
        for attempt in (1, 2):
            try:
                raw = self.llm.complete(messages)
            except Exception as exc:  # noqa: BLE001
                return self.error(exc)
            self.llm_calls += 1
            self.log("answer", {"attempt": attempt, "raw": _short(raw, 700)})
            try:
                ans = parse_answer(raw, self.tb.ctx, allowed)
                break
            except ValueError as exc:
                problem = str(exc).replace("\n", " ")[:300]
                if attempt == 1:
                    self.flags.append("answer_repaired")
                messages = base + [{"role": "assistant", "content": raw},
                                   {"role": "user", "content": f"That reply was invalid: {problem}. Return ONLY a "
                                                               "JSON object with the required keys."}]
        else:
            return self.hand_over("answer could not be validated",
                                  f"Customer message: {self.user_text[:500]}\nThe drafted reply failed checks: "
                                  f"{problem}", "answer_invalid")

        if ans.needs_customer_input:
            self.log("final", {"status": "needs_info"})
            return self.result(ans.answer, "needs_info", citations=ans.citations)
        if not ans.covered:                        # the evidence does not answer it: a human decides
            return self.hand_over("not answerable from policy or order data",
                                  f"Customer message: {self.user_text[:500]}\nThe available policy and order "
                                  "data did not answer the question.", "not_covered")
        self.log("final", {"status": "answered", "citations": ans.citations})
        return self.result(ans.answer, "answered", citations=ans.citations)


def run_agent(llm, toolbox: ToolBox, history: list[dict], user_text: str, max_iters: int = 3) -> AgentResult:
    run = AgentRun(llm, toolbox, history, user_text)
    return run.precheck() or run.gather(max_iters) or run.postcheck() or run.respond()
