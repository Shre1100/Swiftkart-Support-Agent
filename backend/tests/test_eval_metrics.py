import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))
from metrics import accuracy, binary_pr, confusion, per_class  # noqa: E402

ROWS = [
    {"expected": "a", "predicted": "a"}, {"expected": "a", "predicted": "b"},
    {"expected": "b", "predicted": "b"}, {"expected": "b", "predicted": "b"},
]


def test_accuracy_and_confusion():
    assert accuracy(ROWS) == 0.75
    assert confusion(ROWS) == {"a": {"a": 1, "b": 1}, "b": {"b": 2}}
    assert accuracy([]) == 0.0


def test_per_class_precision_recall():
    m = per_class(ROWS, ["a", "b", "c"])
    assert m["a"]["precision"] == 1.0 and m["a"]["recall"] == 0.5
    assert m["b"]["precision"] == 2 / 3 and m["b"]["recall"] == 1.0
    assert m["c"]["support"] == 0 and m["c"]["precision"] is None


def test_binary_pr():
    r = binary_pr([True, True, False, False], [True, False, True, False])
    assert (r["tp"], r["fp"], r["fn"]) == (1, 1, 1) and r["precision"] == 0.5 and r["recall"] == 0.5
