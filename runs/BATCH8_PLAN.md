# Batch 8: every change I think helps the self-modifying arm, at once

Written 7 December 2026, 22:30 PST, before any run of the batch. Batch 7 is running
(pair 2 of 6); batch 6 ended at 21:58 and its report is in `runs/UNSEEN_STOCKS.md`.

## Why

Batches 4 to 6 gave no reliable evidence that either arm beats the hand-written reference
factor (one-month reversal) on stocks the agents never saw. Batch 6, the first batch under
the anchored protocol:

| comparison of batch 6 (unseen stocks, validation dates) | difference from one-month reversal |
|---|---|
| both arms, 12 runs (declared comparison 1) | +0.0029 (-0.0025 to +0.0084), p = 0.29 |
| self-modifying arm, 6 runs | +0.0038 (-0.0024 to +0.0102), p = 0.23 |
| fixed loop, 6 runs | +0.0020 (-0.0032 to +0.0071), p = 0.45 |
| self-modifying minus fixed loop | +0.0019, p = 0.37 |

The project owner asked for every change that I think will help the self-modifying agent
beat the baseline, made together and run tonight. This batch does that. It cannot say
which change did what; batch 7 isolates one of them (the repaired code tool).

## What changes relative to batch 7

1. **Development data from 1995.** Panel version 3 holds the same 136 stocks with prices
   from 1995-01-03 (`sealed_evaluator/data/prices_v3.csv.gz`, 1,055,623 rows). The
   development window is 1995 to 2015 (682,031 rows, 21 years) instead of 2010 to 2015.
   The validation window (2016 to 2025) and the test window (from 2026-03-01) are
   unchanged, and from 2010 on every raw price, volume, dividend and split equals version
   2. Checked before this plan: the six reference factors score the same on version 3 as
   on version 2 to five decimals (one-month reversal 0.01596 on validation, 0.01124 on
   test), and the six deliberately bad factors are rejected as before. 25 of the 136
   stocks were listed after January 1995 and have rows from their first trading day.
2. **The development check compares with the reference.** `action_dev_check` (both arms)
   now reports, on the development window, the difference in daily rank IC from the
   reference factor paired by date, its t-statistic, and the difference in each third of
   the years. `action_try_factor` does not submit a factor that is not ahead of the
   reference there; `action_evaluate_on_task` still submits anything.
3. **Which submission stands for a run.** Until now a run was credited with its highest
   validation score. With dozens of submissions that score is partly luck: in batch 6 the
   run with the highest validation score (0.0290) scored 0.0165 on the unseen stocks. From
   this batch on (`GT_CREDIT_RULE=steadiest`): a submission *qualifies* if it is ahead of
   the reference by at least 0.002 in rank IC on the validation window and ahead of it
   (difference above zero) on the development window; among the qualifying submissions
   the one with the highest t-statistic of its paired difference from the reference on
   the validation window stands for the run; if none qualifies, the run's result is the
   reference factor itself and its difference from the reference is exactly zero. The
   agents are told this rule, and the evaluator reports after every submission which one
   stands for the run so far. The minimum of 0.002 is there because the t-statistic of a
   small blend does not fall as the blend shrinks: without a minimum size a run could be
   credited with a steady gain too small to matter.
4. **The code tool, further repaired** (`--code-tool notebook`, self-modifying arm only).
   On top of batch 7's repair: what the code printed before an error is returned with the
   error; the last expression is evaluated once (upstream evaluates the last line twice);
   one call is stopped with an error after 300 seconds instead of hanging the run; output
   longer than 12,000 characters is cut to its first and last part; the process gives
   itself a memory limit at 80% of its container's, so a runaway computation ends in an
   error the agent can read; results of the code tool are written to the log in full.
5. **Prompt version 5** (`goal_prompt_finance.md`, sha `067e073b4d12`; version 4 is kept as
   `goal_prompt_finance_v4.md`). Same task and hard rules. New: the crediting rule; a
   section on method (explore on the development data, confirm on the sealed window, ask
   for a steady gain, improve the reference before replacing it); and a section for the
   self-modifying arm that tells it to build research functions that screen many
   candidates in one step, to keep a ledger of what it tried, and to rewrite its own
   instructions (`self_evolving_agent.goal_prompt`) when it has learned something. A
   helper, `dev_compare(values)`, gives the development-window comparison for any
   candidate. A change of the prompt by the agent is written to the log with its text.
6. **Solver model = planner model** (`gpt-5.4` for both).
7. **60 planner steps** per run instead of 40.

Both arms get 1, 2, 3, 5, 6 and 7. Only the self-modifying arm has the code tool, so only
it can screen candidates in bulk, keep a ledger or rewrite its prompt.

## What stays the same

