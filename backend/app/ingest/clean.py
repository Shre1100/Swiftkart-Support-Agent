"""Pure cleaning functions. No database, no LLM: easy to test."""
import re
from datetime import datetime

# ---------- signatures and junk ----------
SIGNATURE_PATTERNS = [
    re.compile(r"\n+\s*regards,?\s*\n[\s\S]*$", re.I),                 # "Regards,\nName\nMob: ..."
    re.compile(r"\n+\s*sent from my (iphone|android[^\n]*|phone)\s*$", re.I),
    re.compile(r"\n+\s*get outlook for (android|ios)\s*$", re.I),
]


def strip_signatures(text: str) -> tuple[str, bool]:
    removed = False
    changed = True
    while changed:
        changed = False
        for pat in SIGNATURE_PATTERNS:
            new = pat.sub("", text)
            if new != text:
                text, removed, changed = new, True, True
    return text, removed


def normalize_text(text: str) -> str:
    """Collapse whitespace and repeated punctuation ('???' -> '?', '...' -> '.')."""
    text = re.sub(r"([!?.])\1+", r"\1", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def is_all_caps(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 8 and sum(c.isupper() for c in letters) / len(letters) > 0.8


# ---------- order ids ----------
VALID_ID = re.compile(r"(?<![A-Za-z0-9])#?\s?sk[\s-]?(\d{6})(?!\d)", re.I)
MALFORMED_ID = re.compile(r"(?<![A-Za-z0-9])sk[\s-]?(\d{1,5}|\d{7,})(?!\d)", re.I)


def extract_order_ids(text: str) -> dict:
    """Find order ids written in many ways and normalise them to SK-######.

    Returns {'ids': [canonical ids in order of appearance], 'malformed': [raw strings],
             'reformatted': bool, 'text': text with ids rewritten to the canonical form}
    """
    ids, reformatted = [], False

    def _sub(m: re.Match) -> str:
        nonlocal reformatted
        canonical = f"SK-{m.group(1)}"
        if m.group(0) != canonical:
            reformatted = True
        if canonical not in ids:
            ids.append(canonical)
        return canonical

    new_text = VALID_ID.sub(_sub, text)
    malformed = [m.group(0) for m in MALFORMED_ID.finditer(new_text)] if not ids else []
    return {"ids": ids, "malformed": malformed, "reformatted": reformatted, "text": new_text}


# ---------- dates ----------
DATE_FORMATS = ["%Y-%m-%d %H:%M", "%d/%m/%Y %I:%M %p", "%b %d, %Y", "%d-%m-%y"]


def parse_date(value: str) -> datetime | None:
    value = (value or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


# ---------- language ----------
HINGLISH_WORDS = {
    "mera", "meri", "mujhe", "nahi", "nahin", "kab", "hai", "hain", "kar", "karo", "karna", "kya",
    "aaya", "aayega", "abhi", "tak", "ka", "ki", "ke", "bhai", "chahiye", "mein", "hu", "hun", "kaise",
    "batao", "galat", "kharab", "toota", "saaman", "kahan", "gaya", "raha", "rahi", "hafte", "badlu",
}


def detect_language(text: str) -> str:
    tokens = re.findall(r"[a-z]+", text.lower())
    return "hinglish" if sum(t in HINGLISH_WORDS for t in tokens) >= 2 else "english"


def date_has_time(value: str) -> bool:
    """Formats like 'Nov 14, 2026' carry no time of day (they parse as midnight)."""
    value = (value or "").strip()
    for fmt in DATE_FORMATS[:2]:
        try:
            datetime.strptime(value, fmt)
            return True
        except ValueError:
            continue
    return False
