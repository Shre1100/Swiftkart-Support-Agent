import json


class ScriptedLLM:
    """Returns queued replies in order (the last one repeats). Records every call."""

    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def complete(self, messages):
        self.calls.append(messages)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


def good(category="delivery_delay", **over):
    d = dict(category=category, urgency="medium", sentiment="frustrated", needs_human=False,
             confidence=0.9, reason="test")
    d.update(over)
    return json.dumps(d)


class KeywordLLM:
    """A crude stand-in for the real model, only for testing plumbing."""

    RULES = [("refund", "refund_status"), ("cancel", "cancellation"), ("address", "address_change"),
             ("lost", "lost_parcel"), ("damag", "damaged_item"), ("broken", "damaged_item"),
             ("cod", "cod_payment"), ("late", "delivery_delay"), ("where", "delivery_delay")]

    def complete(self, messages):
        text = messages[-1]["content"].lower()
        for kw, cat in self.RULES:
            if kw in text:
                return good(cat)
        return good("other", needs_human=True)


class HashingEmbedder:
    """Deterministic bag-of-words embedder for tests. Not smart, but similar words -> similar vectors."""

    DIM = 512

    @staticmethod
    def _tokens(text):
        import re
        return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", text.lower())]

    def _vec(self, text):
        import hashlib
        import math
        v = [0.0] * self.DIM
        for tok in self._tokens(text):
            v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.DIM] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_passages(self, texts):
        return [self._vec(t) for t in texts]

    def embed_queries(self, texts):
        return [self._vec(t) for t in texts]


# ---------- Phase 5 helpers ----------
import json as _json  # noqa: E402


def tc(name, call_id="c1", **args):
    """One tool call, in the shape GroqLLM.chat() returns."""
    return {"id": call_id, "name": name, "arguments": _json.dumps(args)}


def turn(*calls, content=""):
    return {"content": content, "tool_calls": list(calls)}


class ScriptedChat:
    """Fake chat model: returns the queued turns in order. Records every call."""

    def __init__(self, turns):
        self.turns, self.calls = list(turns), []

    def chat(self, messages, tools):
        self.calls.append(list(messages))      # a copy: the loop keeps appending to the real list
        if not self.turns:
            raise AssertionError("model was called more times than the test scripted")
        return self.turns.pop(0)


class DictOrders:
    """Fake order system. Raises OrderSystemError for ids listed in `down`."""

    def __init__(self, orders=None, down=()):
        self.orders, self.down, self.calls = orders or {}, set(down), []

    def get(self, order_id):
        from app.agent.order_client import OrderSystemError
        self.calls.append(order_id)
        if order_id in self.down:
            raise OrderSystemError("HTTP 500")
        return self.orders.get(order_id)


def order(order_id="SK-100001", status="delayed", amount=1299, **over):
    d = dict(order_id=order_id, city="Lucknow", status=status, expected_date="2026-11-25",
             last_scan_location="Delhi Hub", last_scan_time="2026-11-22 10:00", payment_mode="prepaid",
             amount=amount)
    d.update(over)
    return d


class ScriptedAgentLLM:
    """Fake model for the two-step agent. `turns` feed chat() (gather step), `answers` feed complete()
    (answer step). An Exception in either queue is raised instead of returned."""

    def __init__(self, turns=(), answers=()):
        self.turns, self.answers = list(turns), list(answers)
        self.calls, self.answer_calls = [], []

    def chat(self, messages, tools):
        self.calls.append(list(messages))
        item = self.turns.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def complete(self, messages):
        self.answer_calls.append(list(messages))
        item = self.answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def answer_json(answer="OK.", covered=True, needs_input=False, citations=()):
    return _json.dumps({"answer": answer, "covered": covered, "needs_customer_input": needs_input,
                        "citations": list(citations)})


DONE = {"content": "", "tool_calls": []}          # the model stops calling tools (an empty reply)
