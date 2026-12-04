"""Independent checks for the stage 5 lateness tables in results/.

Run after `python src/build_lateness.py`. Expected values are recomputed
from the database in plain Python, not by re-running the analysis SQL.
The module is skipped when results/ has not been built.
"""

import csv
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "olist.db"
RESULTS = ROOT / "results"
SELLER_CSV = RESULTS / "seller_lateness.csv"
CATEGORY_CSV = RESULTS / "category_lateness.csv"
SUMMARY_CSV = RESULTS / "lateness_summary.csv"

pytestmark = pytest.mark.skipif(
    not (DB_PATH.exists() and SELLER_CSV.exists()
         and CATEGORY_CSV.exists() and SUMMARY_CSV.exists()),
    reason="run src/build_lateness.py first (needs the stage 1 database)",
)


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def expected():
    db = sqlite3.connect(DB_PATH)
    orders = {}
    for oid, delivered, estimated in db.execute(
        "SELECT order_id, order_delivered_customer_date,"
        " order_estimated_delivery_date FROM orders"
        " WHERE order_status = 'delivered'"
        " AND order_delivered_customer_date IS NOT NULL"
    ):
        orders[oid] = (datetime.fromisoformat(delivered)
                       > datetime.fromisoformat(estimated))
    translation = dict(db.execute(
        "SELECT product_category_name, product_category_name_english"
        " FROM category_translation"))
    category = {}
    for pid, name in db.execute(
            "SELECT product_id, product_category_name FROM products"):
        category[pid] = translation.get(name) or name or "(unknown)"
    seller_pairs, category_pairs = set(), set()
    for oid, pid, sid in db.execute(
            "SELECT order_id, product_id, seller_id FROM order_items"):
        if oid in orders:
            seller_pairs.add((sid, oid))
            category_pairs.add((category.get(pid, "(unknown)"), oid))

    def tally(pairs):
        out = defaultdict(lambda: [0, 0])
        for key, oid in pairs:
            out[key][0] += 1
            out[key][1] += orders[oid]
        return out

    return tally(seller_pairs), tally(category_pairs)


def test_seller_rows_match_database(expected):
    sellers, _ = expected
    rows = read_csv(SELLER_CSV)
    assert len(rows) == sum(1 for n, _ in sellers.values() if n >= 30)
    for r in rows:
        n, late = sellers[r["seller_id"]]
        assert n >= 30
        assert int(r["delivered_orders"]) == n
        assert int(r["late_orders"]) == late
        assert abs(float(r["late_pct"]) - 100.0 * late / n) < 0.051


def test_category_rows_match_database(expected):
    _, cats = expected
    rows = read_csv(CATEGORY_CSV)
    assert len(rows) == sum(1 for n, _ in cats.values() if n >= 100)
    for r in rows:
        n, late = cats[r["category"]]
        assert n >= 100
        assert int(r["delivered_orders"]) == n
        assert int(r["late_orders"]) == late
        assert abs(float(r["late_pct"]) - 100.0 * late / n) < 0.051


def test_sorted_worst_first():
    for path in (SELLER_CSV, CATEGORY_CSV):
        rates = [float(r["late_pct"]) for r in read_csv(path)]
        assert rates == sorted(rates, reverse=True)


def test_late_counts_never_exceed_orders():
    for path in (SELLER_CSV, CATEGORY_CSV):
        for r in read_csv(path):
            assert 0 <= int(r["late_orders"]) <= int(r["delivered_orders"])


def test_summary_totals_match_database(expected):
    sellers, _ = expected
    summary = {r["metric"]: r["value"] for r in read_csv(SUMMARY_CSV)}
    pairs = sum(n for n, _ in sellers.values())
    late = sum(l for _, l in sellers.values())
    assert int(summary["seller_order_pairs"]) == pairs
    assert int(summary["late_seller_order_pairs"]) == late
    assert int(summary["sellers_total"]) == len(sellers)
    assert abs(float(summary["late_pct_all"]) - 100.0 * late / pairs) < 0.051


def test_worst_decile_stats_recomputed(expected):
    sellers, _ = expected
    summary = {r["metric"]: r["value"] for r in read_csv(SUMMARY_CSV)}
    big = [(n, l) for n, l in sellers.values() if n >= 30]
    big.sort(key=lambda x: -x[1] / x[0])
    k = len(big) // 10
    assert int(summary["worst_decile_sellers"]) == k
    worst = big[:k]
    share_orders = 100.0 * sum(n for n, _ in worst) / sum(n for n, _ in big)
    share_late = 100.0 * sum(l for _, l in worst) / sum(l for _, l in big)
    assert abs(float(summary["worst_decile_share_of_orders_pct"])
               - share_orders) < 0.06
    assert abs(float(summary["worst_decile_share_of_late_orders_pct"])
               - share_late) < 0.06
    assert share_late > share_orders


def test_overall_late_rate_matches_stage3():
    # on-time share in the stage 2/3 docs is 91.9% of orders
    summary = {r["metric"]: r["value"] for r in read_csv(SUMMARY_CSV)}
    assert 7.0 < float(summary["late_pct_all"]) < 9.0
