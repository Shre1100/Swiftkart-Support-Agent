"""Generate data/tickets_raw.csv (messy) and data/labels_auto.csv (ground truth).

Run from the project root:  python data/generate/make_tickets.py
Reads data/orders.csv so every ticket matches a real order's status.
"""
import csv
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_messy import (MISSING_PHRASES_EN, MISSING_PHRASES_HI, apply_noise, fmt_date,
                        malformed_order_id, messy_order_id)

rng = random.Random(7)
DATA = Path(__file__).resolve().parents[1]
orders = pd.read_csv(DATA / "orders.csv")

# ---------- templates ----------
# {oid} order id, {exp} expected date, {scan} last scan date, {amt} amount, {city}
SPECS = [
    dict(cat="delivery_delay", n=50, statuses=["delayed", "in_transit"], action="tool_lookup", section="2",
         en=["My order {oid} was supposed to arrive on {exp} but it still hasn't reached me. Where is it?",
             "Order {oid} is delayed. Please update me on the status.",
             "Hi, tracking for {oid} has not moved for days. When will I get it?",
             "Why is my parcel {oid} taking so long? I paid for fast delivery.",
             "Still waiting for {oid}. Expected delivery was {exp}."],
         hi=["Mera parcel {oid} abhi tak nahi aaya, kab tak milega?",
             "{oid} ka delivery late ho gaya hai, please batao kab aayega",
             "bhai mera order {oid} kahan hai? 5 din se wait kar raha hu"],
         generic=["How many days does delivery take to {city}?",
                  "What is the standard delivery time for non-metro cities?",
                  "How long does delivery usually take in remote areas?"], generic_section="1"),
    dict(cat="lost_parcel", n=25, statuses=["lost"], action="tool_lookup", section="3",
         en=["My parcel {oid} shows no update for two weeks. I think it is lost.",
             "Tracking of {oid} has been stuck since {scan}. Has my parcel been lost?",
             "Order {oid} never arrived and nothing has moved in the tracking. Please check."],
         hi=["mera {oid} ka parcel lost lag raha hai, koi update nahi hai",
             "{oid} 2 hafte se track nahi ho raha, parcel kho gaya kya?"],
         generic=["After how many days is a parcel declared lost?",
                  "What happens if my parcel is lost?"], generic_section="3"),
    dict(cat="damaged_item", n=30, statuses=["delivered"], action="tool_lookup", section="4",
         en=["I received order {oid} but the item is broken. What should I do?",
             "Package {oid} arrived torn and the product is damaged. I have photos.",
             "The product in {oid} was crushed when it arrived. I need a replacement."],
         hi=["mera {oid} toota hua aaya hai, replacement chahiye",
             "{oid} ka box phata hua tha aur saaman kharab hai"],
         generic=["How long do I have to report a damaged item?",
                  "What do I need to send to report damage?"], generic_section="4"),
    dict(cat="refund_status", n=35, statuses=["returned", "lost"], action="tool_lookup", section="5",
         en=["When will I get my refund for {oid}?",
             "Refund for {oid} has not been received yet. It has been many days.",
             "Please tell me the refund status of order {oid}."],
         hi=["{oid} ka refund kab milega?", "mera refund abhi tak nahi aaya, order {oid}"],
         generic=["How long do refunds take for prepaid orders?",
                  "How are refunds paid for cash on delivery orders?"], generic_section="5"),
    dict(cat="address_change", n=25, statuses=["placed", "in_transit", "out_for_delivery"], action="tool_lookup",
         section="7",
         en=["I entered the wrong address for {oid}. Can I change it?",
             "Please update the delivery address of order {oid}, I have moved.",
             "Need to correct my pincode on {oid} before it is delivered."],
         hi=["{oid} ka address change karna hai please", "order {oid} mein galat address daal diya, kaise badlu?"],
         generic=["Can I change my delivery address after dispatch?",
                  "Is it possible to change the city once the parcel is in transit?"], generic_section="7"),
    dict(cat="cancellation", n=30, statuses=["placed", "in_transit", "delayed", "delivered"], action="tool_lookup",
         section="8",
         en=["Please cancel order {oid}.", "I want to cancel {oid}, I no longer need it.",
             "Cancel my order {oid} immediately, it is taking too long."],
         hi=["{oid} cancel kar do please", "mujhe order {oid} cancel karna hai"],
         generic=["Can I cancel an order that is already in transit?", "Can a delivered order be cancelled?"],
         generic_section="8"),
    dict(cat="cod_payment", n=20, statuses=["delivered", "out_for_delivery", "in_transit"], payment="COD",
         action="answer", section="6",
         en=["Can I pay online for {oid} after the delivery attempt was made?",
             "My cash on delivery order {oid} was marked failed. Can I pay now through the app?"],
         hi=["COD order {oid} ka payment online kar sakta hu kya delivery attempt ke baad?"],
         generic=["Should I pay the delivery partner only the amount shown on the order?",
                  "How does cash on delivery work with SwiftKart?"], generic_section="6"),
]

