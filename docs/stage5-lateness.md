# Stage 5: where late deliveries come from (sellers and categories)

Stage 3 showed that late delivery destroys review scores. Stage 5 asks who
is late. Built by `src/build_lateness.py` into `results/seller_lateness.csv`,
`results/category_lateness.csv` and `results/lateness_summary.csv`; checked
by `tests/test_lateness.py` (7 tests, every figure recomputed from the
database in plain Python).

## Method

- Delivered orders with a recorded delivery date only. An order is late
  when the customer delivery date is after the estimated date (the same
  rule as stage 3).
- An order with items from several sellers counts once per seller, and once
  per category. Rows are seller-order and category-order pairs. This gives
  97,811 seller-order pairs, 7,844 of them late (8.0%).
- Sellers need 30+ delivered orders to be ranked (627 of 2,970 sellers,
  83% of seller-order pairs); categories need 100+ (52 categories). Smaller
  groups give rates that move by several points on one order.

## Findings

- **Lateness is spread wide, not owned by a few sellers.** The median ranked
  seller is late on 6.6% of orders, the 90th percentile on 14.6%, the worst
  seller on 34.9%. 32 of 627 ranked sellers had no late order.
- **The worst tenth of sellers is over-represented but does not explain most
  lateness.** The 62 worst ranked sellers handle 6.0% of ranked orders and
  cause 14.3% of ranked late orders (late rate 19.0% against 8.0% overall).
  Fixing them would remove about one in seven late orders, not most of them.
- **Categories differ about threefold.** Among 52 categories with 100+
  orders, audio is late 12.9% of the time, food 10.0%, and the best
  (air_conditioning) 4.1%. Categories near the top with only 100-120 orders
  (such as fashion_underwear_beach, 12.8%) are noisy.

Chart: [seller lateness distribution](charts/seller_lateness.png).

## Recommendation this supports

Use a seller late-rate scorecard (30+ orders) to target seller coaching or
promise-date padding, starting with the worst tenth, and expect it to
address a minority of late orders. The bulk sits in the middle of the
distribution, so a platform-wide promise-date fix (stage 3's state view) is
still needed.

## Limitations

- Late rate is a count of orders, not of days late; a seller can be rarely
  but severely late.
- Customer state, seller state and carrier effects are not separated, so a
  seller's rate partly reflects where its customers live.
- These tables show association, not cause.
