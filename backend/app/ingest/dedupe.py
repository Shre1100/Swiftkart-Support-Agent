"""Duplicate detection. A repeat counts only if it comes from the same customer within 24 hours."""
import hashlib
from datetime import timedelta

from rapidfuzz import fuzz

WINDOW = timedelta(hours=24)
SIM_WITH_ID = 85       # same order id: wording may differ
SIM_WITHOUT_ID = 92    # no order id: must be almost identical


def _hash(text: str) -> str:
    return hashlib.sha1(text.lower().encode()).hexdigest()


def is_duplicate(new: dict, canonical: dict) -> bool:
    if new["customer_key"] != canonical["customer_key"]:
        return False
    if not new["received_at"] or not canonical["received_at"]:
        return False
    if new.get("date_only") or canonical.get("date_only"):
        # no time of day on at least one ticket: allow same or adjacent calendar day
        if abs((new["received_at"].date() - canonical["received_at"].date()).days) > 1:
            return False
    elif abs(new["received_at"] - canonical["received_at"]) > WINDOW:
        return False
    if _hash(new["clean_text"]) == _hash(canonical["clean_text"]):
        return True
    sim = fuzz.token_set_ratio(new["clean_text"], canonical["clean_text"])
    if new["order_id"] and new["order_id"] == canonical["order_id"]:
        return sim >= SIM_WITH_ID
    if not new["order_id"] and not canonical["order_id"]:
        return sim >= SIM_WITHOUT_ID
    return False


def mark_duplicates(rows: list[dict]) -> None:
    """Rows must be sorted by time. Sets row['duplicate_of'] to the first ticket it repeats."""
    canonicals: list[dict] = []
    for row in rows:
        row["duplicate_of"] = None
        for c in canonicals:
            if is_duplicate(row, c):
                row["duplicate_of"] = c["ticket_id"]
                row["flags"].append("duplicate")
                break
        else:
            canonicals.append(row)
