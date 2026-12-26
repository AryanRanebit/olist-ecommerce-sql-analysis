"""Stage 7: how do customers pay, and does it change what they spend or say?

The payment table is the one part of the Olist dataset this project had never
analysed. It answers a question a retail analyst actually gets asked: who pays
how, does paying in instalments change order value, and are instalment buyers
less happy?

Reads data/processed/olist.db and writes to results/:

- payment_type_mix.csv        Orders by primary payment type: count, value,
  share, average order value, average review score.
- installment_summary.csv     Orders by instalment band: count, share, average
  order value, average review score, share of orders at R$500+.
- installment_review_within_value.csv  Review score by instalment band inside
  each order-value band, so the value mix cannot explain the difference.
- payment_reconciliation.csv  Data-quality check: orders where the payment
  total does not equal items + freight.

Definitions. An order can carry several payment rows (a voucher plus a card,
for example). The primary type is the type of the largest single payment row,
ties broken by payment_sequential, so every order counts exactly once and the
shares add to 100%. Instalments use the highest value recorded on the order.

Run: python src/build_payments.py
"""

import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "processed" / "olist.db"
RESULTS_DIR = ROOT / "results"

TYPE_SQL = """
WITH primary_payment AS (
    SELECT order_id, payment_type, payment_value,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY payment_value DESC, payment_sequential
        ) AS rn
    FROM order_payments
),
order_totals AS (
    SELECT order_id, SUM(payment_value) AS order_value
    FROM order_payments GROUP BY order_id
),
order_review AS (
    -- A few orders carry more than one review row; average them so an order
    -- still counts once in every table below.
    SELECT order_id, AVG(review_score) AS review_score
    FROM order_reviews GROUP BY order_id
)
SELECT p.payment_type,
       COUNT(*) AS orders,
       ROUND(SUM(t.order_value), 2) AS value,
       ROUND(AVG(t.order_value), 2) AS avg_order_value,
       ROUND(AVG(r.review_score), 2) AS avg_review_score,
       COUNT(r.review_score) AS reviewed_orders
FROM primary_payment p
JOIN order_totals t ON t.order_id = p.order_id
LEFT JOIN order_review r ON r.order_id = p.order_id
WHERE p.rn = 1
GROUP BY p.payment_type
ORDER BY orders DESC;
"""

INSTALLMENT_SQL = """
WITH pay AS (
    SELECT order_id,
           MAX(payment_installments) AS installments,
           SUM(payment_value) AS order_value
    FROM order_payments GROUP BY order_id
),
banded AS (
    SELECT order_id, order_value,
        CASE WHEN installments <= 1 THEN '1'
             WHEN installments <= 3 THEN '2-3'
             WHEN installments <= 6 THEN '4-6'
             WHEN installments <= 12 THEN '7-12'
             ELSE '13+' END AS band,
        installments
    FROM pay
),
order_review AS (
    SELECT order_id, AVG(review_score) AS review_score
    FROM order_reviews GROUP BY order_id
)
SELECT band,
       COUNT(*) AS orders,
       ROUND(AVG(order_value), 2) AS avg_order_value,
       ROUND(AVG(r.review_score), 2) AS avg_review_score,
       COUNT(r.review_score) AS reviewed_orders,
       SUM(CASE WHEN order_value >= 500 THEN 1 ELSE 0 END) AS orders_500plus,
       MIN(installments) AS min_installments
FROM banded b
LEFT JOIN order_review r ON r.order_id = b.order_id
GROUP BY band
ORDER BY min_installments;
"""

REVIEW_WITHIN_VALUE_SQL = """
WITH pay AS (
    SELECT order_id,
           MAX(payment_installments) AS installments,
           SUM(payment_value) AS order_value
    FROM order_payments GROUP BY order_id
),
order_review AS (
    SELECT order_id, AVG(review_score) AS review_score
    FROM order_reviews GROUP BY order_id
),
banded AS (
    SELECT order_id, order_value, installments,
        CASE WHEN installments <= 1 THEN '1'
             WHEN installments <= 3 THEN '2-3'
             WHEN installments <= 6 THEN '4-6'
             WHEN installments <= 12 THEN '7-12'
             ELSE '13+' END AS installment_band,
        CASE WHEN order_value < 100 THEN '<100'
             WHEN order_value < 300 THEN '100-300'
             WHEN order_value < 500 THEN '300-500'
             ELSE '500+' END AS value_band
    FROM pay
)
SELECT b.value_band, b.installment_band,
       COUNT(*) AS orders,
       ROUND(AVG(r.review_score), 2) AS avg_review_score
FROM banded b
JOIN order_review r ON r.order_id = b.order_id
GROUP BY b.value_band, b.installment_band
ORDER BY MIN(b.order_value), MIN(b.installments);
"""

