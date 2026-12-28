"""How sure are the differences? Bootstrap intervals for two headline claims.

Stages 3 and 7 report average review scores for groups of orders, and both
documents hedge about which gaps are real ("small sample, treat it as noise").
A hedge without a number is a guess. This stage puts an interval around each
average and around the difference from its comparison group, so a reader can
see which gaps survive.

Method. A review score is an integer from 1 to 5, so the bootstrap
distribution of a group mean depends only on the five counts: each resample is
a multinomial draw from the observed score shares. 10,000 draws, seed 42, and
the interval is the 2.5th to 97.5th percentile of the resampled means. A
difference resamples both groups independently and takes the difference of
means. This is the ordinary non-parametric bootstrap, just done from counts so
it stays fast on 88k rows.

Writes:
- results/review_lateness_ci.csv          Review score by lateness bucket, with
  95% intervals and the difference from on-time deliveries.
- results/review_bucket_comparisons.csv  The stage 3 hedge, tested: is the
  345-review over-30-days bucket really higher than the 8-30 day buckets?
- results/installment_review_difference.csv  The stage 7 question, tested:
  single payment against 7-12 instalments inside an order-value band.

Run: python src/build_stats.py
"""

import csv
import sqlite3
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_time_freight import BUCKETED_REVIEWS_SQL  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "olist.db"
RESULTS_DIR = ROOT / "results"

DRAWS = 10_000
SEED = 42
SCORES = np.array([1, 2, 3, 4, 5])

# A review row is a (review_id, order_id) pair, the stage 2/3 convention. An
# order with more than one review row would then appear twice; for the
# instalment comparison below only single-review orders are used so each order
# carries one integer score.
INSTALMENT_SQL = """
WITH pay AS (
    SELECT order_id,
           MAX(payment_installments) AS installments,
           SUM(payment_value) AS order_value
    FROM order_payments GROUP BY order_id
),
reviews AS (
    SELECT order_id, COUNT(*) AS review_rows, AVG(review_score) AS score
    FROM order_reviews GROUP BY order_id
)
SELECT r.score, p.installments, p.order_value
FROM reviews r
JOIN pay p ON p.order_id = r.order_id
WHERE r.review_rows = 1;
"""


def counts_of(scores):
    """Five counts for scores 1-5, in order."""
    scores = np.asarray(scores, dtype=int)
    return np.bincount(scores, minlength=6)[1:6].astype(float)


def bootstrap_means(counts, draws=DRAWS, seed=SEED):
    """Resampled means for a group summarised by five score counts."""
    n = int(counts.sum())
    if n == 0:
        raise ValueError("empty group")
    rng = np.random.default_rng(seed)
    samples = rng.multinomial(n, counts / n, size=draws)
    return samples @ SCORES / n


def interval(means, low=2.5, high=97.5):
    return float(np.percentile(means, low)), float(np.percentile(means, high))


def compare(counts_a, counts_b, draws=DRAWS, seed=SEED):
    """Difference in means (a - b) with a 95% interval."""
    means_a = bootstrap_means(counts_a, draws, seed)
    means_b = bootstrap_means(counts_b, draws, seed + 1)
    diff = means_a - means_b
    lo, hi = interval(diff)
    return float(means_a.mean() - means_b.mean()), lo, hi, (lo > 0 or hi < 0)


def lateness_intervals(con):
    rows = con.execute(BUCKETED_REVIEWS_SQL).fetchall()
    by_bucket = {}
    for score, bucket in rows:
        by_bucket.setdefault(bucket, []).append(int(score))
    order = ["on time or early", "1-7 days late", "8-14 days late",
             "15-30 days late", "over 30 days late"]
    baseline = counts_of(by_bucket["on time or early"])
    out = []
    for bucket in order:
        counts = counts_of(by_bucket[bucket])
        means = bootstrap_means(counts)
        lo, hi = interval(means)
        diff, d_lo, d_hi, separated = compare(counts, baseline)
        out.append({
            "delivery_bucket": bucket,
            "reviews": int(counts.sum()),
            "avg_review_score": round(float(means.mean()), 2),
            "ci95_low": round(lo, 2),
            "ci95_high": round(hi, 2),
            "diff_vs_on_time": round(diff, 2),
            "diff_ci95_low": round(d_lo, 2),
            "diff_ci95_high": round(d_hi, 2),
            "diff_clear_of_zero": "yes" if separated else "no",
        })
    return out


