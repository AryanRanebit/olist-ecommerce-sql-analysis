"""Independent checks for the stage 7 payment tables in results/.

Expected values are recomputed from the raw CSVs in plain Python, not by
re-running the analysis SQL, so a bug in the SQL cannot agree with itself.
The module is skipped when results/ has not been built.
"""

import csv
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
RESULTS = ROOT / "results"
MIX_CSV = RESULTS / "payment_type_mix.csv"
INSTALL_CSV = RESULTS / "installment_summary.csv"
WITHIN_CSV = RESULTS / "installment_review_within_value.csv"
RECON_CSV = RESULTS / "payment_reconciliation.csv"

pytestmark = pytest.mark.skipif(
    not (MIX_CSV.exists() and INSTALL_CSV.exists() and WITHIN_CSV.exists()
         and RECON_CSV.exists() and (RAW / "olist_order_payments_dataset.csv").exists()),
    reason="run src/fetch_data.py and src/build_payments.py first",
)


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def band_for(installments):
    if installments <= 1:
        return "1"
    if installments <= 3:
        return "2-3"
    if installments <= 6:
        return "4-6"
    if installments <= 12:
        return "7-12"
    return "13+"


def value_band(value):
    if value < 100:
        return "<100"
    if value < 300:
        return "100-300"
    if value < 500:
        return "300-500"
    return "500+"


@pytest.fixture(scope="module")
def raw_orders():
    """Per order: total paid, primary type, max instalments."""
    rows = defaultdict(list)
    with (RAW / "olist_order_payments_dataset.csv").open() as f:
        for r in csv.DictReader(f):
            rows[r["order_id"]].append((
                int(r["payment_sequential"]),
                r["payment_type"],
                int(r["payment_installments"]),
                float(r["payment_value"]),
            ))
    orders = {}
    for order_id, payments in rows.items():
        total = sum(p[3] for p in payments)
        primary = sorted(payments, key=lambda p: (-p[3], p[0]))[0][1]
        orders[order_id] = {
            "total": total,
            "primary_type": primary,
            "installments": max(p[2] for p in payments),
        }
    return orders


def test_order_count_matches_the_payment_file(raw_orders):
    mix = read_csv(MIX_CSV)
    assert sum(int(r["orders"]) for r in mix) == len(raw_orders)


def test_primary_type_counts_match_a_recount(raw_orders):
    counts = defaultdict(int)
    for order in raw_orders.values():
        counts[order["primary_type"]] += 1
    published = {r["payment_type"]: int(r["orders"]) for r in read_csv(MIX_CSV)}
    assert published == dict(counts)


def test_type_shares_add_to_one_hundred():
    mix = read_csv(MIX_CSV)
    assert sum(float(r["share_of_orders_pct"]) for r in mix) == pytest.approx(100, abs=0.05)
    assert sum(float(r["share_of_value_pct"]) for r in mix) == pytest.approx(100, abs=0.05)


def test_average_order_value_matches_the_recount(raw_orders):
    by_type = defaultdict(list)
    for order in raw_orders.values():
        by_type[order["primary_type"]].append(order["total"])
    published = {r["payment_type"]: float(r["avg_order_value"])
                 for r in read_csv(MIX_CSV)}
    for payment_type, values in by_type.items():
        assert published[payment_type] == pytest.approx(
            round(sum(values) / len(values), 2), abs=0.01
        ), payment_type


def test_installment_bands_match_a_recount(raw_orders):
    counts = defaultdict(int)
    for order in raw_orders.values():
        counts[band_for(order["installments"])] += 1
    published = {r["band"]: int(r["orders"]) for r in read_csv(INSTALL_CSV)}
    assert published == dict(counts)
    assert sum(published.values()) == len(raw_orders)


def test_bigger_baskets_use_more_installments(raw_orders):
    published = {r["band"]: float(r["avg_order_value"]) for r in read_csv(INSTALL_CSV)}
    order = ["1", "2-3", "4-6", "7-12", "13+"]
    values = [published[b] for b in order]
    assert values == sorted(values), "average order value should rise with instalments"


def test_within_value_reviews_are_flat_across_installments(raw_orders):
    """The point of the stage: inside a value band, instalments barely matter."""
    with (RAW / "olist_order_reviews_dataset.csv").open() as f:
        reviews = defaultdict(list)
        for r in csv.DictReader(f):
            if r["review_score"]:
                reviews[r["order_id"]].append(int(r["review_score"]))
    grouped = defaultdict(list)
    for order_id, order in raw_orders.items():
        if order_id not in reviews:
            continue
        score = sum(reviews[order_id]) / len(reviews[order_id])
        grouped[(value_band(order["total"]), band_for(order["installments"]))].append(score)
    published = {(r["value_band"], r["installment_band"]):
                 (int(r["orders"]), float(r["avg_review_score"]))
                 for r in read_csv(WITHIN_CSV)}
    for key, scores in grouped.items():
        orders, avg = published[key]
        assert orders == len(scores), key
        assert avg == pytest.approx(round(sum(scores) / len(scores), 2), abs=0.01), key
    # Inside the R$500+ band the spread across instalment bands is negligible.
    spread = [published[("500+", b)][1] for b in ("1", "2-3", "4-6", "7-12")]
    assert max(spread) - min(spread) < 0.1


def test_reconciliation_matches_a_recount(raw_orders):
    with (RAW / "olist_order_items_dataset.csv").open() as f:
        charged = defaultdict(float)
        for r in csv.DictReader(f):
            charged[r["order_id"]] += float(r["price"]) + float(r["freight_value"])
    compared = mismatched = paid_more = paid_less = 0
    largest = 0.0
    for order_id, total in charged.items():
        if order_id not in raw_orders:
            continue
        compared += 1
        gap = raw_orders[order_id]["total"] - total
        if abs(gap) > 0.01:
            mismatched += 1
            paid_more += gap > 0
            paid_less += gap < 0
            largest = max(largest, abs(gap))
    published = read_csv(RECON_CSV)[0]
    assert int(published["orders_compared"]) == compared
    assert int(published["mismatched_orders"]) == mismatched
    assert int(published["paid_more"]) == paid_more
    assert int(published["paid_less"]) == paid_less
    assert float(published["largest_gap"]) == pytest.approx(round(largest, 2), abs=0.01)