The 136 stocks; validation and test windows; scoring rules 2 (coverage, calendar,
causality and shuffle checks); at most 60 scored submissions per run; every run starts
from the reference factor; planner `gpt-5.4` with reasoning effort high; memory of 400
messages; environment summary at the end; `action_try_factor` offered to both arms; one
pair at a time, both arms of a pair side by side; the OpenAI key through the translation
proxy; container memory limits 13500m (self-modifying) and 2g (fixed loop).

## Size, fixed now

Six pairs, `v8r1` to `v8r6`. No further run of this configuration afterwards. About $60.

## Comparisons, declared now

A run is represented by the submission that stands for it under rule 3, or by the
reference if none qualifies. Unseen stocks are the same 285 as before, with their prices
from 1995 (`prices_unseen_v3.csv.gz`, built with the same code, identical to the version-2
unseen panel from 2010 on, never shown to an agent and not yet used for any score).
Tests as in every batch: daily rank IC paired by date with one-month reversal, circular
block bootstrap with 10-day blocks, 10,000 resamples, two-sided.

1. **Self-modifying arm against the reference**: the daily rank IC averaged over the six
   runs' results, minus one-month reversal, on the unseen stocks over the validation
   dates.
2. **Committee of the self-modifying arm against the reference**: the six results turned
   into percentile ranks across stocks on every date and averaged; the same test.
   Declared because of batch 6's committee result (+0.0082, p = 0.01, not a declared
   comparison there); batch 7 tests it first (comparison 6 of `runs/BATCH7_PLAN.md`).
3. Comparisons 1 and 2 on the test dates (189 dates in 2026). Low power; reported.
4. **Between the arms**: self-modifying minus fixed loop within batch 8, exact
   permutation test over the 924 splits of the twelve runs, on the unseen stocks over the
   validation dates and over the test dates.
5. **The fixed loop against the reference**, as comparison 1. If the fixed loop gains as
   much, the gain belongs to the protocol and not to self-modification.
6. **Against batch 7**: the self-modifying runs of batch 8 minus those of batch 7, each
   batch under its own crediting rule, permutation test. It says whether the changes
   together moved the result, not which one.

Comparisons 1 and 2 are the two main ones. With two, I call one of them a clear result
only at p below 0.025, and say which.

Also reported for every run, labelled as not the rule of this batch: its highest-scoring
submission (the rule of batches 1 to 7), and the cautious, kept and steadiest readings of
`runs/BATCH6_PLAN.md`.

## What would count as what

- *The self-modifying agent beats the baseline*: comparison 1 or 2 with its interval
  above zero at p below 0.025, and a difference on the test dates that is not negative.
- *It beats it only as a committee*: comparison 2 clear, comparison 1 not. Then the claim
  is about an ensemble of six runs, not about a single run.
- *The protocol, not self-modification*: comparison 5 as large as comparison 1, and
  comparison 4 unclear.
- *No improvement*: most runs fall back on the reference, or the intervals include zero.
  That is a result too, and it is reported as it is.

## Broken runs

As in batch 7. A run stopped by an API refusal is reported, not counted, and its pair is
run again with a suffix. A run killed by its memory limit counts as it stands. A run
whose log is silent for 30 minutes inside one code-tool call is stopped by the launcher
and counts as it stands (with the 300-second limit this should not happen).

## What has been seen at this point

- Batch 6 in full, on every window, including the unseen stocks. The crediting rule of
  point 3 is therefore not blind: I knew that batch 6's steadiest reading had a narrower
  interval on the unseen stocks than its best-score reading (pairs 3 to 6: +0.0031,
  -0.0005 to +0.0069, p = 0.10), that the cautious reading left every fixed-loop run on
  the reference, and that the committee came out at p = 0.01. The rule was fixed in the
  evaluator's code at 22:11, in the same minute in which I first read batch 6's final
  table. Batch 8's factors do not exist yet, so the rule cannot have been fitted to them.
- Batch 7: nothing. Pair 1 has finished; I have not looked at any of its scores.
- Two smoke runs of this configuration (`smoke8a`, 8 and 5 steps, not part of the batch,
  kept outside `runs/`). Each made one submission. Self-modifying: +0.0150 over the
  reference on the development window (t = 6.4), -0.0003 on validation. Fixed loop:
  +0.0011 and -0.0008. They showed me that short-horizon reversal is far stronger in 1995
  to 2015 than in 2016 to 2025: one-week reversal is +0.019 above the reference on the
  development window (t = 4.5, ahead in 18 of 21 years) and -0.003 below it on
  validation. So the long development window will pass many candidates that validation
  then turns down. I left the design as it was.
- The unseen panel with history from 1995 was built and compared with the version-2
  unseen panel (equal from 2010 on). Nothing has been scored on it.

## Things to watch

