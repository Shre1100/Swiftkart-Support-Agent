"""Escalation and safety rules that run in CODE, whatever the model says.
Words first (no model call needed), then rules that need real order data, then repeat contacts,
and finally a check that a drafted reply does not invent numbers or promises."""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest.clean import extract_order_ids
from app.models import Message

PRIORITY_RANK = {"low": 1, "medium": 2, "high": 3}


@dataclass(frozen=True)
class RuleHit:
    rule: str        # short name, e.g. "legal_threat"
    detail: str      # what matched (a phrase or an order id)
    priority: str
    note: str        # one sentence for the human agent


def _norm(text: str) -> str:
    t = text.lower().replace("\u2019", "'").replace("\u202f", " ").replace("\u00a0", " ")
    return re.sub(r"[\u2010-\u2015\u2212]", "-", t)


# ---------------------------------------------------------------- 1. word rules (policy 9.1)
LEGAL = re.compile(r"consumer (court|forum|commission|complaint)|legal (action|notice|case|steps)|"
                   r"\b(lawyers?|advocate|vakeel|vakil|sue|sued|suing|fir|ncdrc)\b|cyber ?cell|"
                   r"\b(to|in|into|before) (the )?court\b(?!\s*(road|rd|street|st|lane|colony|nagar|marg|complex|campus|area|gate))|"
                   r"court (case|notice|order|summons)|court (mein|me)\b|"
                   r"police (complaint|case|report)|(to|call|inform|involve|calling|informing) (the )?police")
INJURY = re.compile(r"\b(injur\w*|bleed\w*|wound\w*|bruis\w*|fractur\w*|stitches|hospitali[sz]\w*)\b|"
                    r"\b(got|get|was|were|been|is|are) hurt\b|"
                    r"\bhurt (my|his|her|our) (hand|foot|leg|finger|arm|head|back|eye|child|kid|son|daughter)|"
                    r"(rushed|went|taken|admitted) to (the )?(hospital|er|doctor)|fell on (my|me|his|her|our)")
FRAUD = re.compile(r"\bfraud\w*|\bscam\w*|never (ordered|placed|bought|made)|"
                   r"did ?n[o']?t (order|place|buy|purchase)|did not (order|place|buy|purchase|make)|"
                   r"not (ordered|placed) (by me|this)|unauthori[sz]ed|someone (else )?(ordered|used my)|hacked|"
                   r"order nahi kiya|nahi mangaya")
ABUSE = re.compile(r"\b(idiots?|stupid|moron\w*|useless|pathetic|worthless|garbage|trash|scumbags?|clowns?|"
                   r"incompetent|crap\w*|shit\w*|fuck\w*|bastards?|bakwas|bekaar|bekar|ghatiya|harami|"
                   r"kamin[ae]|bewakoof)\b")
SELF_REFERENCE = re.compile(r"\b(i am|i'm|im|i was|i feel like|main)\b[^.!?]{0,20}$")   # "I am such an idiot"

WORD_RULES = [
    ("legal_threat", LEGAL, "high", "Customer mentions legal action, a court, the police or a lawyer (policy 9.1)."),
    ("injury", INJURY, "high", "Customer mentions an injury or safety problem (policy 9.1)."),
    ("fraud", FRAUD, "high", "Customer reports fraud or an order they did not place (policy 9.1)."),
    ("abusive_language", ABUSE, "high", "Customer uses abusive language (policy 9.1)."),
]


def check_message_rules(text: str) -> list[RuleHit]:
    t = _norm(text)
    hits = []
    for name, pattern, priority, note in WORD_RULES:
        for m in pattern.finditer(t):
            if name == "abusive_language" and SELF_REFERENCE.search(t[max(0, m.start() - 25):m.start()]):
                continue                       # the customer is insulting themselves, not us
            hits.append(RuleHit(name, m.group(0), priority, note))
            break
    return hits


# ---------------------------------------------------------------- 2. rules that need order data
REFUND = re.compile(r"refund|money back|reimburs|chargeback|pais[ae] (wapas|vapas)")
DAMAGE = re.compile(r"damag|broken|\bbroke\b|crack|\btorn\b|crushed|shatter|smashed|kharab|toota|\btuta\b|phata")
CHARGE = re.compile(r"charged|\bcharge\b|\btook\b|collected|demanded|asked for|taken from|vasool|wasool|liye|liya")
MORE = re.compile(r"\bextra\b|more than|additional|excess|over ?charg|zyada|jyada|adhik")
LATE_N = re.compile(r"(\d+)\s*(?:days?|din)\s*(?:ago|back|pehle|before)")
LATE_WORDS = re.compile(r"last week|few days|couple of days|weeks? ago|hafte|hafta")
ORDER_ID_TEXT = re.compile(r"#?\s?sk[\s-]?\d+")


