"""Generate data/orders.csv: ~200 synthetic SwiftKart orders (deterministic)."""
import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

random.seed(42)
TODAY = date(2026, 12, 1)  # fixed "today" so the data is reproducible

FIRST = ["Aarav", "Vivaan", "Aditya", "Ishaan", "Rohan", "Karan", "Rahul", "Amit", "Neha", "Priya",
         "Anjali", "Pooja", "Sneha", "Kavya", "Riya", "Meera", "Sana", "Zoya", "Imran", "Farhan",
         "Arjun", "Nikhil", "Sakshi", "Divya", "Tanvi", "Harsh", "Manish", "Deepak", "Ritu", "Swati"]
LAST = ["Sharma", "Verma", "Gupta", "Singh", "Yadav", "Mishra", "Khan", "Patel", "Reddy", "Iyer",
        "Nair", "Das", "Joshi", "Kapoor", "Mehta", "Pandey", "Tiwari", "Ansari", "Chauhan", "Bose"]
METRO = ["Delhi", "Mumbai", "Bengaluru", "Chennai", "Kolkata", "Hyderabad", "Pune", "Noida", "Gurgaon"]
OTHER = ["Lucknow", "Kanpur", "Patna", "Jaipur", "Indore", "Bhopal", "Nagpur", "Varanasi", "Dehradun", "Ranchi"]
HUBS = ["Delhi Hub", "Gurgaon Hub", "Lucknow Hub", "Mumbai Hub", "Bengaluru Hub", "Kolkata Hub", "Jaipur Hub"]

STATUSES = ["delivered", "in_transit", "out_for_delivery", "delayed", "lost", "placed", "returned"]
WEIGHTS = [38, 22, 8, 14, 4, 8, 6]


def make_order(i: int) -> dict:
    status = random.choices(STATUSES, WEIGHTS)[0]
    city = random.choice(METRO + OTHER)
    placed = TODAY - timedelta(days=random.randint(2, 20))
    expected = placed + timedelta(days=random.randint(2, 6))

    if status == "delivered":
        scan_time = datetime.combine(min(expected + timedelta(days=random.randint(-1, 1)), TODAY), datetime.min.time())
        loc = city
    elif status == "delayed":
        expected = TODAY - timedelta(days=random.randint(3, 10))
        scan_time = datetime.combine(expected - timedelta(days=random.randint(1, 4)), datetime.min.time())
        loc = random.choice(HUBS)
    elif status == "lost":
        expected = TODAY - timedelta(days=random.randint(10, 18))
        scan_time = datetime.combine(expected - timedelta(days=random.randint(3, 6)), datetime.min.time())
        loc = random.choice(HUBS)
    elif status == "placed":
        expected = TODAY + timedelta(days=random.randint(3, 6))
        scan_time = datetime.combine(TODAY - timedelta(days=random.randint(0, 1)), datetime.min.time())
        loc = "Seller warehouse"
    elif status == "returned":
        scan_time = datetime.combine(TODAY - timedelta(days=random.randint(1, 5)), datetime.min.time())
        loc = random.choice(HUBS)
    else:  # in_transit / out_for_delivery
        expected = TODAY + timedelta(days=random.randint(0, 3))
        scan_time = datetime.combine(TODAY - timedelta(days=random.randint(0, 2)), datetime.min.time())
        loc = city if status == "out_for_delivery" else random.choice(HUBS)

    scan_time = scan_time.replace(hour=random.randint(7, 21), minute=random.choice([0, 10, 25, 40, 55]))
    return {
        "order_id": f"SK-{100000 + i}",
        "customer_name": f"{random.choice(FIRST)} {random.choice(LAST)}",
        "city": city,
        "status": status,
        "expected_date": expected.isoformat(),
        "last_scan_location": loc,
        "last_scan_time": scan_time.strftime("%Y-%m-%d %H:%M"),
        "amount": random.choice([199, 349, 499, 799, 1299, 1999, 2999, 4499, 6999, 9999]),
        "payment_mode": random.choices(["prepaid", "COD"], [65, 35])[0],
    }


if __name__ == "__main__":
    rows = [make_order(i) for i in range(1, 201)]
    out = Path(__file__).resolve().parents[1] / "orders.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} orders to {out}")