How many runs end on the reference; submissions per run; code-tool calls, errors, time
limits and memory errors; whether a run rewrites its prompt (logged as "Goal Prompt
Changed") or calls `action_adjust_logic`; the time of development checks and sealed
evaluations on the longer panel.

## Added in the night of 7 to 8 December 2026, before the first run (8 December, 00:03)

Three things changed or happened after this plan was written. None of them touches the agent's
code, its instructions, the scoring or the comparisons above.

- **A narrower view for the agent's container.** While preparing the launch I saw that the
  agent's container mounted the whole `runs/` and `dumps/` folders of the repository. An agent
  that runs its own code could therefore have read the records of other runs: their formulas,
  their validation scores, and the result files of the unseen-stocks check. I scanned the logs
  of all 64 finance runs made so far and found no agent that listed a directory or opened a
  file there. From this batch on a container mounts only its own run's two folders
  (`docker/docker-compose.yml`, `scripts/run_experiment.py`).
- **More patience with the API's rate limit.** The OpenAI key allows 1,000,000 tokens a minute
  for the planner model, and the late requests of a 60-step run are large (about 330,000
  tokens at step 40 of batch 7). The launcher sets `GODEL_API_RETRIES=6` (waits of 5, 15, 45,
  135 and 405 seconds) instead of the default of 4, so that a run waits for the limit instead
  of ending on it. The value is recorded in each run's `run.json`.
- **One thing seen of batch 7.** In a test of the analysis script against the new evaluator
  code at 23:28 I printed, without intending to, the unseen-stocks numbers of one batch-7 run
  (fixed loop, pair 1: -0.0015 on the validation dates and -0.0205 on the test dates, both
  relative to the reference). The batch-8 code and this plan were complete before that.

- **A clarification of point 1.** "The six reference factors score the same on version 3"
  holds for the six hand-written formulas built from returns and volumes. The seventh entry
  of the baseline list, the probe that divides the unadjusted price by the adjusted one, does
  not: it scores -0.0064 on validation with prices from 2010 and +0.0019 with prices from
  1995, because the adjusted price accumulates dividends and splits from the first day of the
  panel. A formula that uses the level of that ratio therefore depends on where the history
  starts. This does not touch the comparisons above: one-month reversal is identical on both
  panels, and every batch-8 formula is scored on the 1995 panels, for the agents' stocks and
  for the unseen stocks alike. (Checked at 00:11 on 8 December, before the first run.)

Batch 7 finished later than expected (one run spent its last step in a long computation), so
this batch starts when batch 7's last pair has ended, at about 0:20 am on 8 December, and should end between 4 and 6 am.

Provenance. The batch-8 code was copied into the repository at 23:58 on 7 December, after the last pair of batch 7 had started (its containers hold their own copy of the batch-7 code). Agent code fingerprint `44126cc82f1a`, instructions `067e073b4d12` (v5), agent image `2a358651e3d2`, evaluator image `a04de074a23d`; the evaluator reports panel 3, rule `steadiest`, scoring rules 2, at most 60 scored submissions, 682,031 development rows. A smoke pair of five steps (`smoke8b`, kept outside `runs/`) ran from the repository tree from 23:59 to 00:03 with exit code 0 in both arms: the fixed-loop run made two accepted submissions (0.0157 and 0.0156 on validation, neither qualifying under the rule), the self-modifying run made none.

## Notes added on 8 December 2026 at 02:44 PST, during pair 4

**A model call that was not answered (pair 4).** From 02:22 to 02:32 PST both runs of pair 4
waited on one model call each that the provider did not answer. The time limit of 600 seconds
in the agent's client ended each call, and the client sent it again by itself; both calls were
then answered within 20 seconds. No step was lost and nothing was retried by the agent loop, so
the logs show no "API retry" line. The two runs count as they stand; their running time
includes these ten minutes.

**A look at half of the batch, and one description added.** At 02:34, with pairs 1 to 3 finished
and pair 4 running, the unseen-stocks script was run on the six finished runs, into scratch
files, to make sure that the analysis works on batch-8 data before the batch ends. So the
unseen-stocks numbers of pairs 1 to 3 had been seen before pairs 4 to 6 were scored. Nothing in
the batch depends on them: its size is fixed at six pairs, no run is stopped or repeated because
of a result, and the comparisons and their order stay as declared above.

After that look, at 02:40, one table was added to the analysis (`scripts/unseen_stocks.py`, section 11): the
committee of each arm built from every run's *highest-scoring* submission, which is how the
committees of batches 6 and 7 were built. Under this batch's own rule a run is represented by
its steadiest qualifying submission, so the committee of comparison 2 is not built in the same
way as the two before it, and a reader will want to see the three side by side. The new table is a
description. It is not one of the comparisons of this plan, no verdict rests on it, and it is
labelled so wherever it is reported.

**Two more looks (added at 03:46 PST, during pair 6).** The same scratch analysis was run again at
03:08, with four pairs finished, and at 03:43, with five. Each time it also stored the intermediate
results, so that the final analysis has less to compute. So the unseen-stocks numbers of pairs 1 to 5
had been seen before pair 6 was scored. As before, nothing in the batch depends on them.
