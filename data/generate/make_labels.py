"""Pick 80 tickets for hand-review and split them 30 dev / 50 test.

Run from the project root:  python data/generate/make_labels.py
Output: data/labels.csv  (YOU must review every row against the message, then set reviewed=yes)
"""
import random
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[1]
rng = random.Random(11)

tickets = pd.read_csv(DATA / "tickets_raw.csv", keep_default_na=False)
labels = pd.read_csv(DATA / "labels_auto.csv", keep_default_na=False)
df = tickets.merge(labels, on="ticket_id")

# leave out duplicates and multi-issue tickets (ambiguous for scoring)
df = df[~df.notes.str.contains("duplicate|multi_issue")]

# stratify on category + action so every kind of case is represented
df["stratum"] = df.category + "|" + df.expected_action
groups = {k: g.sample(frac=1, random_state=3).to_dict("records") for k, g in df.groupby("stratum")}
picked, ask_count = [], 0
while len(picked) < 80 and any(groups.values()):
    for k in sorted(groups):
        if groups[k] and len(picked) < 80:
            if k.endswith("ask_order_id"):
                if ask_count >= 10:      # cap "missing order id" cases at 10 of the 80
                    continue
                ask_count += 1
            picked.append(groups[k].pop())

out = pd.DataFrame(picked).sort_values(["category", "ticket_id"]).reset_index(drop=True)
# stratified split: within each expected_action, ~37.5% go to dev (30 of 80), the rest to test (50)
out["split"] = "test"
dev_idx = []
for _, g in out.groupby("expected_action"):
    dev_idx += list(g.sample(frac=1, random_state=5).index[: round(len(g) * 0.375)])
out.loc[dev_idx, "split"] = "dev"
out = out.rename(columns={"message": "message_text"})
out["reviewed"] = ""
out = out[["ticket_id", "split", "message_text", "category", "expected_action",
           "expected_order_id", "policy_section", "notes", "reviewed"]]
out.to_csv(DATA / "labels.csv", index=False, encoding="utf-8")
print(out.split.value_counts().to_dict())
print(out.category.value_counts().to_dict())
print(out.expected_action.value_counts().to_dict())
