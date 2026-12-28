# Statistical checks: are the differences real?

Two earlier stages report average review scores for groups and then hedge:
stage 3 calls the over-30-days bucket "a small sample, treat it as noise", and
stage 7 says the instalment gap is small. A hedge without a number is an
opinion. This stage puts a 95% interval around each average and around each
difference, so a reader can see which gaps survive and which do not.

Reproduce: `python src/build_stats.py`. Tables land in
`results/review_lateness_ci.csv`, `results/review_bucket_comparisons.csv` and
`results/installment_review_difference.csv`.

## Method

A review score is an integer from 1 to 5, so the bootstrap distribution of a
group mean depends only on the five counts: each resample is a multinomial draw
from the observed score shares. 10,000 draws, seed 42, interval is the 2.5th to
97.5th percentile of the resampled means. A difference resamples both groups
independently and takes the difference of means. This is the ordinary
non-parametric bootstrap done from counts, which keeps it fast on 88,000 rows
and exactly reproducible.

"Clear of zero" means the 95% interval of the difference does not contain 0.
That is a description of this sample, not a proof about the world: the data is
a historical snapshot with no randomisation.

## Late deliveries against review scores

| Bucket | Reviews | Mean | 95% interval | Difference vs on time | Clear of zero |
| --- | --- | --- | --- | --- | --- |
| On time or early | 88,653 | 4.29 | 4.29 to 4.30 | - | - |
| 1-7 days late | 4,428 | 3.18 | 3.13 to 3.23 | -1.11 | yes |
| 8-14 days late | 1,758 | 1.75 | 1.69 to 1.81 | -2.54 | yes |
| 15-30 days late | 1,169 | 1.62 | 1.55 to 1.68 | -2.68 | yes |
| Over 30 days late | 345 | 2.02 | 1.87 to 2.18 | -2.27 | yes |

Every late bucket is clearly below on-time, including the 345-review bucket:
its interval tops out at 2.18 against 4.29 for on-time deliveries. The stage 3
finding is not a small-sample artefact.

## Correction to stage 3's hedge

Stage 3 says the over-30-days bucket "averages 2.02, slightly above the 8-30
day buckets - a small sample (345 reviews), so treat it as noise, not
recovery". The interval says that hedge is wrong in this sample:

| Comparison | Difference | 95% interval | Clear of zero |
| --- | --- | --- | --- |
| Over 30 days late (2.02) vs 8-14 days late (1.75) | +0.27 | +0.11 to +0.44 | yes |
| Over 30 days late (2.02) vs 15-30 days late (1.62) | +0.41 | +0.24 to +0.58 | yes |
| 8-14 days late (1.75) vs 15-30 days late (1.62) | +0.13 | +0.04 to +0.22 | yes |

The over-30 group is small, but its higher average is not sampling noise: both
intervals exclude zero. So the honest statement is that very late deliveries
average slightly better than the 8-30 day group in this data, while still
being far below on-time. Why is not something this dataset can answer - a
plausible guess is that the worst cases get a support contact or a refund,
which is exactly the kind of explanation that needs evidence this data does
not carry, so it stays a guess.

## The instalment question, tested

Stage 7 found that the raw review decline with instalments disappears inside
an order-value band. Tested on single-review orders (so each order carries one
integer score):

| Order value | 1 payment | 7-12 instalments | Difference | 95% interval | Clear of zero |
| --- | --- | --- | --- | --- | --- |
| R$ 100-300 | 4.07 (n=15,537) | 4.02 (n=6,266) | +0.05 | +0.01 to +0.09 | yes |
| R$ 500+ | 3.85 (n=1,032) | 3.91 (n=2,067) | -0.06 | -0.17 to +0.05 | no |

In the middle band the gap is statistically detectable but practically
nothing: five hundredths of a star. In the expensive band it is not
distinguishable from zero at all, and it points the other way. So the stage 7
conclusion holds and gets sharper: order value explains the raw decline, and
what is left of the instalment effect is too small to act on.

## Limitations

- This is a bootstrap, not a significance test with assumptions; it describes
  uncertainty from sampling this dataset, and the dataset is not a random
  sample of anything.
- Groups are observational. Contract terms, product mix and season all move
  together with lateness and with payment method, and none of that is
  controlled here.
- Review scores are integers, which makes the bootstrap discrete; intervals
  are reported to two decimals but the underlying resolution is coarser for
  small groups.
- A difference that is "clear of zero" can still be too small to matter, as the
  R$ 100-300 instalment row shows.
