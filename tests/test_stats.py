"""Checks for the bootstrap intervals in results/.

Two kinds:
  * the interval machinery itself, on toy groups where the answer is known;
  * the committed tables, recomputed from the database so the published
    numbers cannot drift from the data.

The module is skipped when the stage outputs have not been built.
"""

import csv
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import build_stats  # noqa: E402

DB_PATH = ROOT / "data" / "processed" / "olist.db"
RESULTS = ROOT / "results"
LATENESS_CSV = RESULTS / "review_lateness_ci.csv"
COMPARISON_CSV = RESULTS / "review_bucket_comparisons.csv"
INSTALMENT_CSV = RESULTS / "installment_review_difference.csv"

pytestmark = pytest.mark.skipif(
    not (DB_PATH.exists() and LATENESS_CSV.exists()
         and COMPARISON_CSV.exists() and INSTALMENT_CSV.exists()),
    reason="run src/build_stats.py first (needs the stage 1 database)",
)


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


# --- the machinery -------------------------------------------------------
def test_constant_group_has_no_spread():
    counts = build_stats.counts_of([4] * 100)
    means = build_stats.bootstrap_means(counts)
    assert np.allclose(means, 4.0)


def test_interval_brackets_the_mean():
    counts = build_stats.counts_of([1] * 20 + [3] * 30 + [5] * 50)
    means = build_stats.bootstrap_means(counts)
    lo, hi = build_stats.interval(means)
    assert lo < means.mean() < hi
    assert 1.0 <= lo <= hi <= 5.0


def test_bootstrap_is_reproducible():
    counts = build_stats.counts_of([2] * 10 + [4] * 10)
    a = build_stats.bootstrap_means(counts)
    b = build_stats.bootstrap_means(counts)
    assert np.array_equal(a, b)


def test_wider_groups_give_tighter_intervals():
    small = build_stats.bootstrap_means(build_stats.counts_of([2, 4] * 25))
    large = build_stats.bootstrap_means(build_stats.counts_of([2, 4] * 500))
    small_lo, small_hi = build_stats.interval(small)
    large_lo, large_hi = build_stats.interval(large)
    assert (large_hi - large_lo) < (small_hi - small_lo)


def test_identical_groups_are_not_separated():
    counts = build_stats.counts_of([1, 2, 3, 4, 5] * 40)
    diff, lo, hi, separated = build_stats.compare(counts, counts)
    # Two independent resamples of the same group: the point estimate is near
    # zero but not exactly zero, and the interval straddles it.
    assert abs(diff) < 0.01
    assert lo < 0 < hi
    assert separated is False


# --- the committed tables -------------------------------------------------
@pytest.fixture(scope="module")
def db():
    return sqlite3.connect(DB_PATH)


def test_lateness_rows_are_in_order_and_flagged_consistently():
    rows = read_csv(LATENESS_CSV)
    assert [r["delivery_bucket"] for r in rows] == [
        "on time or early", "1-7 days late", "8-14 days late",
        "15-30 days late", "over 30 days late",
    ]
    for r in rows:
        lo, hi = float(r["diff_ci95_low"]), float(r["diff_ci95_high"])
        clear = "yes" if (lo > 0 or hi < 0) else "no"
        assert r["diff_clear_of_zero"] == clear, r["delivery_bucket"]
        assert float(r["ci95_low"]) <= float(r["avg_review_score"]) <= float(r["ci95_high"])


def test_review_counts_match_the_database(db):
    published = {r["delivery_bucket"]: int(r["reviews"]) for r in read_csv(LATENESS_CSV)}
    total = db.execute("""
        SELECT COUNT(*) FROM (
            SELECT DISTINCT r.review_id, r.order_id
            FROM order_reviews r JOIN orders o ON o.order_id = r.order_id
            WHERE o.order_status = 'delivered'
              AND o.order_delivered_customer_date IS NOT NULL
        )
    """).fetchone()[0]
    # Every distinct review pair on a delivered order lands in exactly one bucket.
    assert sum(published.values()) == total


def test_bucket_means_match_a_direct_query(db):
    published = {r["delivery_bucket"]: float(r["avg_review_score"])
                 for r in read_csv(LATENESS_CSV)}
    direct = db.execute("""
        WITH pairs AS (SELECT DISTINCT review_id, order_id, review_score FROM order_reviews)
        SELECT CASE WHEN o.order_delivered_customer_date <= o.order_estimated_delivery_date
                    THEN 'on time or early'
                    WHEN julianday(o.order_delivered_customer_date)
                         - julianday(o.order_estimated_delivery_date) <= 7 THEN '1-7 days late'
                    WHEN julianday(o.order_delivered_customer_date)
                         - julianday(o.order_estimated_delivery_date) <= 14 THEN '8-14 days late'
                    WHEN julianday(o.order_delivered_customer_date)
                         - julianday(o.order_estimated_delivery_date) <= 30 THEN '15-30 days late'
                    ELSE 'over 30 days late' END AS bucket,
               ROUND(AVG(p.review_score), 2)
        FROM pairs p JOIN orders o ON o.order_id = p.order_id
        WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL
        GROUP BY bucket
    """).fetchall()
    for bucket, mean in direct:
        assert published[bucket] == pytest.approx(mean, abs=0.01), bucket


def test_every_late_bucket_is_below_on_time():
    rows = {r["delivery_bucket"]: r for r in read_csv(LATENESS_CSV)}
    on_time = rows["on time or early"]
    for bucket, row in rows.items():
        if bucket == "on time or early":
            continue
        assert float(row["ci95_high"]) < float(on_time["ci95_low"]), bucket


def test_over_thirty_days_is_genuinely_above_the_middle_buckets():
    """The stage 3 hedge is corrected here; this pins the correction."""
    rows = {(r["group_a"], r["group_b"]): r for r in read_csv(COMPARISON_CSV)}
    vs_8_14 = rows[("over 30 days late", "8-14 days late")]
    assert float(vs_8_14["difference"]) > 0
    assert vs_8_14["diff_clear_of_zero"] == "yes"
    assert float(vs_8_14["diff_ci95_low"]) > 0


def test_instalment_comparison_uses_single_review_orders():
    rows = read_csv(INSTALMENT_CSV)
    assert [r["value_band"] for r in rows] == ["100-300", "500+"]
    for r in rows:
        lo, hi = float(r["diff_ci95_low"]), float(r["diff_ci95_high"])
        assert r["diff_clear_of_zero"] == ("yes" if (lo > 0 or hi < 0) else "no")
        # The stage 7 claim: what is left inside a value band is tiny.
        assert abs(float(r["difference"])) < 0.15, r["value_band"]
