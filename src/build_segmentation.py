"""Stage 4: customer segmentation on the Olist SQLite database.

Reads data/processed/olist.db (built by src/build_dataset.py) and writes
two CSVs to results/:

- customer_segments.csv  One row per unique customer: orders, recency,
  monetary value, R/M quintile scores and the assigned segment.
- segment_summary.csv    Customers, average behaviour and revenue share
  per segment.

Method: RFM-style segmentation over delivered orders only, matching the
delivered-only convention of the earlier stages. Customers are keyed by
customer_unique_id (Olist issues a new customer_id per order, so the
unique id is the only way to recognise a returning customer).

Only ~3% of customers order more than once in this dataset, so the
frequency dimension cannot be split into quintiles. It is used as a
repeat/one-time flag instead; recency and monetary value are scored as
quintiles (1-5). Segments:

- champions              repeat buyers, most recent two recency quintiles
- at_risk_repeat         repeat buyers, older three recency quintiles
- big_one_time_spenders  one-time buyers, top monetary quintile
- recent_one_time        one-time buyers, most recent recency quintile
- core_one_time          one-time buyers, middle two recency quintiles
- hibernating_one_time   one-time buyers, oldest two recency quintiles

Monetary value is the sum of item prices (freight excluded), the same
revenue convention as src/build_analysis.py and src/build_time_freight.py.
Recency is measured in days from the customer's last delivered purchase
to the dataset reference date (the day after the last delivered purchase
in the data).

Run: python src/build_segmentation.py
"""

import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "olist.db"
RESULTS_DIR = ROOT / "results"

SEGMENTS = [
    "champions",
    "at_risk_repeat",
    "big_one_time_spenders",
    "recent_one_time",
    "core_one_time",
    "hibernating_one_time",
]

# Per-customer RFM measures over delivered orders, keyed by the unique
# customer id. Recency is days between the customer's last purchase and
# the reference date (MAX purchase timestamp + 1 day).
CUSTOMER_RFM_SQL = """
WITH delivered AS (
    SELECT
        c.customer_unique_id,
        o.order_id,
        o.order_purchase_timestamp,
        oi.price
    FROM order_items oi
    JOIN orders o ON o.order_id = oi.order_id AND o.order_status = 'delivered'
    JOIN customers c ON c.customer_id = o.customer_id
),
per_customer AS (
    SELECT
        customer_unique_id,
        COUNT(DISTINCT order_id) AS orders,
        ROUND(SUM(price), 2) AS monetary_brl,
        MAX(order_purchase_timestamp) AS last_purchase
    FROM delivered
    GROUP BY customer_unique_id
),
scored AS (
    SELECT
        customer_unique_id,
        orders,
        monetary_brl,
        CAST(julianday(
            (SELECT date(MAX(order_purchase_timestamp), '+1 day')
             FROM orders WHERE order_status = 'delivered')
        ) - julianday(date(last_purchase)) AS INTEGER) AS recency_days
    FROM per_customer
)
SELECT
    customer_unique_id,
    orders,
    recency_days,
    monetary_brl,
    NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
    NTILE(5) OVER (ORDER BY monetary_brl ASC) AS m_score
FROM scored;
"""

SEGMENT_CASE_SQL = """
CASE
    WHEN orders >= 2 AND r_score >= 4 THEN 'champions'
    WHEN orders >= 2 THEN 'at_risk_repeat'
    WHEN m_score = 5 THEN 'big_one_time_spenders'
    WHEN r_score = 5 THEN 'recent_one_time'
    WHEN r_score >= 3 THEN 'core_one_time'
    ELSE 'hibernating_one_time'
END
"""


def assign_segment(orders, r_score, m_score):
    """Mirror of SEGMENT_CASE_SQL, kept for tests and clarity."""
    if orders >= 2 and r_score >= 4:
        return "champions"
    if orders >= 2:
        return "at_risk_repeat"
    if m_score == 5:
        return "big_one_time_spenders"
    if r_score == 5:
        return "recent_one_time"
    if r_score >= 3:
        return "core_one_time"
    return "hibernating_one_time"


def main():
    db = sqlite3.connect(DB_PATH)
    rows = db.execute(CUSTOMER_RFM_SQL).fetchall()
    if not rows:
        raise SystemExit("no delivered orders found - run src/build_dataset.py first")

    customers = []
    for unique_id, orders, recency_days, monetary, r_score, m_score in rows:
        customers.append({
            "customer_unique_id": unique_id,
            "orders": orders,
            "recency_days": recency_days,
            "monetary_brl": f"{monetary:.2f}",
            "r_score": r_score,
            "m_score": m_score,
            "segment": assign_segment(orders, r_score, m_score),
        })
    customers.sort(key=lambda r: (r["segment"], -float(r["monetary_brl"])))

    total_customers = len(customers)
    total_revenue = sum(float(c["monetary_brl"]) for c in customers)
    summary = []
    for segment in SEGMENTS:
        members = [c for c in customers if c["segment"] == segment]
        if not members:
            continue
        revenue = sum(float(c["monetary_brl"]) for c in members)
        summary.append({
            "segment": segment,
            "customers": len(members),
            "customer_pct": f"{100.0 * len(members) / total_customers:.1f}",
            "avg_recency_days": f"{sum(c['recency_days'] for c in members) / len(members):.1f}",
            "avg_orders": f"{sum(c['orders'] for c in members) / len(members):.2f}",
            "avg_monetary_brl": f"{revenue / len(members):.2f}",
            "revenue_brl": f"{revenue:.2f}",
            "revenue_pct": f"{100.0 * revenue / total_revenue:.1f}",
        })
    # largest revenue share first
    summary.sort(key=lambda r: -float(r["revenue_pct"]))

    RESULTS_DIR.mkdir(exist_ok=True)
    seg_path = RESULTS_DIR / "customer_segments.csv"
    with seg_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "customer_unique_id", "orders", "recency_days",
            "monetary_brl", "r_score", "m_score", "segment",
        ])
        writer.writeheader()
        writer.writerows(customers)

    sum_path = RESULTS_DIR / "segment_summary.csv"
    with sum_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "segment", "customers", "customer_pct", "avg_recency_days",
            "avg_orders", "avg_monetary_brl", "revenue_brl", "revenue_pct",
        ])
        writer.writeheader()
        writer.writerows(summary)

    print(f"customers segmented: {total_customers}")
    for row in summary:
        print(f"  {row['segment']}: {row['customers']} customers, "
              f"{row['revenue_pct']}% of revenue")
    print(f"wrote {seg_path} and {sum_path}")


if __name__ == "__main__":
    main()
