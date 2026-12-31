"""The agent loop: ask the model, run the tools it asks for, repeat (at most max_iters times)."""
import json
from dataclasses import dataclass, field

from app.agent.agent_prompt import AGENT_SYSTEM, NUDGE
from app.agent.tools import ToolBox, to_json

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


def _short(value, limit=1500):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text[:limit]


def run_agent(llm, toolbox: ToolBox, history: list[dict], user_text: str, max_iters: int = 4) -> AgentResult:
    toolbox.ctx.register_user_text(*[m["content"] for m in history if m["role"] == "user"], user_text)
    messages = [{"role": "system", "content": AGENT_SYSTEM}, *history, {"role": "user", "content": user_text}]
    steps, flags, llm_calls = [], [], 0

    def log(kind, payload):
        steps.append({"step": len(steps) + 1, "kind": kind, "payload": payload})

    def hand_over(reason, summary, flag):
        esc_id = toolbox.escalate(reason, summary, "high")
        flags.append(flag)
        log("final", {"status": "escalated", "reason": reason, "escalation_id": esc_id})
        return AgentResult(HANDOFF.format(id=esc_id), "escalated", escalation_id=esc_id, flags=flags,
                           llm_calls=llm_calls, steps=steps)

    for _ in range(max_iters):
        try:
            resp = llm.chat(messages, toolbox.specs())
        except Exception as exc:  # noqa: BLE001   (rate limit, outage...)
            log("final", {"status": "error", "error": type(exc).__name__})
            return AgentResult(ERROR_REPLY, "error", flags=flags + ["llm_unavailable"], llm_calls=llm_calls,
                               steps=steps, api_error=True)
        llm_calls += 1
        calls = resp["tool_calls"]
        log("llm", {"content": _short(resp["content"], 500), "tool_calls": [c["name"] for c in calls]})

        if not calls:                                   # plain text instead of a tool call: push back once
            if "plain_text_reply" not in flags:
                flags.append("plain_text_reply")
            messages += [{"role": "assistant", "content": resp["content"] or ""},
                         {"role": "user", "content": NUDGE}]
            continue

        messages.append({"role": "assistant", "content": resp["content"] or None, "tool_calls": [
            {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
            for c in calls]})
        for c in calls:
            log("tool_call", {"name": c["name"], "arguments": _short(c["arguments"], 800)})
            result = toolbox.execute(c["name"], c["arguments"])
            log("tool_result", {"name": c["name"], "ok": result.ok, "data": _short(result.data, 800)})
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": to_json(result.data)})

            if result.terminal == "final":
                p = result.payload
                log("final", {"status": "answered", "citations": p["citations"]})
                return AgentResult(p["answer"], "needs_info" if p["needs_customer_input"] else "answered",
                                   citations=p["citations"], flags=flags, llm_calls=llm_calls, steps=steps)
            if result.terminal == "escalated":
                esc_id = result.payload["escalation_id"]
                log("final", {"status": "escalated", "escalation_id": esc_id})
                return AgentResult(HANDOFF.format(id=esc_id), "escalated", escalation_id=esc_id, flags=flags,
                                   llm_calls=llm_calls, steps=steps)
            if result.kind == "order_system_down":      # retried once already: do not let the model guess
                return hand_over("order system unavailable",
                                 f"Customer message: {user_text[:500]}\nThe order system did not respond, so "
                                 "the order could not be checked.", "order_system_down")

    return hand_over("agent did not finish", f"Customer message: {user_text[:500]}\nThe agent used all "
                     f"{max_iters} steps without a final answer.", "loop_limit")
