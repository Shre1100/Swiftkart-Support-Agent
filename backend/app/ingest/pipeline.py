"""Raw ticket dicts -> cleaned ticket dicts + cleaning report. Pure functions, no DB."""
from datetime import date

from app.ingest.clean import (date_has_time, detect_language, extract_order_ids, is_all_caps, normalize_text,
                              parse_date, strip_signatures)
from app.ingest.dedupe import mark_duplicates
from app.ingest.report import build_report
from app.ingest.spam import detect_noise


def clean_one(raw: dict) -> dict:
    flags: list[str] = []
    text = raw.get("message") or ""

    text, had_signature = strip_signatures(text)
    if had_signature:
        flags.append("signature_removed")
    if is_all_caps(text):
        flags.append("all_caps")

    found = extract_order_ids(text)
    order_id = found["ids"][0] if found["ids"] else None
    if found["reformatted"]:
        flags.append("id_reformatted")
    if len(found["ids"]) > 1:
        flags.append("multiple_order_ids")
    if not order_id:
        flags.append("malformed_order_id" if found["malformed"] else "no_order_id")

    clean_text = normalize_text(found["text"])
    received_at = parse_date(raw.get("received_at", ""))
    if received_at is None:
        flags.append("bad_date")

    language = detect_language(clean_text)
    if language == "hinglish":
        flags.append("hinglish")

    row = {
        "ticket_id": raw["ticket_id"],
        "customer_name": raw.get("customer_name", ""),
        "customer_key": (raw.get("customer_name") or "").strip().lower(),
        "clean_text": clean_text,
        "order_id": order_id,
        "received_at": received_at,
        "date_only": received_at is not None and not date_has_time(raw.get("received_at", "")),
        "language_flag": language,
        "flags": flags,
        "duplicate_of": None,
        "category": None,
        "needs_human": False,
        "confidence": None,
        "reason": None,
    }

    noise = detect_noise(clean_text)
    if noise:
        flags.append(noise)
        row.update(category="not_a_complaint", confidence=1.0, reason=f"rule: {noise}")
    return row


def process_tickets(raw_rows: list[dict]) -> tuple[list[dict], dict]:
    cleaned = [clean_one(r) for r in raw_rows]
    # Oldest first. Some dates have no time of day, so sort by calendar day and then by ticket id
    # (ids grow with arrival order). Tickets with unparseable dates go last.
    cleaned.sort(key=lambda r: (r["received_at"] is None,
                                r["received_at"].date() if r["received_at"] else date.min,
                                r["ticket_id"]))
    mark_duplicates(cleaned)
    return cleaned, build_report(cleaned)
