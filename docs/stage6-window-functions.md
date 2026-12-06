# Stage 6: window functions and CTEs, explained

Stages 1-5 used CTEs and `NTILE`. Stage 6 adds the window functions
interviewers ask about most: `LAG`, `ROW_NUMBER`, running totals, moving
averages and `PARTITION BY`. Built by `src/build_window_analysis.py` into
four CSVs in `results/`; checked by `tests/test_window_analysis.py`
(8 tests, every figure recomputed in plain Python, not by re-running the SQL).

Run: `python src/build_window_analysis.py`, then `python -m pytest`.

## The one idea behind window functions

`GROUP BY` collapses rows into one row per group. A window function keeps
every row and adds a column computed over a "window" of related rows.
`PARTITION BY` picks which rows belong together, `ORDER BY` sets their
order, and an optional frame (`ROWS BETWEEN ...`) limits how far the window
reaches. Window functions run after `GROUP BY`, so a ranking of grouped
results needs a second CTE.

## 1. Month-over-month growth (`LAG`, moving average, running total)

`results/monthly_growth_windows.csv`

- `LAG(revenue) OVER (ORDER BY month)` is last month's revenue on this month's row, with no self-join.
- `AVG(revenue) OVER (ORDER BY month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)` is a 3-month moving average.
- `SUM(revenue) OVER (ORDER BY month)` is a running total.
- Finding: Nov 2017 (Black Friday) was +52.4% over Oct 2017, the largest monthly rise in the second half of 2017. Dec 2017 fell 26.5%. From Jan 2018 revenue stays in a R$ 0.83M-0.98M band, so growth flattened.
- Caveat: `LAG` means "previous row", not "previous calendar month". The dataset has no 2016-11 rows, so 2016-12 compares to 2016-10, and the 2016 growth rates (for example +29,777% in Oct 2016 from a R$ 135 base) are not meaningful. Read growth from 2017 on.

## 2. Top 3 sellers per state (`ROW_NUMBER ... PARTITION BY`)

`results/top_sellers_by_state.csv`

- `ROW_NUMBER() OVER (PARTITION BY state ORDER BY revenue DESC, seller_id)` restarts at 1 in every state. Filtering `rn <= 3` gives the top 3 per state. The `seller_id` tie-break keeps the result deterministic.
- `revenue / SUM(revenue) OVER (PARTITION BY state)` gives each seller's share of its state.
- Finding: in 11 of the 22 seller states, the top seller alone makes 50% or more of that state's revenue. Sao Paulo is the opposite: its top 3 sellers hold only 2.7%, 2.3% and 2.2%.
- `ROW_NUMBER` vs `RANK` vs `DENSE_RANK`: `ROW_NUMBER` never ties, `RANK` ties and skips numbers (1, 1, 3), `DENSE_RANK` ties without skipping (1, 1, 2).

## 3. Days between first and second order (`ROW_NUMBER` + `LAG`)

`results/repeat_purchase_gap.csv`

- Stage 4 found about 3% of customers order again. This table asks how soon.
- `customer_unique_id` is the person. `customer_id` changes with every order, so grouping on it would find no repeat buyers.
- Keeping `rn = 2` leaves one row per repeat customer, with the gap from `LAG` of the purchase time.
- Finding, among 2,801 repeat customers: 30.5% placed the second order within 24 hours of the first (the gap is measured in hours, not calendar dates), 20.0% within 30 days, 17.7% in 31-90 days, 14.6% in 91-180 days, 17.3% after 180 days.
- Hypothesis, not tested here: a second order within 24 hours is more likely a split basket than loyalty. If so, true repeat buying is lower than the 3% in stage 4 suggests. Checking would need basket or payment data to confirm the orders belong together.

## 4. Median delivery time per state (`ROW_NUMBER` + `COUNT OVER`)

`results/delivery_days_by_state.csv`

- SQLite has no `MEDIAN`. Number the rows per state in sorted order, count the rows per state with `COUNT(*) OVER (PARTITION BY state)`, and take the middle row, or the mean of the two middle rows when the count is even.
- Finding: Sao Paulo's median delivery is 7.2 days across 40,494 orders. Amazonas is 25.9 days (145 orders), Roraima 25.0 and Amapa 24.3. Rio de Janeiro is 12.0 and Minas Gerais 10.3.
- Averages are higher than medians in most states because a few very slow deliveries pull the mean up. That is why the median is reported next to the average.

## Practice questions for interviews

Try to write each one without looking, then compare with the script.

1. Show each month's revenue next to the previous month's. Which function, and why not a self-join?
2. Top 3 sellers per state: what changes if two sellers tie on revenue, and which of `ROW_NUMBER`, `RANK`, `DENSE_RANK` would you use?
3. Why can you not write `WHERE rn <= 3` in the same SELECT that defines `rn`?
4. What is the difference between `GROUP BY state` and `PARTITION BY state`? Which keeps all rows?
5. Why is `customer_unique_id`, not `customer_id`, the right key for repeat customers?
6. The moving average for the first month looks odd. Why, and how would you change it to show NULL until 3 months exist?

Answers to 3 and 6: the window is computed after `WHERE`, so filter on it in an outer query or CTE; the first rows have fewer than 3 months in their frame, so wrap the average in a `CASE WHEN ROW_NUMBER() OVER (ORDER BY month) >= 3`.
