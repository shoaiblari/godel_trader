# Unseen-stocks check: plan (written before the new panel was downloaded, 7 December 2026, 19:00 PST)

## Why

Batches 2 to 5 leave one question open. A run's best factor beats one-month reversal on the
validation window by 0.003 to 0.010 in batch 5, but the factor was chosen as the best of up to
60 submissions on that very window, and a paired bootstrap cannot tell differences of that size
from zero on 136 stocks (95% interval about ±0.014 on validation, ±0.05 on test). The test
window is honest but short.

There is a second kind of held-out data that costs no model call: **stocks the agents never
saw**. Every factor is a piece of code that takes a price panel. It can be run unchanged on a
panel of other stocks over the same dates.

## The second panel

* Start from the 503 constituents of the S&P 500 as listed on Wikipedia on 7 December 2026
  (`List of S&P 500 companies`; the list in the `datasets/s-and-p-500-companies` repository on
  GitHub has the same 503 symbols).
* Remove the 139 names of the main universe (`sealed_evaluator/universe.py`). 367 remain.
* Download and adjust them with the same code as the main panel
  (`sealed_evaluator/download_data.py`: Yahoo Finance, 2010-01-04 to 2026-12-04, forward
  adjustment from dividend and split events) and apply the same rule: a stock stays if it has
  prices on at least 97% of the trading days.

No stock is in both panels. Nothing else is filtered or cleaned.

## What is scored

Frozen code only. No agent runs, and nothing is chosen or tuned on the new panel.

* The three reference factors: one-month reversal, one-week reversal, 12-1 momentum.
* For every run on the point-in-time panel (batches 2 to 5, including the batch-5 runs still
  in progress when this was written): the run's result, which is its accepted submission with
  the highest validation rank IC **on the main panel** among those with full coverage. This is
  the same rule as in `runs/FINANCE_RESULTS.md`.
* For the course of a run: the factor in the lead (again by the main panel's validation score)
  after 1, 2, 5, 10, 20, 30, 40, 50 and 60 accepted submissions.

Score: mean daily rank IC against the forward 5-day return, computed as the evaluator computes
it, on the dates of the validation window (2016 to 2025) and of the test window (from March
2026). Differences from a reference factor are paired by date, with a 95% interval from a
circular block bootstrap (blocks of 10 trading days, 10,000 resamples).

## Comparisons, declared now

Main ones:

1. Batch 5, both arms together: the daily rank IC averaged over the runs, minus one-month
   reversal, on the unseen stocks, validation dates.
2. The same on the test dates.

One-month reversal is the reference because it was the best hand-written factor on the main
panel's validation window; that choice was made before this check and is not revisited.

Also reported: the same two numbers for batch 4 and for batches 2 and 3; each arm separately;
the difference from one-week reversal; the committee of a group's runs; every run on its own,
with its coverage on the new panel; the course of a run.

## How to read the outcome

| on the unseen stocks | reading |
|---|---|
| the agents' lead over the reference on validation dates is about as large as on the main panel, and the interval excludes zero | the lead is not fitted to the noise of the 136 stocks. It may still be fitted to the period, since the dates are the same. |
| the lead on validation dates is near zero | the lead on the main panel was noise picked up by choosing among many submissions |
| the lead on test dates is positive with an interval that excludes zero | the factors carry over to other stocks and to a later period: the strongest evidence this project can produce |
| the course of a run rises on the main panel and stays flat on the unseen stocks | more submissions bought fitting, not better factors |

## Limits, known in advance

* Same dates. The validation dates of the new panel are the dates the agents received feedback
  on, so the validation numbers here are held out in stocks, not in time.
* Survivorship. Both panels hold companies that are in the index today.
* The new panel has more mid-sized companies and a different sector mix than the hand-picked
  main universe; a factor can do better or worse there for that reason alone. The reference
  factors are scored on the same panel, which is what the paired differences control for.
* A factor that names a ticker or assumes about 136 stocks may not run or may return gaps on
  the new panel. Such cases are reported as they are, not repaired.
* Many numbers are reported; only comparisons 1 and 2 above are the test.

## Rules

* Every run is reported, whatever it shows.
* The new panel is never shown to an agent in this project.
* If the download or the scoring has to be repeated, the reason is written at the end of this
  file.

## Notes added after the download, before any factor was scored on the new panel (19:03)

* The download (7 December 2026, 19:01, yfinance 1.8.0) returned data for all 367 symbols.
  285 pass the 97% rule and form the panel; 82 were listed after early 2010 and drop out
  (the list is in `sealed_evaluator/data/prices_unseen.meta.json`, written by the download).
  The panel has 1,212,903 rows on the same 4,257 dates as the main panel, with 279 to 285
  stocks per date (six start between January and June 2010).
* The stocks are smaller: the median stock trades about 113 million dollars a day over the
  whole period, against 368 million in the main panel.
* Two symbols, `SW` and `FERG`, carry a stale history on Yahoo from before their US listing:
  zero volume and an unchanged price on roughly half of all days. The plan says nothing is
  cleaned, so they stay in. As a check on that decision, the two declared comparisons are
  also reported without every stock that has zero volume on more than 10% of its days (a
  rule fixed here, before scoring; it removes exactly these two).
* One stock-day has a wrong return: `KDP` on 10 July 2018, where a 103.75 dollar merger
  payment is recorded as a dividend on a 22 dollar share and the adjustment caps it. It
  affects one stock of 285 on five label dates and is left as it is.

## Notes added after the first scoring (19:53)

The first scoring covered the 31 runs finished by 19:10. The scoring is repeated when the
remaining runs of batch 5 and the runs of batch 6 have ended, with the same script; that is
the reason for the repeat, as the rules above ask.

Three tables were added to the script after the two declared comparisons had been seen.
None of them is a test, and each says so where it is printed.

* "What the later submissions bought": the factor in the lead at the end of a run against
  the factor in the lead after one and after ten submissions.
* "Every accepted submission" (option `--all-submissions`): each accepted submission of
  every run scored on the new panel, to see how much of a validation score carries over,
  with a breakdown by run for batch 5 on.
* "The cautious result": declared in `runs/BATCH6_PLAN.md` before batch 6, for the runs of
  that batch only.

The new panel is still used only to score factors that already exist. No run, prompt or
setting of batch 6 was chosen by looking at how a particular factor did on it; what batch 6
took from this check is the general finding stated in its plan.
