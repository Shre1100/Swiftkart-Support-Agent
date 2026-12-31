"""Measure classification accuracy on the labeled tickets.

Run from the project root:
    python eval/eval_classification.py --split dev --run-name baseline_v1
The test split is locked: you must add --final, and you should only do that at the very end.
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from metrics import accuracy, binary_pr, confusion, per_class  # noqa: E402

from app.agent.prompts import CLASSIFY_PROMPT_VERSION  # noqa: E402
from app.ingest.classify import classify_ticket  # noqa: E402
from app.ingest.pipeline import process_tickets  # noqa: E402
from app.schemas import CATEGORIES  # noqa: E402

DATA = ROOT / "data"
RESULTS = ROOT / "eval" / "results"


def load_cleaned() -> dict:
    raw = pd.read_csv(DATA / "tickets_raw.csv", dtype=str, keep_default_na=False).to_dict("records")
    cleaned, _ = process_tickets(raw)
    return {c["ticket_id"]: c for c in cleaned}


def run(split: str, llm, workers: int = 2, run_name: str = "run", model: str = "unknown") -> dict:
    labels = pd.read_csv(DATA / "labels.csv", dtype=str, keep_default_na=False)
    labels = labels[labels.split == split]
    if (labels.reviewed.str.lower() != "yes").any():
        print(f"WARNING: {(labels.reviewed.str.lower() != 'yes').sum()} labels are not marked reviewed=yes")
    cleaned = load_cleaned()

    def work(row):
        c = cleaned[row.ticket_id]
        if c["category"]:   # already decided by the cleaning rules (spam, empty, thanks)
            return dict(predicted=c["category"], needs_human=False, confidence=1.0, by_rule=True,
                        fallback=False, api_error=False, reason=c["reason"])
        r = classify_ticket(llm, c["clean_text"])
        k = r.classification
        return dict(predicted=k.category, needs_human=k.needs_human, confidence=k.confidence,
                    by_rule=False, fallback=r.fallback, api_error=r.api_error, reason=k.reason)

    rows_in = list(labels.itertuples())
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        outs = list(pool.map(work, rows_in))

    failed = [row.ticket_id for row, o in zip(rows_in, outs) if o["api_error"]]
    if failed:
        raise RuntimeError(f"{len(failed)} tickets hit an API error (rate limit or outage), so the score would be "
                           "wrong. Successful replies are cached: wait a bit and run the same command again.")
    rows = []
    for row, o in zip(rows_in, outs):
        rows.append({"ticket_id": row.ticket_id, "text": cleaned[row.ticket_id]["clean_text"],
                     "expected": row.category, "expected_action": row.expected_action,
                     "expected_escalate": row.expected_action == "escalate", **o})

    llm_rows = [r for r in rows if not r["by_rule"]]
    result = {
        "run_name": run_name, "split": split, "model": model, "prompt_version": CLASSIFY_PROMPT_VERSION,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "n_tickets": len(rows), "n_by_rule": len(rows) - len(llm_rows), "n_fallbacks": sum(r["fallback"] for r in rows),
        "accuracy_all": accuracy(rows), "accuracy_llm_only": accuracy(llm_rows),
        "per_category": per_class(rows, CATEGORIES), "confusion": confusion(rows),
        "needs_human_vs_expected_escalate": binary_pr([r["expected_escalate"] for r in rows],
                                                      [r["needs_human"] for r in rows]),
        "errors": [{k: r[k] for k in ("ticket_id", "text", "expected", "predicted", "confidence", "reason")}
                   for r in rows if r["expected"] != r["predicted"]],
        "rows": [{k: r[k] for k in ("ticket_id", "text", "expected", "predicted", "expected_escalate",
                                    "needs_human", "confidence", "reason")} for r in rows],
    }
    return result


def print_summary(res: dict) -> None:
    print(f"\n=== {res['run_name']} | split={res['split']} | model={res['model']} | {res['prompt_version']} ===")
    print(f"tickets: {res['n_tickets']} ({res['n_by_rule']} handled by cleaning rules, "
          f"{res['n_fallbacks']} LLM fallbacks)")
    print(f"accuracy (all):      {res['accuracy_all']:.1%}")
    print(f"accuracy (LLM only): {res['accuracy_llm_only']:.1%}")
    print("\nper category (support / precision / recall):")
    for cat, m in res["per_category"].items():
        if m["support"] or m["precision"] is not None:
            p = "-" if m["precision"] is None else f"{m['precision']:.2f}"
            r = "-" if m["recall"] is None else f"{m['recall']:.2f}"
            print(f"  {cat:16s} {m['support']:3d}   {p:>5}  {r:>5}")
    nh = res["needs_human_vs_expected_escalate"]
    fmt = lambda v: "-" if v is None else f"{v:.2f}"  # noqa: E731
    print(f"\nneeds_human vs expected escalation: precision {fmt(nh['precision'])}, recall {fmt(nh['recall'])} "
          f"(tp={nh['tp']} fp={nh['fp']} fn={nh['fn']})")
    missed = [r for r in res["rows"] if r["expected_escalate"] and not r["needs_human"]]
    print(f"\nescalations the model did not flag ({len(missed)}):")
    for r in missed:
        print(f"  {r['ticket_id']} ({r['expected']}): {r['text'][:110]}")
    print(f"\nmisclassified ({len(res['errors'])}):")
    for e in res["errors"]:
        print(f"  {e['ticket_id']}: expected {e['expected']}, got {e['predicted']} (conf {e['confidence']:.2f})")
        print(f"      {e['text'][:110]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--run-name", default="run")
    ap.add_argument("--final", action="store_true", help="required for the test split")
    args = ap.parse_args()
    if args.split == "test" and not args.final:
        sys.exit("The test split is locked. Tune prompts on --split dev. Add --final only for the last run.")

    from app.config import settings
    from app.llm import default_llm
    try:
        res = run(args.split, default_llm(), settings.llm_concurrency, args.run_name, settings.groq_model)
    except RuntimeError as exc:
        sys.exit(f"\nSTOPPED: {exc}")
    print_summary(res)
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"classification_{args.split}_{args.run_name}.json"
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