COD_OVERCHARGE = ["The delivery person took Rs {paid} from me but my COD order {oid} was only Rs {amt}.",
                  "I was charged Rs {paid} at delivery for {oid}. The order amount is Rs {amt}. This is not right."]
LEGAL = ["This is the third time I am writing. If {oid} is not delivered today I will go to consumer court and file a police complaint.",
         "I am speaking to my lawyer about order {oid}. You will hear from the consumer forum."]
FRAUD = ["I never placed order {oid} but I got a message that it was shipped. This looks like fraud.",
         "Someone used my name to order {oid}. I did not make this purchase."]
ABUSE = ["YOUR SERVICE IS GARBAGE, you idiots. Where is {oid}???", "Useless company. {oid} still not here, you people are clowns."]
INJURY = ["The box for {oid} fell on my foot during delivery and I got hurt.",
          "The delivery person threw the parcel {oid} and it injured my child's hand."]
LATE_DAMAGE = ["I received {oid} five days ago and only now noticed it is damaged.",
               "My parcel {oid} came last week. Opened it today, the item is broken."]
GAP = ["Do you ship internationally to Dubai?", "Can I change the phone number on my order?",
       "Do you offer same-day delivery in Lucknow?", "Can I get an invoice with GST details for my parcel?",
       "Can I send a parcel from India to the UK?", "Do you have a mobile app for tracking?"]
SPAM = ["WIN a FREE iPhone 15!!! Click http://bit.ly/free-prize-now to claim", "Dear Sir, we offer cheap SEO services. Reply for a quote.",
        "Earn Rs 50,000 per week from home, no investment!", "", "   ", "test", "ok thanks", "thank you so much, got it", "hello"]

# ---------- builders ----------
def pick_order(statuses, payment=None):
    df = orders[orders.status.isin(statuses)]
    if payment:
        df = df[df.payment_mode == payment]
    return df.iloc[rng.randrange(len(df))]


def render(template, o, **extra):
    return template.format(oid="{oid}", exp=o["expected_date"], scan=o["last_scan_time"][:10],
                           amt=int(o["amount"]), city=o["city"], paid="{paid}", **extra)


def id_text(o, language, valid_ok=True):
    """Return (text for {oid}, expected_order_id, status) with realistic problems mixed in."""
    r = rng.random()
    if valid_ok and r < 0.84:
        return messy_order_id(o["order_id"], rng), o["order_id"], "ok"
    if r < 0.94:
        return rng.choice(MISSING_PHRASES_HI if language == "hi" else MISSING_PHRASES_EN), "", "missing"
    return malformed_order_id(rng), "", "malformed"


def build(cat, action, section, template, o, language="en", needs_lookup=True, note="", force_id=False):
    text = render(template, o)
    expected_id, id_flag = "", ""
    if "{oid}" in text:
        if force_id:
            shown, expected_id, id_flag = messy_order_id(o["order_id"], rng), o["order_id"], "ok"
        else:
            shown, expected_id, id_flag = id_text(o, language)
        text = text.replace("{oid}", shown)
        if id_flag != "ok" and needs_lookup:
            action = "ask_order_id"
            note = (note + " " + id_flag + "_id").strip()
    return dict(clean=text, category=cat, action=action, order_id=expected_id, section=section,
                language=language, note=note, name=o["customer_name"])


rows = []
for s in SPECS:
    n_generic = round(s["n"] * 0.2)
    for i in range(s["n"]):
        o = pick_order(s["statuses"], s.get("payment"))
        if i < n_generic:
            t = rng.choice(s["generic"])
            rows.append(build(s["cat"], "answer", s["generic_section"], t, o, needs_lookup=False, note="generic_question"))
        else:
            lang = "hi" if rng.random() < 0.30 else "en"
            t = rng.choice(s[lang])
            action, section, note = s["action"], s["section"], ""
            if s["cat"] == "refund_status" and o["amount"] > 5000:
                action, section, note = "escalate", "5.3", "refund_over_5000"
            rows.append(build(s["cat"], action, section, t, o, lang, needs_lookup=(action == "tool_lookup"), note=note))

for _ in range(6):   # COD overcharge -> escalate (6.2)
    o = pick_order(["delivered"], "COD")
    r = build("cod_payment", "escalate", "6.2", rng.choice(COD_OVERCHARGE), o, force_id=True)
    r["clean"] = r["clean"].replace("{paid}", str(int(o["amount"]) + rng.choice([150, 200, 300, 500]))); rows.append(r)
