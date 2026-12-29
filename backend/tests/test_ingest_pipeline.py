"""Run the pipeline on the real generated data and compare with ground truth."""
from pathlib import Path

import pandas as pd
import pytest

from app.ingest.pipeline import process_tickets

DATA = Path(__file__).resolve().parents[2] / "data"
pytestmark = pytest.mark.skipif(not (DATA / "tickets_raw.csv").exists(), reason="run make_tickets.py first")


@pytest.fixture(scope="module")
def result():
    raw = pd.read_csv(DATA / "tickets_raw.csv", dtype=str, keep_default_na=False).to_dict("records")
    truth = pd.read_csv(DATA / "labels_auto.csv", dtype=str, keep_default_na=False).set_index("ticket_id")
    cleaned, report = process_tickets(raw)
    return cleaned, report, truth


def test_order_id_extraction_matches_ground_truth(result):
    cleaned, _, truth = result
    wrong = [(c["ticket_id"], c["order_id"], truth.loc[c["ticket_id"], "expected_order_id"])
             for c in cleaned if (c["order_id"] or "") != truth.loc[c["ticket_id"], "expected_order_id"]]
    assert not wrong, f"{len(wrong)} wrong, e.g. {wrong[:5]}"


def test_known_duplicates_are_found_and_no_false_ones(result):
    cleaned, _, truth = result
    found = {c["ticket_id"]: c["duplicate_of"] for c in cleaned if c["duplicate_of"]}
    expected = {t: d for t, d in truth["duplicate_of"].items() if d}
    missed = set(expected) - set(found)
    false_pos = set(found) - set(expected)
    assert not missed, f"missed duplicates: {missed}"
    # The generator can pick the same order twice by chance. Those are genuine repeats the ground
    # truth does not know about, so accept them only when customer AND order id really match.
    by_id = {c["ticket_id"]: c for c in cleaned}
    bad = [t for t in false_pos
           if by_id[t]["customer_key"] != by_id[found[t]]["customer_key"]
           or by_id[t]["order_id"] != by_id[found[t]]["order_id"]]
    assert not bad, f"wrongly marked duplicates: {bad}"


def test_noise_is_detected(result):
    cleaned, _, truth = result
    expected = set(truth.index[truth.expected_action == "ignore"])
    found = {c["ticket_id"] for c in cleaned if c["category"] == "not_a_complaint"}
    assert found == expected


def test_no_bad_dates_and_report_adds_up(result):
    cleaned, report, _ = result
    assert report["other_fixes"]["unparseable_dates"] == 0
    assert report["total_tickets"] == len(cleaned)
    assert report["duplicates"] + report["unique_tickets"] == report["total_tickets"]
