"""Measure whether retrieval finds the RIGHT policy section for each labeled ticket.
Uses only the local embedding model: it costs no Groq calls (unless --query-mode category on new tickets).

Run from the project root:
    python eval/eval_retrieval.py --split dev --run-name r1_section_raw
    python eval/eval_retrieval.py --split dev --chunking clause --run-name r2_clause_raw
    python eval/eval_retrieval.py --split dev --query-mode category --run-name r3_section_category
The test split is locked: add --final only for the very last run.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_classification import load_cleaned  # noqa: E402

from app.config import settings  # noqa: E402
from app.rag.query import boost_query  # noqa: E402
from app.rag.retrieve import make_retriever  # noqa: E402

DATA = ROOT / "data"
RESULTS = ROOT / "eval" / "results"
K_MAX = 5


def run(split, embedder, chunking="section", query_mode="raw", llm=None, run_name="run", k=3) -> dict:
    labels = pd.read_csv(DATA / "labels.csv", dtype=str, keep_default_na=False)
    labels = labels[labels.split == split]
    cleaned = load_cleaned()
    retriever = make_retriever(settings.policy_path, embedder, chunking)

    if query_mode == "category":
        from app.ingest.classify import classify_ticket
        if llm is None:
            from app.llm import default_llm
            llm = default_llm()

    covered, gaps, skipped_rules = [], [], 0
    for row in labels.itertuples():
        section = row.policy_section
        if section.startswith("9"):       # escalation rules are applied by code (Phase 6), not found by search
            skipped_rules += 1
            continue
        is_covered = section not in ("none", "")
        is_gap = (not is_covered) and row.expected_action == "escalate"
        if not (is_covered or is_gap):
            continue                      # spam and "thanks" have no policy section to find
        c = cleaned[row.ticket_id]
        category = None
        if query_mode == "category":
            r = classify_ticket(llm, c["clean_text"])
            if r.api_error:
                raise RuntimeError("API error while predicting categories. Wait and rerun: replies are cached.")
            category = r.classification.category
        query = boost_query(c["clean_text"], category)
        hits = retriever.search(query, k=K_MAX)
        item = {"ticket_id": row.ticket_id, "text": c["clean_text"], "expected": section,
                "retrieved": [(h.label, h.score) for h in hits], "top_score": hits[0].score if hits else 0.0}
        if is_covered:
            want = section.split(".")[0]
            ranks = [i + 1 for i, h in enumerate(hits) if h.section_id == want]
            item["first_correct_rank"] = ranks[0] if ranks else None
            item["clause_hit"] = ("." in section) and any(h.clause_id == section for h in hits[:k])
            covered.append(item)
        else:
            gaps.append(item)

    def hit(n):
        return sum(1 for r in covered if r["first_correct_rank"] and r["first_correct_rank"] <= n) / max(1, len(covered))

    clause_rows = [r for r in covered if "." in r["expected"]]
    res = {
        "run_name": run_name, "split": split, "chunking": chunking, "query_mode": query_mode,
        "embedding_model": getattr(embedder, "model_name", type(embedder).__name__),
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "n_covered": len(covered), "n_gap": len(gaps), "n_skipped_escalation_rules": skipped_rules,
        "hit@1": hit(1), "hit@3": hit(3), "hit@5": hit(5),
        "mrr": sum(1 / r["first_correct_rank"] for r in covered if r["first_correct_rank"]) / max(1, len(covered)),
        "clause_hit@k": (sum(r["clause_hit"] for r in clause_rows) / len(clause_rows)) if clause_rows and chunking == "clause" else None,
        "covered_top_scores": sorted(r["top_score"] for r in covered),
        "gap_top_scores": sorted(r["top_score"] for r in gaps),
        "failures": [r for r in covered if not r["first_correct_rank"] or r["first_correct_rank"] > k],
        "k": k,
    }
    return res


def print_summary(res: dict) -> None:
    print(f"\n=== {res['run_name']} | split={res['split']} | chunking={res['chunking']} | "
          f"query={res['query_mode']} | {res['embedding_model']} ===")
    print(f"questions with a policy section: {res['n_covered']}   policy-gap questions: {res['n_gap']}   "
          f"(skipped {res['n_skipped_escalation_rules']} escalation-rule tickets)")
    print(f"hit@1: {res['hit@1']:.1%}   hit@3: {res['hit@3']:.1%}   hit@5: {res['hit@5']:.1%}   MRR: {res['mrr']:.2f}")
    if res["clause_hit@k"] is not None:
        print(f"exact-clause hit@{res['k']}: {res['clause_hit@k']:.1%}")
    cs, gs = res["covered_top_scores"], res["gap_top_scores"]
    if cs:
        print(f"\ntop-1 similarity, covered questions: min {cs[0]:.2f}  median {cs[len(cs) // 2]:.2f}  max {cs[-1]:.2f}")
    if gs:
        print(f"top-1 similarity, gap questions:     {', '.join(f'{s:.2f}' for s in gs)}")
        if cs and gs[-1] < cs[0]:
            print(f"-> a threshold between {gs[-1]:.2f} and {cs[0]:.2f} separates them on this split")
        elif cs:
            print("-> scores overlap: a single threshold would misjudge some questions (note for Phase 6)")
    print(f"\nfailures (correct section not in top {res['k']}): {len(res['failures'])}")
    for f in res["failures"]:
        got = ", ".join(f"{lab} ({sc:.2f})" for lab, sc in f["retrieved"][:3])
        print(f"  {f['ticket_id']}: expected {f['expected']}, got {got}")
        print(f"      {f['text'][:110]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--chunking", choices=["section", "clause"], default="section")
    ap.add_argument("--query-mode", choices=["raw", "category"], default="raw")
    ap.add_argument("--run-name", default="run")
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--final", action="store_true", help="required for the test split")
    args = ap.parse_args()
    if args.split == "test" and not args.final:
        sys.exit("The test split is locked. Add --final only for the last run.")
    from app.rag.embedder import FastEmbedder
    try:
        res = run(args.split, FastEmbedder(settings.embedding_model), args.chunking, args.query_mode,
                  run_name=args.run_name, k=args.k)
    except RuntimeError as exc:
        sys.exit(f"\nSTOPPED: {exc}")
    print_summary(res)
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"retrieval_{args.split}_{args.run_name}.json"
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
