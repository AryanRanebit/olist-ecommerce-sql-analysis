"""Draw README charts from the CSVs in results/ (no new calculations).

Every plotted value is read straight from a results CSV, so the charts
cannot drift from the tables. Writes PNGs to docs/charts/.

Run: python src/build_charts.py   (needs matplotlib)
"""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
OUT = ROOT / "docs" / "charts"
BLUE, RED, GREY = "#2f6db5", "#c0392b", "#8a8f98"


def read(name):
    with (RESULTS / name).open() as f:
        return list(csv.DictReader(f))


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=130)
    plt.close(fig)


def monthly_revenue():
    rows = read("monthly_revenue_trend.csv")
    months = [r["month"] for r in rows]
    rev = [float(r["revenue_brl"]) / 1000 for r in rows]
    fig, ax = plt.subplots(figsize=(9, 4))
    colors = [RED if m == "2017-11" else BLUE for m in months]
    ax.bar(range(len(months)), rev, color=colors)
    ax.set_xticks(range(len(months)))
    ax.set_xticklabels(months, rotation=70, fontsize=8)
    ax.set_ylabel("Delivered-item revenue (BRL thousand)")
    ax.set_title("Monthly revenue: Black Friday 2017-11 is the peak (red)")
    save(fig, "monthly_revenue.png")


def review_vs_lateness():
    rows = read("review_score_vs_lateness.csv")
    labels = [r["delivery_bucket"] for r in rows]
    scores = [float(r["avg_review_score"]) for r in rows]
    fig, ax = plt.subplots(figsize=(8, 4))
    bars = ax.bar(labels, scores, color=[BLUE] + [RED] * (len(rows) - 1))
    for b, s, r in zip(bars, scores, rows):
        ax.text(b.get_x() + b.get_width() / 2, s + 0.05,
                f"{s:.2f}\n(n={int(r['reviews']):,})", ha="center", fontsize=8)
    ax.set_ylim(0, 5)
    ax.set_ylabel("Average review score")
    ax.set_title("Review score drops once delivery is late")
    plt.setp(ax.get_xticklabels(), fontsize=8)
    save(fig, "review_vs_lateness.png")


def segment_revenue_share():
    rows = read("segment_summary.csv")
    labels = [r["segment"].replace("_", " ") for r in rows]
    cust = [float(r["customer_pct"]) for r in rows]
    rev = [float(r["revenue_pct"]) for r in rows]
    y = range(len(rows))
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.barh([i + 0.2 for i in y], cust, height=0.4, color=GREY,
            label="% of customers")
    ax.barh([i - 0.2 for i in y], rev, height=0.4, color=BLUE,
            label="% of revenue")
    ax.set_yticks(list(y))
    ax.set_yticklabels(labels, fontsize=9)
    ax.invert_yaxis()
    ax.set_xlabel("Percent")
    ax.set_title("Customer segments: share of customers vs share of revenue")
    ax.legend()
    save(fig, "segment_revenue_share.png")


def seller_lateness_distribution():
    rows = read("seller_lateness.csv")
    rates = [float(r["late_pct"]) for r in rows]
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.hist(rates, bins=20, color=BLUE)
    ax.set_xlabel("Late-delivery rate per seller (%)")
    ax.set_ylabel(f"Sellers (n={len(rows)}, 30+ delivered orders)")
    ax.set_title("Late-delivery rate varies widely across sellers")
    save(fig, "seller_lateness.png")


def payment_instalments():
    """Two panels: instalments track basket size, not satisfaction."""
    rows = read("installment_summary.csv")
    bands = [r["band"] for r in rows]
    aov = [float(r["avg_order_value"]) for r in rows]
    reviews = [float(r["avg_review_score"]) for r in rows]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))

    bars = ax1.bar(bands, aov, color=BLUE)
    for b, v in zip(bars, aov):
        ax1.text(b.get_x() + b.get_width() / 2, v + 6, f"R$ {v:,.0f}",
                 ha="center", fontsize=8)
    ax1.set_ylabel("Average order value (BRL)")
    ax1.set_xlabel("Instalments")
    ax1.set_title("Basket size rises with instalments")
    ax1.set_ylim(0, max(aov) * 1.18)

    within = read("installment_review_within_value.csv")
    for band, colour, marker in [("100-300", BLUE, "o"), ("500+", RED, "s")]:
        points = [(r["installment_band"], float(r["avg_review_score"]))
                  for r in within if r["value_band"] == band
                  and r["installment_band"] != "13+"]
        order = [b for b in bands if b in [p[0] for p in points]]
        ys = [dict(points)[b] for b in order]
        ax2.plot(order, ys, marker=marker, color=colour, label=f"order value R$ {band}")
    ax2.set_ylim(3.6, 4.3)
    ax2.set_xlabel("Instalments")
    ax2.set_ylabel("Average review score")
    ax2.set_title("Inside a value band, instalments barely move reviews")
    ax2.legend(fontsize=8)

    save(fig, "payment_instalments.png")


def review_lateness_ci():
    """Same claim as review_vs_lateness.png, with 95% bootstrap intervals."""
    rows = read("review_lateness_ci.csv")
    labels = [r["delivery_bucket"] for r in rows]
    means = [float(r["avg_review_score"]) for r in rows]
    lows = [float(r["ci95_low"]) for r in rows]
    highs = [float(r["ci95_high"]) for r in rows]
    n = [int(r["reviews"]) for r in rows]
    err_low = [m - l for m, l in zip(means, lows)]
    err_high = [h - m for m, h in zip(means, highs)]

    fig, ax = plt.subplots(figsize=(9, 4.4))
    colours = [BLUE] + [RED] * (len(rows) - 1)
    bars = ax.bar(labels, means, color=colours,
                  yerr=[err_low, err_high], capsize=5,
                  error_kw={"ecolor": "#333333", "lw": 1})
    for bar, m, lo, hi, count in zip(bars, means, lows, highs, n):
        ax.text(bar.get_x() + bar.get_width() / 2, hi + 0.08,
                f"{m:.2f}\n[{lo:.2f}, {hi:.2f}]\nn={count:,}",
                ha="center", fontsize=7.5)
    ax.set_ylim(0, 5.4)
    ax.set_ylabel("Average review score")
    ax.set_title("Every late bucket sits clearly below on-time (95% bootstrap intervals)")
    save(fig, "review_lateness_ci.png")


if __name__ == "__main__":
    monthly_revenue()
    review_vs_lateness()
    segment_revenue_share()
    seller_lateness_distribution()
    payment_instalments()
    review_lateness_ci()
    print("wrote 6 charts to", OUT)