def _numbers(t: str) -> list[float]:
    t = ORDER_ID_TEXT.sub(" ", t)
    return [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", t) if len(n.replace(",", "")) >= 2]


def _charged_more(t: str, amount: float) -> bool:
    if not CHARGE.search(t):
        return False
    return bool(MORE.search(t)) or any(n > amount for n in _numbers(t))


def _late_text(t: str) -> bool:
    m = LATE_N.search(t)
    return bool(LATE_WORDS.search(t)) or bool(m and int(m.group(1)) >= 3)


def detect_intents(text: str) -> set[str]:
    t = _norm(text)
    intents = set()
    if REFUND.search(t):
        intents.add("refund")
    if DAMAGE.search(t):
        intents.add("damage")
    if CHARGE.search(t) and (MORE.search(t) or _numbers(t)):
        intents.add("charge")
    return intents


def check_order_rules(text: str, orders: dict, reference: datetime | None, refund_limit: float = 5000,
                      damage_window_hours: int = 48) -> list[RuleHit]:
    """orders: {order_id: order dict, or None if not found}. reference: 'now' for damage timing, or None to
    use only the words in the message."""
    t = _norm(text)
    intents = detect_intents(t)
    hits = []
    for oid, o in orders.items():
        if not o:
            continue
        amount = float(o["amount"])
        if "refund" in intents and amount > refund_limit:
            hits.append(RuleHit("refund_over_limit", oid, "medium",
                                f"Refund asked on {oid}; the order amount Rs. {amount:,.0f} is above "
                                f"Rs. {refund_limit:,.0f}, so a human must approve it (policy 5.3)."))
        if o.get("payment_mode") == "COD" and _charged_more(t, amount):
            hits.append(RuleHit("cod_overcharge", oid, "high",
                                f"Customer says they were charged more than the COD amount Rs. {amount:,.0f} "
                                f"on {oid} (policy 6.2)."))
        if "damage" in intents:
            late = _late_text(t)
            if not late and reference is not None and o.get("status") == "delivered":
                try:
                    scanned = datetime.strptime(o["last_scan_time"], "%Y-%m-%d %H:%M")
                    late = reference - scanned > timedelta(hours=damage_window_hours)
                except (KeyError, ValueError):
                    pass
            if late:
                hits.append(RuleHit("late_damage_report", oid, "medium",
                                    f"Damage reported more than {damage_window_hours} hours after delivery of "
                                    f"{oid}; a human reviews case by case (policy 4.4)."))
    return hits


# ---------------------------------------------------------------- 3. repeat contacts
def repeat_contacts(db: Session, order_ids, exclude_conversation_id: int | None, now: datetime,
                    window_days: int = 7) -> dict[str, int]:
    """How many OTHER conversations in the window mention each order id."""
    if not order_ids:
        return {}
    rows = db.execute(select(Message.conversation_id, Message.content).where(
        Message.role == "user", Message.created_at >= now - timedelta(days=window_days),
        Message.conversation_id != (exclude_conversation_id or -1))).all()
    seen: dict[str, set] = {oid: set() for oid in order_ids}
    for conv_id, content in rows:
        for oid in extract_order_ids(content)["ids"]:
            if oid in seen:
                seen[oid].add(conv_id)
    return {oid: len(convs) for oid, convs in seen.items()}


# ---------------------------------------------------------------- 4. check a drafted reply
PROMISES = ["guarantee", "promise", "working to", "working on", "as soon as possible", "very soon",
            "shortly", "compensat", "free of charge", "soon", "keep you updated", "keep you posted",
            "update you", "get back to you", "follow up", "we are tracking", "tracking it", "looking into",
            "we will", "we'll", "i will", "i'll", "rest assured"]
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?(?:-\d[\d,]*)?")
# Written-out numbers of 10 or more are turned into digits, so "thirty days" is checked like "30 days".
NUMBER_WORDS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
                "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
                "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100}
NUMBER_WORD_RE = re.compile(r"\b(" + "|".join(NUMBER_WORDS) + r")\b")


def check_reply(reply: str, allowed_text: str) -> list[str]:
    """Return problems: numbers, dates or promises in the reply that are not in the evidence."""
    r, ev = _norm(reply), _norm(allowed_text)
    r = NUMBER_WORD_RE.sub(lambda m: str(NUMBER_WORDS[m.group(1)]), r)
    ev_plain = ev.replace(",", "")          # "5,000" and "5000" count as the same number

    def in_evidence(tok: str) -> bool:      # whole numbers only: "10" must not match inside "100008"
        return re.search(r"(?<![\d.])" + re.escape(tok.replace(",", "")) + r"(?!\d)", ev_plain) is not None

    problems = []
    bad_numbers = []
    for tok in NUMBER.findall(r):
        tok = tok.rstrip(",.")
        if (len(re.sub(r"\D", "", tok)) >= 2 or "-" in tok) and not in_evidence(tok) and tok not in bad_numbers:
            bad_numbers.append(tok)
    if bad_numbers:
        problems.append(f"numbers or dates that are not in the evidence: {bad_numbers}")
    bad_promises = [p for p in PROMISES if re.search(r"\b" + re.escape(p), r) and p not in ev]
    if bad_promises:
        problems.append(f"commitments that are not in the evidence: {bad_promises}")
    return problems
