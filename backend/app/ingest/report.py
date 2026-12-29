from collections import Counter

NOISE_FLAGS = ("spam", "empty", "acknowledgement")


def build_report(rows: list[dict]) -> dict:
    """rows need: flags, language_flag, duplicate_of, order_id."""
    total = len(rows)
    flag_counts = Counter(f for r in rows for f in r["flags"])
    real = [r for r in rows if not any(f in r["flags"] for f in NOISE_FLAGS)]
    return {
        "total_tickets": total,
        "duplicates": sum(1 for r in rows if r["duplicate_of"]),
        "unique_tickets": sum(1 for r in rows if not r["duplicate_of"]),
        "noise": {k: flag_counts.get(k, 0) for k in NOISE_FLAGS},
        "order_id_on_real_messages": {
            "total_real_messages": len(real),
            "valid_found": sum(1 for r in real if r["order_id"]),
            "reformatted_to_standard": sum(1 for r in real if "id_reformatted" in r["flags"]),
            "malformed_unrecoverable": sum(1 for r in real if "malformed_order_id" in r["flags"]),
            "none_found": sum(1 for r in real if "no_order_id" in r["flags"]),
        },
        "language": dict(Counter(r["language_flag"] for r in rows)),
        "other_fixes": {
            "signatures_removed": flag_counts.get("signature_removed", 0),
            "all_caps_messages": flag_counts.get("all_caps", 0),
            "unparseable_dates": flag_counts.get("bad_date", 0),
        },
        "flag_counts": dict(flag_counts),
    }
