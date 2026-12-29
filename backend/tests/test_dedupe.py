from datetime import datetime, timedelta

from app.ingest.dedupe import mark_duplicates

T0 = datetime(2026, 11, 20, 10, 0)


def row(tid, text, order_id="SK-100001", customer="aarav sharma", hours=0):
    return {"ticket_id": tid, "clean_text": text, "order_id": order_id, "customer_key": customer,
            "received_at": T0 + timedelta(hours=hours), "flags": [], "duplicate_of": None}


def test_exact_copy_same_customer_is_duplicate():
    rows = [row("A", "Where is SK-100001?"), row("B", "Where is SK-100001?", hours=3)]
    mark_duplicates(rows)
    assert rows[1]["duplicate_of"] == "A" and "duplicate" in rows[1]["flags"]
    assert rows[0]["duplicate_of"] is None


def test_prefix_added_is_near_duplicate():
    rows = [row("A", "Where is SK-100001?"), row("B", "Any update? Where is SK-100001?", hours=5)]
    mark_duplicates(rows)
    assert rows[1]["duplicate_of"] == "A"


def test_different_customer_is_not_duplicate():
    rows = [row("A", "Where is SK-100001?"), row("B", "Where is SK-100001?", customer="neha", hours=1)]
    mark_duplicates(rows)
    assert rows[1]["duplicate_of"] is None


def test_after_24_hours_is_not_duplicate():
    rows = [row("A", "Where is SK-100001?"), row("B", "Where is SK-100001?", hours=30)]
    mark_duplicates(rows)
    assert rows[1]["duplicate_of"] is None


def test_different_order_ids_are_not_duplicates():
    rows = [row("A", "Where is SK-100001?"), row("B", "Where is SK-100002?", order_id="SK-100002", hours=1)]
    mark_duplicates(rows)
    assert rows[1]["duplicate_of"] is None


def test_unrelated_messages_without_ids_are_not_duplicates():
    rows = [row("A", "Can I change my address?", order_id=None),
            row("B", "How long do refunds take for prepaid orders?", order_id=None, hours=2)]
    mark_duplicates(rows)
    assert rows[1]["duplicate_of"] is None


def test_date_only_ticket_uses_calendar_days():
    a = row("A", "Where is SK-100001?")
    b = row("B", "Where is SK-100001?", hours=27)      # 27h later by the clock...
    a["date_only"] = True                              # ...but A has no time of day
    mark_duplicates([a, b])
    assert b["duplicate_of"] == "A"
