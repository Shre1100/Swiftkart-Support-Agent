"""Does the system escalate the tickets that need a human?  Compares three things on the labeled tickets:
  model only  : the classifier's needs_human flag (a stand-in for "the model decides")
  rules only  : the code rules (words + real order data); costs no API calls
  combined    : either one says escalate   <- what the system actually does
Run from the project root:
    python eval/eval_escalation.py --split dev --run-name e1
    python eval/eval_escalation.py --split dev --run-name e1_rules_only --no-model
The test split is locked: add --final only for the last run.
Not measured here: repeat contacts (needs conversation history) and delivery-scan timing (the synthetic
tickets' dates are independent of the orders' dates). Both are covered by unit tests instead.
"""
import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_classification import load_cleaned  # noqa: E402
from metrics import binary_pr  # noqa: E402

from app.agent.rules import check_message_rules, check_order_rules  # noqa: E402
from app.config import settings  # noqa: E402

DATA = ROOT / "data"
RESULTS = ROOT / "eval" / "results"


def run(split, llm=None, use_model=True, run_name="run") -> dict:
    labels = pd.read_csv(DATA / "labels.csv", dtype=str, keep_default_na=False)
    labels = labels[labels.split == split]
    cleaned = load_cleaned()
    orders = {r["order_id"]: r for r in pd.read_csv(DATA / "orders.csv").to_dict("records")}
    if use_model:
        from app.ingest.classify import classify_ticket
        if llm is None:
            from app.llm import default_llm
            llm = default_llm()

    rows = []
    for row in labels.itertuples():
        c = cleaned[row.ticket_id]
        text, oid = c["clean_text"], c["order_id"]
        noise = bool(c["category"])                       # spam/"thanks": handled by the cleaning rules
        hits = []
        if not noise:
            hits = check_message_rules(text) + check_order_rules(
                text, {oid: orders.get(oid)} if oid else {}, None, settings.refund_limit,
                settings.damage_window_hours)
        model_flag = None
        if use_model and not noise:
            r = classify_ticket(llm, text)
            if r.api_error:
                raise RuntimeError("API error during classification. Wait and rerun: replies are cached.")
            model_flag = r.classification.needs_human
        rows.append({"ticket_id": row.ticket_id, "text": text, "expected": row.expected_action == "escalate",
                     "rules": bool(hits), "rule_names": sorted({h.rule for h in hits}),
                     "model": model_flag, "combined": bool(hits) or bool(model_flag)})

    def score(key):
        return binary_pr([r["expected"] for r in rows], [bool(r[key]) for r in rows])

    res = {"run_name": run_name, "split": split, "use_model": use_model,
           "timestamp": datetime.now().isoformat(timespec="seconds"), "n_tickets": len(rows),
           "n_should_escalate": sum(r["expected"] for r in rows),
           "rules": score("rules"), "combined": score("combined"),
           "model": score("model") if use_model else None,
           "rule_counts": dict(Counter(n for r in rows for n in r["rule_names"])),
           "missed": [r for r in rows if r["expected"] and not r["combined"]],
           "false_alarms": [r for r in rows if r["combined"] and not r["expected"]],
           "rows": rows}
    return res


def print_summary(res: dict) -> None:
    f = lambda v: "  -  " if v is None else f"{v:5.2f}"  # noqa: E731
    print(f"\n=== {res['run_name']} | split={res['split']} | {res['n_tickets']} tickets, "
          f"{res['n_should_escalate']} should be escalated ===")
    print("\n                 precision  recall   caught  missed  false alarms")
    for name in ("model", "rules", "combined"):
        m = res[name]
        if m:
            print(f"  {name:9s}       {f(m['precision'])}    {f(m['recall'])}   {m['tp']:5d}  {m['fn']:6d}  {m['fp']:8d}")
    print(f"\nrules that fired: {res['rule_counts'] or 'none'}")
    print(f"\nescalations still missed ({len(res['missed'])}):")
    for r in res["missed"]:
        print(f"  {r['ticket_id']}: {r['text'][:110]}")
    print(f"\nfalse alarms ({len(res['false_alarms'])}):")
    for r in res["false_alarms"]:
        print(f"  {r['ticket_id']} (rules={r['rule_names']}, model={r['model']}): {r['text'][:100]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--run-name", default="run")
    ap.add_argument("--no-model", action="store_true", help="rules only: no API calls at all")
    ap.add_argument("--final", action="store_true")
    a = ap.parse_args()
    if a.split == "test" and not a.final:
        sys.exit("The test split is locked. Add --final only for the last run.")
    try:
        res = run(a.split, use_model=not a.no_model, run_name=a.run_name)
    except RuntimeError as exc:
        sys.exit(f"\nSTOPPED: {exc}")
    print_summary(res)
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"escalation_{a.split}_{a.run_name}.json"
    out.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