def bucket_comparisons(con):
    """The specific hedge stage 3 makes: is the over-30 bucket really higher?"""
    rows = con.execute(BUCKETED_REVIEWS_SQL).fetchall()
    by_bucket = {}
    for score, bucket in rows:
        by_bucket.setdefault(bucket, []).append(int(score))
    pairs = [
        ("over 30 days late", "8-14 days late"),
        ("over 30 days late", "15-30 days late"),
        ("8-14 days late", "15-30 days late"),
    ]
    out = []
    for a, b in pairs:
        counts_a, counts_b = counts_of(by_bucket[a]), counts_of(by_bucket[b])
        diff, lo, hi, separated = compare(counts_a, counts_b)
        out.append({
            "group_a": a,
            "group_b": b,
            "a_reviews": int(counts_a.sum()),
            "b_reviews": int(counts_b.sum()),
            "a_mean": round(float(bootstrap_means(counts_a).mean()), 2),
            "b_mean": round(float(bootstrap_means(counts_b).mean()), 2),
            "difference": round(diff, 2),
            "diff_ci95_low": round(lo, 2),
            "diff_ci95_high": round(hi, 2),
            "diff_clear_of_zero": "yes" if separated else "no",
        })
    return out


def instalment_difference(con):
    """Single payment against 7-12 instalments, inside two order-value bands."""
    rows = con.execute(INSTALMENT_SQL).fetchall()
    bands = {"100-300": (100, 300), "500+": (500, float("inf"))}
    out = []
    for label, (low, high) in bands.items():
        single = [s for s, inst, value in rows
                  if inst <= 1 and low <= value < high]
        many = [s for s, inst, value in rows
                if 7 <= inst <= 12 and low <= value < high]
        c_single, c_many = counts_of(single), counts_of(many)
        diff, d_lo, d_hi, separated = compare(c_single, c_many)
        out.append({
            "value_band": label,
            "single_payment_orders": int(c_single.sum()),
            "single_payment_avg": round(float(bootstrap_means(c_single).mean()), 2),
            "seven_to_twelve_orders": int(c_many.sum()),
            "seven_to_twelve_avg": round(float(bootstrap_means(c_many).mean()), 2),
            "difference": round(diff, 2),
            "diff_ci95_low": round(d_lo, 2),
            "diff_ci95_high": round(d_hi, 2),
            "diff_clear_of_zero": "yes" if separated else "no",
        })
    return out


def write(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {path.relative_to(ROOT)} ({len(rows)} rows)")


def main():
    if not DB_PATH.exists():
        raise SystemExit(
            f"{DB_PATH} missing; run python src/fetch_data.py and "
            "python src/build_dataset.py first."
        )
    con = sqlite3.connect(DB_PATH)
    RESULTS_DIR.mkdir(exist_ok=True)

    lateness = lateness_intervals(con)
    write(RESULTS_DIR / "review_lateness_ci.csv", lateness)
    for r in lateness:
        print(f"  {r['delivery_bucket']:<16} n={r['reviews']:>6,} "
              f"mean {r['avg_review_score']:.2f} "
              f"[{r['ci95_low']:.2f}, {r['ci95_high']:.2f}] "
              f"vs on time {r['diff_vs_on_time']:+.2f} "
              f"[{r['diff_ci95_low']:+.2f}, {r['diff_ci95_high']:+.2f}] "
              f"{r['diff_clear_of_zero']}")

    comparisons = bucket_comparisons(con)
    write(RESULTS_DIR / "review_bucket_comparisons.csv", comparisons)
    for r in comparisons:
        print(f"  {r['group_a']} ({r['a_mean']:.2f}) vs {r['group_b']} "
              f"({r['b_mean']:.2f}): {r['difference']:+.2f} "
              f"[{r['diff_ci95_low']:+.2f}, {r['diff_ci95_high']:+.2f}] "
              f"{r['diff_clear_of_zero']}")

    installments = instalment_difference(con)
    write(RESULTS_DIR / "installment_review_difference.csv", installments)
    for r in installments:
        print(f"  R$ {r['value_band']:<8} 1 payment {r['single_payment_avg']:.2f} "
              f"(n={r['single_payment_orders']:,}) vs 7-12 "
              f"{r['seven_to_twelve_avg']:.2f} (n={r['seven_to_twelve_orders']:,}) "
              f"diff {r['difference']:+.2f} "
              f"[{r['diff_ci95_low']:+.2f}, {r['diff_ci95_high']:+.2f}] "
              f"{r['diff_clear_of_zero']}")


if __name__ == "__main__":
    main()
