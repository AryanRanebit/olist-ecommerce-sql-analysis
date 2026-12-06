"""Independent checks for the stage 6 window-function tables in results/.

Run after `python src/build_window_analysis.py`. Expected values are
recomputed from the database in plain Python (dicts and sorting), not by
re-running the analysis SQL. Skipped when results/ has not been built.
"""

import csv
import sqlite3
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "olist.db"
RESULTS = ROOT / "results"
FILES = {
    "growth": RESULTS / "monthly_growth_windows.csv",
    "sellers": RESULTS / "top_sellers_by_state.csv",
    "gap": RESULTS / "repeat_purchase_gap.csv",
    "delivery": RESULTS / "delivery_days_by_state.csv",
}

pytestmark = pytest.mark.skipif(
    not (DB_PATH.exists() and all(p.exists() for p in FILES.values())),
    reason="run src/build_window_analysis.py first (needs the stage 1 database)",
)


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def days_between(a, b):
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 86400


@pytest.fixture(scope="module")
def db():
    return sqlite3.connect(DB_PATH)


# ---- monthly growth ------------------------------------------------------

@pytest.fixture(scope="module")
def monthly(db):
    rev = defaultdict(float)
    q = """SELECT o.order_purchase_timestamp, oi.price FROM order_items oi
           JOIN orders o ON o.order_id = oi.order_id
           WHERE o.order_status = 'delivered'"""
    for ts, price in db.execute(q):
        rev[ts[:7]] += price
    return dict(sorted(rev.items()))


def test_growth_months_match(monthly):
    rows = read_csv(FILES["growth"])
    assert [r["month"] for r in rows] == list(monthly)


def test_growth_revenue_and_running_total(monthly):
    rows = read_csv(FILES["growth"])
    running = 0.0
    for r in rows:
        running += monthly[r["month"]]
        assert float(r["revenue_brl"]) == pytest.approx(monthly[r["month"]], abs=0.01)
        assert float(r["running_total_brl"]) == pytest.approx(running, abs=0.02)


def test_growth_lag_and_moving_average(monthly):
    rows = read_csv(FILES["growth"])
    vals = list(monthly.values())
    assert rows[0]["prev_month_revenue_brl"] == ""
    assert rows[0]["mom_growth_pct"] == ""
    for i, r in enumerate(rows):
        window = vals[max(0, i - 2): i + 1]
        assert float(r["moving_avg_3m_brl"]) == pytest.approx(sum(window) / len(window), abs=0.02)
        if i > 0:
            expected = 100 * (vals[i] - vals[i - 1]) / vals[i - 1]
            assert float(r["mom_growth_pct"]) == pytest.approx(expected, abs=0.06)


# ---- top sellers ---------------------------------------------------------

def test_top_sellers_per_state(db):
    q = """SELECT s.seller_state, s.seller_id, oi.price, o.order_id
           FROM order_items oi
           JOIN orders o ON o.order_id = oi.order_id AND o.order_status = 'delivered'
           JOIN sellers s ON s.seller_id = oi.seller_id"""
    rev = defaultdict(float)
    for state, seller, price, _ in db.execute(q):
        rev[(state, seller)] += price
    by_state = defaultdict(list)
    for (state, seller), r in rev.items():
        by_state[state].append((-r, seller))
    expected = []
    for state in sorted(by_state):
        for rank, (neg, seller) in enumerate(sorted(by_state[state])[:3], 1):
            expected.append((state, rank, seller, -neg))
    rows = read_csv(FILES["sellers"])
    assert [(r["state"], int(r["rank_in_state"]), r["seller_id"]) for r in rows] == \
           [(s, k, sel) for s, k, sel, _ in expected]
    for r, e in zip(rows, expected):
        assert float(r["revenue_brl"]) == pytest.approx(e[3], abs=0.01)


def test_top_seller_share_is_consistent(db):
    rows = read_csv(FILES["sellers"])
    for r in rows:
        assert 0 < float(r["pct_of_state_revenue"]) <= 100
    # within one state, shares must not increase with rank
    by_state = defaultdict(list)
    for r in rows:
        by_state[r["state"]].append(float(r["pct_of_state_revenue"]))
    for shares in by_state.values():
        assert shares == sorted(shares, reverse=True)
        assert sum(shares) <= 100.2


# ---- repeat purchase gap -------------------------------------------------

def test_repeat_gap_buckets(db):
    q = """SELECT c.customer_unique_id, o.order_purchase_timestamp, o.order_id
           FROM orders o JOIN customers c ON c.customer_id = o.customer_id
           WHERE o.order_status = 'delivered'"""
    per = defaultdict(list)
    for person, ts, oid in db.execute(q):
        per[person].append((ts, oid))
    counts = defaultdict(int)
    for orders in per.values():
        if len(orders) < 2:
            continue
        orders.sort()
        g = days_between(orders[0][0], orders[1][0])
        if g < 1:
            b = "under 24 hours"
        elif g <= 30:
            b = "1-30 days"
        elif g <= 90:
            b = "31-90 days"
        elif g <= 180:
            b = "91-180 days"
        else:
            b = "over 180 days"
        counts[b] += 1
    rows = read_csv(FILES["gap"])
    assert {r["gap_bucket"]: int(r["repeat_customers"]) for r in rows} == dict(counts)
    assert sum(float(r["pct_of_repeat_customers"]) for r in rows) == pytest.approx(100, abs=0.3)
    assert [r["gap_bucket"] for r in rows] == [
        b for b in ["under 24 hours", "1-30 days", "31-90 days", "91-180 days", "over 180 days"]
        if b in counts]


# ---- delivery days -------------------------------------------------------

def test_delivery_median_and_average(db):
    q = """SELECT c.customer_state, o.order_purchase_timestamp, o.order_delivered_customer_date
           FROM orders o JOIN customers c ON c.customer_id = o.customer_id
           WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL"""
    per = defaultdict(list)
    for state, a, b in db.execute(q):
        per[state].append(days_between(a, b))
    rows = read_csv(FILES["delivery"])
    assert {r["state"] for r in rows} == set(per)
    for r in rows:
        d = per[r["state"]]
        assert int(r["delivered_orders"]) == len(d)
        assert float(r["median_days"]) == pytest.approx(statistics.median(d), abs=0.06)
        assert float(r["avg_days"]) == pytest.approx(sum(d) / len(d), abs=0.06)


def test_delivery_sorted_by_median_desc():
    medians = [float(r["median_days"]) for r in read_csv(FILES["delivery"])]
    assert medians == sorted(medians, reverse=True)
