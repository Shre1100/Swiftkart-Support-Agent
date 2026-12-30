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
