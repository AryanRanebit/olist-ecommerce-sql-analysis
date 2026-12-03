"""Independent checks for the stage 4 customer-segmentation tables.

Run after `python src/build_segmentation.py`. Every expected value here is
recomputed from the database in plain Python, not by re-running the
analysis SQL. The whole module is skipped when results/ has not been built.
"""

import csv
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "olist.db"
RESULTS = ROOT / "results"
SEGMENTS_CSV = RESULTS / "customer_segments.csv"
SUMMARY_CSV = RESULTS / "segment_summary.csv"

pytestmark = pytest.mark.skipif(
    not (DB_PATH.exists() and SEGMENTS_CSV.exists() and SUMMARY_CSV.exists()),
    reason="run src/build_segmentation.py first (needs the stage 1 database)",
)

EXPECTED_SEGMENTS = {
    "champions",
    "at_risk_repeat",
    "big_one_time_spenders",
    "recent_one_time",
    "core_one_time",
    "hibernating_one_time",
}


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def db():
    conn = sqlite3.connect(DB_PATH)
    yield conn


@pytest.fixture(scope="module")
def expected_rfm(db):
    """Per-customer RFM recomputed in plain Python from the raw tables."""
    last_purchase = db.execute(
        "SELECT MAX(order_purchase_timestamp) FROM orders"
        " WHERE order_status = 'delivered'"
    ).fetchone()[0]
    reference = datetime.fromisoformat(last_purchase).date() + timedelta(days=1)

    rfm = defaultdict(lambda: {"orders": set(), "monetary": 0.0, "last": None})
    for unique_id, order_id, ts, price in db.execute(
        """
        SELECT c.customer_unique_id, o.order_id,
               o.order_purchase_timestamp, oi.price
        FROM order_items oi
        JOIN orders o ON o.order_id = oi.order_id
             AND o.order_status = 'delivered'
        JOIN customers c ON c.customer_id = o.customer_id
        """
    ):
        entry = rfm[unique_id]
        entry["orders"].add(order_id)
        entry["monetary"] += price
        day = datetime.fromisoformat(ts).date()
        if entry["last"] is None or day > entry["last"]:
            entry["last"] = day

    return {
        uid: {
            "orders": len(v["orders"]),
            "monetary": round(v["monetary"], 2),
            "recency_days": (reference - v["last"]).days,
        }
        for uid, v in rfm.items()
    }


def test_one_row_per_unique_customer(expected_rfm):
    rows = read_csv(SEGMENTS_CSV)
    assert len(rows) == len(expected_rfm)
    assert {r["customer_unique_id"] for r in rows} == set(expected_rfm)


def test_rfm_values_match_database(expected_rfm):
    rows = read_csv(SEGMENTS_CSV)
    # full comparison on a deterministic sample of 500 customers
    sample = sorted(rows, key=lambda r: r["customer_unique_id"])[::len(rows) // 500]
    for row in sample:
        exp = expected_rfm[row["customer_unique_id"]]
        assert int(row["orders"]) == exp["orders"]
        assert int(row["recency_days"]) == exp["recency_days"]
        assert abs(float(row["monetary_brl"]) - exp["monetary"]) < 0.02


def test_scores_are_quintiles():
    rows = read_csv(SEGMENTS_CSV)
    for row in rows:
        assert 1 <= int(row["r_score"]) <= 5
        assert 1 <= int(row["m_score"]) <= 5


def test_quintile_sizes_are_balanced():
    rows = read_csv(SEGMENTS_CSV)
    n = len(rows)
    for score_col in ("r_score", "m_score"):
        counts = defaultdict(int)
        for row in rows:
            counts[int(row[score_col])] += 1
        for score in range(1, 6):
            # each quintile within 2 rows of an exact fifth
            assert abs(counts[score] - n / 5) <= 2


def test_recency_direction():
    # r_score 5 must be the most recent quintile
    rows = read_csv(SEGMENTS_CSV)
    avg = defaultdict(list)
    for row in rows:
        avg[int(row["r_score"])].append(int(row["recency_days"]))
    means = {s: sum(v) / len(v) for s, v in avg.items()}
    assert means[5] < means[4] < means[3] < means[2] < means[1]


def test_monetary_direction():
    # m_score 5 must be the highest-spend quintile
    rows = read_csv(SEGMENTS_CSV)
    avg = defaultdict(list)
    for row in rows:
        avg[int(row["m_score"])].append(float(row["monetary_brl"]))
    means = {s: sum(v) / len(v) for s, v in avg.items()}
    assert means[5] > means[4] > means[3] > means[2] > means[1]


def test_only_expected_segments():
    rows = read_csv(SEGMENTS_CSV)
    assert {r["segment"] for r in rows} <= EXPECTED_SEGMENTS
    summary = read_csv(SUMMARY_CSV)
    assert {r["segment"] for r in summary} <= EXPECTED_SEGMENTS


def test_segment_rules():
    for row in read_csv(SEGMENTS_CSV):
        orders = int(row["orders"])
        r_score = int(row["r_score"])
        m_score = int(row["m_score"])
        segment = row["segment"]
        if segment == "champions":
            assert orders >= 2 and r_score >= 4
        elif segment == "at_risk_repeat":
            assert orders >= 2 and r_score <= 3
        elif segment == "big_one_time_spenders":
            assert orders == 1 and m_score == 5
        elif segment == "recent_one_time":
            assert orders == 1 and m_score <= 4 and r_score == 5
        elif segment == "core_one_time":
            assert orders == 1 and m_score <= 4 and 3 <= r_score <= 4
        elif segment == "hibernating_one_time":
            assert orders == 1 and m_score <= 4 and r_score <= 2
        else:
            raise AssertionError(f"unexpected segment {segment}")


def test_summary_covers_all_customers():
    rows = read_csv(SEGMENTS_CSV)
    summary = read_csv(SUMMARY_CSV)
    assert sum(int(r["customers"]) for r in summary) == len(rows)
    per_segment = defaultdict(int)
    for row in rows:
        per_segment[row["segment"]] += 1
    for srow in summary:
        assert int(srow["customers"]) == per_segment[srow["segment"]]


def test_summary_revenue_adds_up():
    rows = read_csv(SEGMENTS_CSV)
    summary = read_csv(SUMMARY_CSV)
    total = sum(float(r["monetary_brl"]) for r in rows)
    summary_total = sum(float(r["revenue_brl"]) for r in summary)
    assert abs(total - summary_total) < 1.0
    pct = sum(float(r["revenue_pct"]) for r in summary)
    assert abs(pct - 100.0) < 0.5
    cust_pct = sum(float(r["customer_pct"]) for r in summary)
    assert abs(cust_pct - 100.0) < 0.5


def test_repeat_rate_matches_dataset_reality():
    # Olist is famous for one-time buyers; repeat share must stay small
    rows = read_csv(SEGMENTS_CSV)
    repeat = sum(1 for r in rows if int(r["orders"]) >= 2)
    assert 0 < repeat / len(rows) < 0.05


def test_champions_are_more_valuable_than_average_repeat():
    summary = {r["segment"]: r for r in read_csv(SUMMARY_CSV)}
    champions = float(summary["champions"]["avg_monetary_brl"])
    at_risk = float(summary["at_risk_repeat"]["avg_monetary_brl"])
    one_time = [
        float(summary[s]["avg_monetary_brl"])
        for s in ("recent_one_time", "core_one_time", "hibernating_one_time")
    ]
    assert champions > max(one_time)
    assert at_risk > max(one_time)
