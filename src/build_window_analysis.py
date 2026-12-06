"""Stage 6: window-function and CTE deep dive on the Olist SQLite database.

Reads data/processed/olist.db (built by src/build_dataset.py) and writes four
CSVs to results/:

- monthly_growth_windows.csv   Monthly revenue with LAG growth, a 3-month
                               moving average and a running total.
- top_sellers_by_state.csv     Top 3 sellers by revenue inside each seller state.
- repeat_purchase_gap.csv      Days between a customer's 1st and 2nd order.
- delivery_days_by_state.csv   Median and average delivery time per customer state.

Every query uses a window function (LAG, ROW_NUMBER, SUM OVER with a frame,
COUNT OVER PARTITION). Delivered orders only, same convention as stages 2-5.

Run: python src/build_window_analysis.py
"""

import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "olist.db"
RESULTS_DIR = ROOT / "results"

# LAG(x) looks at the previous row in the window order, so each month can be
# compared to the month before it without a self-join. The frame
# "ROWS BETWEEN 2 PRECEDING AND CURRENT ROW" averages this month and the two
# before it. The first months have fewer rows, so the moving average there is
# over 1 or 2 months, and the first growth value is NULL (no previous month).
MONTHLY_GROWTH_SQL = """
WITH monthly AS (
    SELECT
        strftime('%Y-%m', o.order_purchase_timestamp) AS month,
        SUM(oi.price) AS revenue
    FROM order_items oi
    JOIN orders o ON o.order_id = oi.order_id AND o.order_status = 'delivered'
    GROUP BY month
)
SELECT
    month,
    ROUND(revenue, 2) AS revenue_brl,
    ROUND(LAG(revenue) OVER (ORDER BY month), 2) AS prev_month_revenue_brl,
    ROUND(100.0 * (revenue - LAG(revenue) OVER (ORDER BY month))
          / LAG(revenue) OVER (ORDER BY month), 1) AS mom_growth_pct,
    ROUND(AVG(revenue) OVER (ORDER BY month
          ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) AS moving_avg_3m_brl,
    ROUND(SUM(revenue) OVER (ORDER BY month), 2) AS running_total_brl
FROM monthly
ORDER BY month;
"""

# ROW_NUMBER() OVER (PARTITION BY state ORDER BY revenue DESC) restarts the
# numbering inside each state, so "rn <= 3" keeps the top 3 per state. The
# seller_id tie-break makes the order deterministic. Window functions run
# after GROUP BY, which is why the ranking sits in a second CTE.
TOP_SELLERS_SQL = """
WITH seller_revenue AS (
    SELECT
        s.seller_state AS state,
        s.seller_id,
        COUNT(DISTINCT o.order_id) AS orders,
        SUM(oi.price) AS revenue
    FROM order_items oi
    JOIN orders o ON o.order_id = oi.order_id AND o.order_status = 'delivered'
    JOIN sellers s ON s.seller_id = oi.seller_id
    GROUP BY s.seller_state, s.seller_id
),
ranked AS (
    SELECT
        state, seller_id, orders, revenue,
        ROW_NUMBER() OVER (PARTITION BY state
                           ORDER BY revenue DESC, seller_id) AS rn,
        ROUND(100.0 * revenue / SUM(revenue) OVER (PARTITION BY state), 1)
            AS pct_of_state_revenue
    FROM seller_revenue
)
SELECT state, rn AS rank_in_state, seller_id, orders,
       ROUND(revenue, 2) AS revenue_brl, pct_of_state_revenue
FROM ranked
WHERE rn <= 3
ORDER BY state, rn;
"""

# customer_unique_id identifies a person; customer_id changes per order.
# ROW_NUMBER numbers each person's delivered orders by purchase time, and LAG
# gives the previous order's time. Keeping rn = 2 leaves exactly one row per
# repeat customer: the gap between their first and second order.
REPEAT_GAP_SQL = """
WITH person_orders AS (
    SELECT
        c.customer_unique_id AS person,
        o.order_id,
        o.order_purchase_timestamp AS ts,
        ROW_NUMBER() OVER (PARTITION BY c.customer_unique_id
                           ORDER BY o.order_purchase_timestamp, o.order_id) AS rn,
        LAG(o.order_purchase_timestamp) OVER (
            PARTITION BY c.customer_unique_id
            ORDER BY o.order_purchase_timestamp, o.order_id) AS prev_ts
    FROM orders o
    JOIN customers c ON c.customer_id = o.customer_id
    WHERE o.order_status = 'delivered'
),
gaps AS (
    SELECT person, julianday(ts) - julianday(prev_ts) AS gap_days
    FROM person_orders
    WHERE rn = 2
)
SELECT
    CASE
        WHEN gap_days < 1 THEN 'under 24 hours'
        WHEN gap_days <= 30 THEN '1-30 days'
        WHEN gap_days <= 90 THEN '31-90 days'
        WHEN gap_days <= 180 THEN '91-180 days'
        ELSE 'over 180 days'
    END AS gap_bucket,
    COUNT(*) AS repeat_customers,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_of_repeat_customers
FROM gaps
GROUP BY gap_bucket
ORDER BY MIN(gap_days);
"""

# SQLite has no MEDIAN. Number the rows per state in sorted order and count
# them with COUNT(*) OVER (PARTITION BY state); the median is the middle row
# (odd count) or the mean of the two middle rows (even count).
DELIVERY_DAYS_SQL = """
WITH delivery AS (
    SELECT
        c.customer_state AS state,
        julianday(o.order_delivered_customer_date)
            - julianday(o.order_purchase_timestamp) AS days
    FROM orders o
    JOIN customers c ON c.customer_id = o.customer_id
    WHERE o.order_status = 'delivered'
      AND o.order_delivered_customer_date IS NOT NULL
),
numbered AS (
    SELECT
        state, days,
        ROW_NUMBER() OVER (PARTITION BY state ORDER BY days) AS rn,
        COUNT(*) OVER (PARTITION BY state) AS n
    FROM delivery
)
SELECT
    state,
    MAX(n) AS delivered_orders,
    ROUND(AVG(CASE WHEN rn IN ((n + 1) / 2, (n + 2) / 2) THEN days END), 1)
        AS median_days,
    ROUND(AVG(days), 1) AS avg_days
FROM numbered
GROUP BY state
ORDER BY median_days DESC, state;
"""

OUTPUTS = [
    ("monthly_growth_windows.csv", MONTHLY_GROWTH_SQL),
    ("top_sellers_by_state.csv", TOP_SELLERS_SQL),
    ("repeat_purchase_gap.csv", REPEAT_GAP_SQL),
    ("delivery_days_by_state.csv", DELIVERY_DAYS_SQL),
]


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit("Missing database. Run src/build_dataset.py first.")
    RESULTS_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    for name, sql in OUTPUTS:
        cur = conn.execute(sql)
        header = [d[0] for d in cur.description]
        rows = cur.fetchall()
        with (RESULTS_DIR / name).open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
        print(f"{name}: {len(rows)} rows")


if __name__ == "__main__":
    main()
