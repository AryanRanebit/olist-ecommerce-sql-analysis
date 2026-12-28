# olist-ecommerce-sql-analysis

SQL analysis of the Brazilian e-commerce dataset (Kaggle Olist): revenue categories, delivery trends, customer ratings, customer segmentation and late-delivery sources.

**Status: complete - seven analysis stages plus final recommendations.**

- Stage 1 (done): reproducible data pipeline - fetch the nine Olist CSVs,
  load them into a local SQLite database (`data/processed/olist.db`) and run
  integrity checks (20 passing tests). Methods and results:
  [docs/data-pipeline.md](docs/data-pipeline.md).
- Stage 2 (done): first SQL analysis tables - revenue by product category,
  delivery performance and review scores (27 passing tests). Methods and
  headline findings: [docs/stage2-analysis.md](docs/stage2-analysis.md).
- Stage 3 (done): monthly revenue trend, freight share and review score
  vs delivery lateness (41 passing tests). Methods and headline findings:
  [docs/stage3-time-freight.md](docs/stage3-time-freight.md).
- Stage 4 (done): RFM-style customer segmentation - 97% one-time buyers,
  repeat buyers are 3% of customers and spend ~3.5x more per customer
  (53 passing tests). Methods and headline findings:
  [docs/stage4-segmentation.md](docs/stage4-segmentation.md).
- Stage 5 (done): where late deliveries come from - late rate per seller
  and category. Lateness is spread wide: the worst tenth of sellers is late
  19.0% of the time but causes only 14.3% of late orders (60 passing
  tests). Methods and findings: [docs/stage5-lateness.md](docs/stage5-lateness.md).
- Stage 6 (done): window-function deep dive - month-over-month growth with
  `LAG`, top 3 sellers per state, days between a customer's first and second
  order, median delivery time per state (68 passing tests). Methods,
  findings and interview practice questions:
  [docs/stage6-window-functions.md](docs/stage6-window-functions.md).
- Stage 7 (done): payment behaviour - 75.4% of orders pay by credit card
  (78.4% of value); instalments track basket size (average order value
  R$ 121 at one payment to R$ 416 at 13+), and the apparent review decline
  with instalments disappears inside an order-value band, so it is basket
  size, not payment terms. Payments reconcile with items + freight for
  99.6% of orders (76 passing tests). Methods and findings:
  [docs/stage7-payments.md](docs/stage7-payments.md).
- Statistical checks (done): 95% bootstrap intervals around the review-score
  claims, which confirm every late bucket sits clearly below on-time and
  correct one hedge in stage 3 - the 345-review over-30-days bucket really is
  higher than the 8-30 day buckets (+0.27, interval +0.11 to +0.44), so it is
  not sampling noise (87 passing tests). Methods and the correction:
  [docs/statistical-checks.md](docs/statistical-checks.md).
- Final findings and recommendations:
  [docs/final-recommendations.md](docs/final-recommendations.md).

## Summary

Analysis of ~100k real Olist marketplace orders (2016-2018) in SQL on
SQLite, built as a reproducible pipeline with 87 independent tests. Main
findings: R$ 13.22M delivered revenue with a Black Friday 2017 peak;
orders delivered 8-30 days late average 1.6-1.8 stars against 4.29
on time; 97% of customers order only once; the worst tenth of sellers is
late on 19.0% of orders but causes 14.3% of all late orders; credit card
carries 78.4% of payment value, and instalments follow basket size rather
than explaining lower review scores.

## Charts

![Monthly revenue](docs/charts/monthly_revenue.png)
![Review score vs lateness](docs/charts/review_vs_lateness.png)
![Segment revenue share](docs/charts/segment_revenue_share.png)
![Instalments and basket size](docs/charts/payment_instalments.png)
![Review score by lateness with 95% intervals](docs/charts/review_lateness_ci.png)

## Interactive dashboard

A self-contained, offline HTML dashboard (Python + Plotly, not Power BI or Looker Studio) built from the same SQL results: [docs/dashboard/olist_dashboard.html](docs/dashboard/olist_dashboard.html). Download it and open it in a browser. It has period, state and category filters, KPI cards with period-over-period deltas, a state map, and a cohort repeat-purchase view.

![Dashboard summary page](docs/dashboard/screenshots/summary.png)

Notes: the dashboard counts 96,470 delivered orders that have a delivery date (the 8 without one are excluded), so its order-level late rate is 8.1%, against 8.0% at seller-order level in the SQL results. The segment, cohort and repeat-gap views are not affected by the filters. The HTML is about 8.7 MB because it embeds the Plotly library and the data. Rebuild: `python src/dashboard/prep.py && python src/dashboard/build.py`.

## SQL techniques used

- CTEs and multi-table joins across orders, items, customers, products,
  sellers and reviews (`src/build_analysis.py`, `src/build_time_freight.py`).
- Window functions: `NTILE(5)` quintile scoring for recency and spend
  (`src/build_segmentation.py`); `LAG`, `ROW_NUMBER`, moving average,
  running total, `COUNT/SUM OVER (PARTITION BY ...)` and a hand-built median
  (`src/build_window_analysis.py`).
- Conditional aggregation and `CASE` bucketing for lateness bands and
  customer segments.
- `COALESCE` fallbacks for the two untranslated categories and
  `SELECT DISTINCT` pair counting to avoid double-counting multi-item orders.
- Every analysis table is re-derived in plain Python by the tests, so the
  SQL is checked against an independent calculation.

## Data source and license

- Code: [MIT License](LICENSE).
- Dataset: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
  (Kaggle, Version 2): ~100k real, anonymised orders from 2016-2018 across
  Brazilian marketplaces.
- License: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
  Attribution: data provided by Olist. Non-commercial use only, derivatives
  under the same license.
- CSVs are pulled from a public GitHub mirror because Kaggle requires a
  signed-in account for downloads; the mirror content is verified against
  the canonical row counts in `src/build_dataset.py`.
- Raw CSVs and the built database are not committed (121 MB); they are
  regenerated with the two commands below.

## Reproduce

```bash
pip install -r requirements.txt
python src/fetch_data.py     # downloads raw CSVs into data/raw/
python src/build_dataset.py  # builds data/processed/olist.db + checks
python src/build_analysis.py     # writes results/*.csv analysis tables
python src/build_time_freight.py # trend, freight and lateness tables
python src/build_segmentation.py   # customer segmentation tables
python src/build_lateness.py       # seller and category lateness tables
python src/build_window_analysis.py # Stage 6 window-function tables
python src/build_payments.py       # Stage 7 payment behaviour tables
python src/build_stats.py          # bootstrap intervals for the review claims
python src/build_charts.py         # README charts (needs matplotlib)
python -m pytest tests/ -q       # 87 integrity + analysis tests
```