RECONCILIATION_SQL = """
WITH pay AS (
    SELECT order_id, SUM(payment_value) AS paid FROM order_payments GROUP BY 1
),
items AS (
    SELECT order_id, SUM(price + freight_value) AS charged FROM order_items GROUP BY 1
)
SELECT
    COUNT(*) AS orders_compared,
    SUM(ABS(p.paid - i.charged) > 0.01) AS mismatched_orders,
    SUM(p.paid - i.charged > 0.01) AS paid_more,
    SUM(i.charged - p.paid > 0.01) AS paid_less,
    ROUND(MAX(ABS(p.paid - i.charged)), 2) AS largest_gap
FROM pay p JOIN items i ON i.order_id = p.order_id;
"""


def pct(part, whole):
    return round(100.0 * part / whole, 2) if whole else 0.0


def write(path, fields, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {path.relative_to(ROOT)} ({len(rows)} rows)")


def payment_type_mix(con):
    rows = [dict(zip(
        ["payment_type", "orders", "value", "avg_order_value",
         "avg_review_score", "reviewed_orders"], row))
        for row in con.execute(TYPE_SQL)]
    total_orders = sum(r["orders"] for r in rows)
    total_value = sum(r["value"] for r in rows)
    for r in rows:
        r["share_of_orders_pct"] = pct(r["orders"], total_orders)
        r["share_of_value_pct"] = pct(r["value"], total_value)
    return rows, total_orders, total_value


def installment_summary(con):
    rows = [dict(zip(
        ["band", "orders", "avg_order_value", "avg_review_score",
         "reviewed_orders", "orders_500plus", "min_installments"], row))
        for row in con.execute(INSTALLMENT_SQL)]
    total = sum(r["orders"] for r in rows)
    for r in rows:
        r["share_of_orders_pct"] = pct(r["orders"], total)
        r["share_500plus_pct"] = pct(r["orders_500plus"], r["orders"])
        del r["min_installments"]
    return rows, total


def review_within_value(con):
    """Review score by instalment band inside each order-value band.

    The raw average falls as instalments rise; this asks whether that is about
    instalments or about the bigger baskets that tend to use them.
    """
    return [dict(zip(["value_band", "installment_band", "orders",
                      "avg_review_score"], row))
            for row in con.execute(REVIEW_WITHIN_VALUE_SQL)]


def reconciliation(con):
    row = con.execute(RECONCILIATION_SQL).fetchone()
    compared, mismatched, paid_more, paid_less, largest = row
    return [{
        "orders_compared": compared,
        "mismatched_orders": mismatched,
        "mismatch_pct": pct(mismatched, compared),
        "paid_more": paid_more,
        "paid_less": paid_less,
        "largest_gap": largest,
    }]


def main():
    con = sqlite3.connect(DB_PATH)
    RESULTS_DIR.mkdir(exist_ok=True)

    mix, total_orders, total_value = payment_type_mix(con)
    write(RESULTS_DIR / "payment_type_mix.csv",
          ["payment_type", "orders", "share_of_orders_pct", "value",
           "share_of_value_pct", "avg_order_value", "avg_review_score",
           "reviewed_orders"], mix)

    installments, total_installment_orders = installment_summary(con)
    write(RESULTS_DIR / "installment_summary.csv",
          ["band", "orders", "share_of_orders_pct", "avg_order_value",
           "avg_review_score", "reviewed_orders", "orders_500plus",
           "share_500plus_pct"], installments)

    within = review_within_value(con)
    write(RESULTS_DIR / "installment_review_within_value.csv",
          ["value_band", "installment_band", "orders", "avg_review_score"], within)

    write(RESULTS_DIR / "payment_reconciliation.csv",
          ["orders_compared", "mismatched_orders", "mismatch_pct",
           "paid_more", "paid_less", "largest_gap"], reconciliation(con))

    print(f"\n{total_orders:,} orders, R$ {total_value:,.2f} paid")
    for r in mix:
        print(f"  {r['payment_type']:<12} {r['orders']:>7,} orders "
              f"({r['share_of_orders_pct']:>5.1f}%) "
              f"avg R$ {r['avg_order_value']:>7.2f} "
              f"review {r['avg_review_score']}")
    print(f"\nreview by instalment band inside value bands")
    for r in within:
        print(f"  {r['value_band']:>9} {r['installment_band']:>4} "
              f"{r['orders']:>7,} orders review {r['avg_review_score']}")

    print(f"\n{total_installment_orders:,} orders by instalments")
    for r in installments:
        print(f"  {r['band']:>4} {r['orders']:>7,} orders "
              f"({r['share_of_orders_pct']:>5.1f}%) "
              f"avg R$ {r['avg_order_value']:>7.2f} "
              f"review {r['avg_review_score']} "
              f"R$500+ {r['share_500plus_pct']:>5.1f}%")


if __name__ == "__main__":
    main()
