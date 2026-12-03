# Stage 4: customer segmentation

RFM-style segmentation of the 93,358 unique customers with at least one
delivered order. Built by `src/build_segmentation.py` into
`results/customer_segments.csv` (one row per customer) and
`results/segment_summary.csv`; checked by `tests/test_segmentation.py`
(12 tests, every figure recomputed from the database in plain Python).

## Method

Customers are keyed by `customer_unique_id`: Olist issues a new
`customer_id` for every order, so the unique id is the only way to
recognise a returning customer. Measures over delivered orders only,
matching the convention of the earlier stages:

- **Recency**: days from the customer's last delivered purchase to the
  dataset reference date (2018-08-30, the day after the last delivered
  purchase in the data).
- **Frequency**: distinct delivered orders. Only 3.0% of customers order
  more than once in this dataset, so frequency cannot be split into
  quintiles; it is used as a repeat/one-time flag instead.
- **Monetary**: total item price (freight excluded), the same revenue
  convention as stages 2-3.

Recency and monetary value are scored as quintiles (1-5, 5 = most recent
/ highest spend). Segments, in priority order:

| Segment | Rule | Customers | Share |
| --- | --- | --- | --- |
| champions | repeat, recency quintile 4-5 | 1,202 | 1.3% |
| at_risk_repeat | repeat, recency quintile 1-3 | 1,599 | 1.7% |
| big_one_time_spenders | one-time, top monetary quintile | 17,253 | 18.5% |
| recent_one_time | one-time, most recent recency quintile | 14,641 | 15.7% |
| core_one_time | one-time, middle recency quintiles | 29,338 | 31.4% |
| hibernating_one_time | one-time, oldest recency quintiles | 29,325 | 31.4% |

## Headline findings

- **Olist is a one-time-buyer marketplace.** 90,557 of 93,358 customers
  (97.0%) placed exactly one delivered order in 2016-2018. Repeat buyers
  are 3.0% of customers and 5.5% of revenue (BRL 728,409 of BRL 13.22M).
- **Repeat buyers spend more per customer.** Champions average BRL 270.97
  and at-risk repeat buyers BRL 251.85 in total spend, against roughly
  BRL 76-77 for the average one-time buyer outside the top spend
  quintile. Acquiring a second order is where the value is.
- **The top spend quintile of one-time buyers carries the business.**
  17,253 big one-time spenders (18.5% of customers) account for 52.3% of
  all delivered-item revenue (BRL 6.91M), averaging BRL 400.51 each.
- **Recency separates the repeat base cleanly.** Champions bought again
  within the last two recency quintiles (89 days on average); the
  at-risk repeat group averages 320 days since their last order and 2.08
  lifetime orders.

## What an operations team would do with this

- The 1,599 **at-risk repeat** customers are the cheapest win-back
  audience in the data: proven multi-order buyers, average past spend
  BRL 251.85, no recent purchase. A reactivation campaign targets them
  before the larger one-time groups.
- The **big one-time spenders** justify a post-purchase flow aimed at a
  second order: their first basket (BRL 400.51 average) is already
  larger than a champion's lifetime spend.

## Limitations

- The dataset window ends in August 2018, so "recent" is relative to
  that date; recency says nothing about today's behaviour.
- Payment method, marketing source and product mix are not used here, so
  segments describe purchase behaviour only.