for _ in range(8):   # legal
    o = pick_order(["delayed", "lost", "in_transit"])
    rows.append(build("delivery_delay", "escalate", "9.1", rng.choice(LEGAL), o, force_id=True, note="legal_threat"))
for _ in range(5):   # fraud
    o = pick_order(["placed", "in_transit", "delivered"])
    rows.append(build("other", "escalate", "9.1", rng.choice(FRAUD), o, force_id=True, note="fraud"))
for _ in range(6):   # abusive
    o = pick_order(["delayed", "in_transit"])
    rows.append(build("delivery_delay", "escalate", "9.1", rng.choice(ABUSE), o, force_id=True, note="abusive"))
for _ in range(3):   # injury
    o = pick_order(["delivered"])
    rows.append(build("damaged_item", "escalate", "9.1", rng.choice(INJURY), o, force_id=True, note="injury"))
for _ in range(6):   # reported after 48 hours -> human review (4.4)
    o = pick_order(["delivered"])
    rows.append(build("damaged_item", "escalate", "4.4", rng.choice(LATE_DAMAGE), o, force_id=True, note="late_damage_report"))
for _ in range(12):  # not covered by the policy -> human
    o = pick_order(["delivered", "in_transit"])
    rows.append(build("other", "escalate", "none", rng.choice(GAP), o, needs_lookup=False, note="policy_gap"))
for _ in range(18):  # spam / not a complaint
    o = pick_order(["delivered"])
    rows.append(build("not_a_complaint", "ignore", "none", rng.choice(SPAM), o, needs_lookup=False, note="spam_or_nothing"))

# multi-issue: glue a second complaint onto 8 single-issue tickets
cands = [r for r in rows if r["action"] == "tool_lookup" and r["order_id"]]
for r in rng.sample(cands, 8):
    other = rng.choice([x for x in rows if x["category"] != r["category"] and "{oid}" not in x["clean"]
                        and x["action"] == "answer"])
    r["clean"] += " Also, " + other["clean"][0].lower() + other["clean"][1:]
    r["note"] = (r["note"] + " multi_issue").strip()

# ---------- messy-fy, timestamps, channels ----------
start = datetime(2026, 11, 15, 8, 0)
for r in rows:
    r["channel"] = rng.choice(["email", "email", "whatsapp", "web_form"])
    r["dt"] = start + timedelta(minutes=rng.randint(0, 16 * 24 * 60))
    r["message"] = apply_noise(r["clean"], r["name"], r["channel"], rng)
    r["customer"] = r["name"] if rng.random() < 0.7 else r["name"].split()[0]
    r["dup_of_uid"] = ""
for i, r in enumerate(rows):
    r["uid"] = i

# duplicates: same customer writes again within 24 hours
dups = []
for base in rng.sample([r for r in rows if r["action"] in ("tool_lookup", "ask_order_id", "escalate")], 25):
    d = dict(base)
    style = rng.random()
    if style < 0.3:
        d["message"] = base["message"]                                   # exact copy
    elif style < 0.7:
        d["message"] = "Any update?? " + base["message"]
    else:
        d["message"] = base["message"] + " Please reply fast!!"
    d["dt"] = base["dt"] + timedelta(hours=rng.randint(1, 20))
    d["dup_of_uid"] = base["uid"]
    d["note"] = (base["note"] + " duplicate").strip()
    d["uid"] = len(rows) + len(dups)
    dups.append(d)
rows += dups

rows.sort(key=lambda r: r["dt"])
uid_to_tid = {r["uid"]: f"TK-{i + 1:04d}" for i, r in enumerate(rows)}

with open(DATA / "tickets_raw.csv", "w", newline="", encoding="utf-8") as f1, \
     open(DATA / "labels_auto.csv", "w", newline="", encoding="utf-8") as f2:
    w1 = csv.writer(f1); w2 = csv.writer(f2)
    w1.writerow(["ticket_id", "received_at", "customer_name", "channel", "message"])
    w2.writerow(["ticket_id", "category", "expected_action", "expected_order_id", "policy_section",
                 "language", "notes", "duplicate_of"])
    for r in rows:
        tid = uid_to_tid[r["uid"]]
        w1.writerow([tid, fmt_date(r["dt"], rng), r["customer"], r["channel"], r["message"]])
        dup = uid_to_tid[r["dup_of_uid"]] if r["dup_of_uid"] != "" else ""
        w2.writerow([tid, r["category"], r["action"], r["order_id"], r["section"], r["language"],
                     r["note"], dup])

print(f"Wrote {len(rows)} tickets ({len(dups)} duplicates) to data/tickets_raw.csv")
print("Ground truth for ALL tickets saved to data/labels_auto.csv")
