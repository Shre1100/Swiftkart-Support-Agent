"""Small, dependency-free metric helpers. Rows are dicts with 'expected' and 'predicted'."""
from collections import Counter, defaultdict


def accuracy(rows: list[dict]) -> float:
    return sum(r["expected"] == r["predicted"] for r in rows) / len(rows) if rows else 0.0


def per_class(rows: list[dict], labels: list[str]) -> dict:
    out = {}
    for lab in labels:
        tp = sum(r["expected"] == lab and r["predicted"] == lab for r in rows)
        fp = sum(r["expected"] != lab and r["predicted"] == lab for r in rows)
        fn = sum(r["expected"] == lab and r["predicted"] != lab for r in rows)
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        f1 = (2 * precision * recall / (precision + recall)) if precision and recall else (0.0 if tp + fn else None)
        out[lab] = {"support": tp + fn, "precision": precision, "recall": recall, "f1": f1}
    return out


def confusion(rows: list[dict]) -> dict:
    """{expected: {predicted: count}}"""
    m: dict = defaultdict(Counter)
    for r in rows:
        m[r["expected"]][r["predicted"]] += 1
    return {k: dict(v) for k, v in m.items()}


def binary_pr(y_true: list[bool], y_pred: list[bool]) -> dict:
    tp = sum(t and p for t, p in zip(y_true, y_pred))
    fp = sum((not t) and p for t, p in zip(y_true, y_pred))
    fn = sum(t and (not p) for t, p in zip(y_true, y_pred))
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None}
