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
