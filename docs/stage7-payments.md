# Stage 7: how customers pay, and what it does to basket size

The payment table was the one part of this dataset the project had never used.
It answers three questions an e-commerce analyst gets asked: which payment
methods carry the business, does paying in instalments change what people
spend, and are instalment buyers less satisfied?

Source: `data/processed/olist.db`, built from the same Olist CSVs as every
other stage. Reproduce: `python src/build_payments.py`. Tables land in
`results/payment_type_mix.csv`, `results/installment_summary.csv`,
`results/installment_review_within_value.csv` and
`results/payment_reconciliation.csv`.

## Definitions

- **Primary payment type.** An order can carry several payment rows (a
  voucher plus a card, for example). The primary type is the type of the
  largest single payment row, ties broken by `payment_sequential`, so every
  order counts once and the shares add to 100%. 2,961 of the 99,440 orders
  have more than one payment row; 3,866 orders use a voucher at all, and 2,672
  of those use it alongside another method.
- **Instalment band.** The highest `payment_installments` recorded on the
  order, grouped as 1, 2-3, 4-6, 7-12, 13+.
- **Order value.** The sum of that order's payment rows, so it includes
  freight and any voucher applied.
- **Review score.** Olist reviews are per order, and a few orders carry more
  than one review row; those are averaged so an order still counts once.

## Payment methods

| Payment type | Orders | Share of orders | Value (R$) | Share of value | Avg order value | Avg review |
| --- | --- | --- | --- | --- | --- | --- |
| Credit card | 74,975 | 75.4% | 12,542,527 | 78.4% | 167.29 | 4.09 |
| Boleto | 19,784 | 19.9% | 2,869,361 | 17.9% | 145.03 | 4.09 |
| Voucher | 3,151 | 3.2% | 379,044 | 2.4% | 120.29 | 4.01 |
| Debit card | 1,527 | 1.5% | 217,940 | 1.4% | 142.72 | 4.17 |
| Not defined | 3 | 0.0% | 0 | 0.0% | 0.00 | 1.67 |

Credit card carries three quarters of orders and 78.4% of value. Boleto, the
Brazilian bank slip, is the only other method with real volume at a fifth of
orders, and it clears at a lower average order value (145.03 against 167.29).
Debit card is small and slightly better reviewed (4.17), but with 1,527 orders
that difference is not worth reading as a pattern. The three `not_defined`
orders carry no payment value at all; they are left visible rather than
dropped.

## Instalments: bigger baskets, not unhappier customers

| Instalments | Orders | Share | Avg order value | Avg review | Share of orders at R$500+ |
| --- | --- | --- | --- | --- | --- |
| 1 | 48,270 | 48.5% | 121.04 | 4.12 | 2.2% |
| 2-3 | 22,792 | 22.9% | 136.10 | 4.09 | 1.6% |
| 4-6 | 16,205 | 16.3% | 182.68 | 4.06 | 4.5% |
| 7-12 | 11,988 | 12.1% | 335.93 | 4.00 | 17.5% |
| 13+ | 185 | 0.2% | 416.47 | 3.85 | 23.2% |

Instalments track basket size almost mechanically: average order value runs
from 121.04 at a single payment to 416.47 at 13 or more, and the share of
orders above R$500 goes from 2.2% to 23.2%. That is the expected direction -
people spread out larger purchases.

The review score falls at the same time, from 4.12 to 3.85, which invites the
obvious story that instalment buyers are less satisfied. It does not survive
splitting by order value:

| Order value | 1 | 2-3 | 4-6 | 7-12 | 13+ |
| --- | --- | --- | --- | --- | --- |
| Under R$100 | 4.16 | 4.13 | 4.13 | 4.07 | - |
| R$100-300 | 4.07 | 4.07 | 4.05 | 4.02 | 3.89 |
| R$300-500 | 3.96 | 3.98 | 3.98 | 3.95 | 3.83 |
| R$500+ | 3.85 | 3.85 | 3.84 | 3.91 | 3.78 |

Inside each value band the gap between a single payment and 7-12 instalments
is 0.05 or less, and in the R$500+ band it disappears (3.85 against 3.91).
What moves the review score is the size of the order: expensive baskets score
3.85-3.96, cheap ones 4.07-4.16. So the raw instalment decline is mostly the
value mix, not the payment terms. The 13+ band is 185 orders in total, so its
lower scores (3.78-3.89) are not evidence of anything on their own.

## Data-quality check: payments against items

| Orders compared | Mismatched | Share | Paid more | Paid less | Largest gap |
| --- | --- | --- | --- | --- | --- |
| 98,665 | 380 | 0.39% | 291 | 89 | R$182.81 |

Payments reconcile with items plus freight for 99.6% of orders to the cent.
The 380 exceptions lean toward overpayment, which is what a rounding
difference, a partial refund or a voucher recorded against a different order
would look like. This project does not chase individual cases; it records the
size of the gap so nobody has to assume the payment table is clean.

## Limitations

- Association, not cause. Payment method is chosen by the customer and is tied
  to income, region and basket size; nothing here says a method changes
  satisfaction.
- Reviews are per order, and only 99.3% of orders have one. Orders without a
  review are excluded from every review average but counted everywhere else.
- Boleto is not "cash on delivery": it is a bank slip, usually paid before
  shipping, so its lower average value is a basket difference, not a payment
  risk measure.
- Instalment counts are as recorded, not verified against an instalment plan
  table, which this dataset does not include.
- Order value includes freight. A freight-free comparison is a different
  question and would shift the cheap bands slightly.
