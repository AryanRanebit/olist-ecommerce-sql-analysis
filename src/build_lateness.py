"""Stage 5: where do late deliveries come from? Sellers and categories.

Reads data/processed/olist.db and writes to results/:

- seller_lateness.csv    Late-delivery rate per seller (sellers with at
  least 30 delivered orders).
- category_lateness.csv  Late-delivery rate per product category
  (categories with at least 100 delivered orders).
- lateness_summary.csv   Headline concentration statistics.

Definitions. An order is late when the customer delivery date is after the
estimated delivery date (ISO text comparison, as in stage 3). Only
delivered orders with a recorded delivery date are counted. An order with
items from several sellers counts once for each seller; likewise once per
category. Seller and category rows therefore describe seller-order and
category-order pairs, not distinct orders.

Run: python src/build_lateness.py
"""

import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "olist.db"
RESULTS_DIR = ROOT / "results"

MIN_SELLER_ORDERS = 30
MIN_CATEGORY_ORDERS = 100

SELLER_SQL = """
WITH pairs AS (
    SELECT DISTINCT oi.seller_id, o.order_id,
        o.order_delivered_customer_date > o.order_estimated_delivery_date AS late
    FROM order_items oi
    JOIN orders o ON o.order_id = oi.order_id
        AND o.order_status = 'delivered'
        AND o.order_delivered_customer_date IS NOT NULL
)
SELECT seller_id, COUNT(*) AS orders, SUM(late) AS late_orders
FROM pairs GROUP BY seller_id;
"""

CATEGORY_SQL = """
WITH pairs AS (
    SELECT DISTINCT
        COALESCE(t.product_category_name_english, p.product_category_name,
                 '(unknown)') AS category,
        o.order_id,
        o.order_delivered_customer_date > o.order_estimated_delivery_date AS late
    FROM order_items oi
    JOIN orders o ON o.order_id = oi.order_id
        AND o.order_status = 'delivered'
        AND o.order_delivered_customer_date IS NOT NULL
    LEFT JOIN products p ON p.product_id = oi.product_id
    LEFT JOIN category_translation t
        ON t.product_category_name = p.product_category_name
)
SELECT category, COUNT(*) AS orders, SUM(late) AS late_orders
FROM pairs GROUP BY category;
"""


def pct(a, b):
    return 100.0 * a / b


def write(path, fields, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main():
    db = sqlite3.connect(DB_PATH)
    RESULTS_DIR.mkdir(exist_ok=True)

    sellers_all = db.execute(SELLER_SQL).fetchall()
    total_pairs = sum(r[1] for r in sellers_all)
    total_late = sum(r[2] for r in sellers_all)
    sellers = [r for r in sellers_all if r[1] >= MIN_SELLER_ORDERS]
    sellers.sort(key=lambda r: (-r[2] / r[1], -r[1], r[0]))
    write(RESULTS_DIR / "seller_lateness.csv",
          ["seller_id", "delivered_orders", "late_orders", "late_pct"],
          [{"seller_id": s, "delivered_orders": n, "late_orders": l,
            "late_pct": f"{pct(l, n):.1f}"} for s, n, l in sellers])

    cats = [r for r in db.execute(CATEGORY_SQL).fetchall()
            if r[1] >= MIN_CATEGORY_ORDERS]
    cats.sort(key=lambda r: (-r[2] / r[1], -r[1], r[0]))
    write(RESULTS_DIR / "category_lateness.csv",
          ["category", "delivered_orders", "late_orders", "late_pct"],
          [{"category": c, "delivered_orders": n, "late_orders": l,
            "late_pct": f"{pct(l, n):.1f}"} for c, n, l in cats])

    rates = sorted(l / n for _, n, l in sellers)
    mid = len(rates) // 2
    median = rates[mid] if len(rates) % 2 else (rates[mid - 1] + rates[mid]) / 2
    p90 = rates[int(0.9 * len(rates))]
    worst = sellers[: len(sellers) // 10]
    big_orders = sum(n for _, n, _ in sellers)
    big_late = sum(l for _, _, l in sellers)
    summary = [
        ("seller_order_pairs", total_pairs),
        ("late_seller_order_pairs", total_late),
        ("late_pct_all", f"{pct(total_late, total_pairs):.1f}"),
        ("sellers_total", len(sellers_all)),
        (f"sellers_with_{MIN_SELLER_ORDERS}plus_orders", len(sellers)),
        ("median_seller_late_pct", f"{100 * median:.1f}"),
        ("p90_seller_late_pct", f"{100 * p90:.1f}"),
        ("worst_decile_sellers", len(worst)),
        ("worst_decile_share_of_orders_pct",
         f"{pct(sum(n for _, n, _ in worst), big_orders):.1f}"),
        ("worst_decile_share_of_late_orders_pct",
         f"{pct(sum(l for _, _, l in worst), big_late):.1f}"),
        ("worst_decile_late_pct",
         f"{pct(sum(l for _, _, l in worst), sum(n for _, n, _ in worst)):.1f}"),
    ]
    write(RESULTS_DIR / "lateness_summary.csv", ["metric", "value"],
          [{"metric": k, "value": v} for k, v in summary])
    for k, v in summary:
        print(f"  {k}: {v}")
    print(f"categories >= {MIN_CATEGORY_ORDERS} orders: {len(cats)}")


if __name__ == "__main__":
    main()
