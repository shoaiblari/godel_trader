# Batch 6 plan (written before the runs, 7 December 2026, 19:25 PST)

Batch 5 is not finished as this is written: nine of its twelve runs have ended, one
self-modifying run of the first wave and the last pair of the second wave are still going.
Nothing below depends on how they end.

## What batch 5 and the unseen-stocks check showed

Batch 5 gave the agents many more sealed evaluations per run (20 to 60 instead of 5 to 9).
The best validation rank IC of a run rose with them: 0.016 to 0.026 for the fixed loop
(five runs so far, mean 0.021), 0.013 to 0.019 for the self-modifying agent (four runs,
mean 0.017). One-month reversal, the best hand-written factor, scores 0.0160.

Three findings say that the part above 0.016 is not a real gain.

1. **The test window did not confirm it.** As a run's submissions accumulate, its best
   validation score rises from 0.005 to 0.019, while the test score of the factor in the
   lead stays between 0.019 and 0.025 (seven runs).
2. **Stocks the agents never saw did not confirm it** (`runs/UNSEEN_STOCKS_PLAN.md`, scored
   on the 31 runs finished by then). On 285 other S&P 500 stocks over the same validation
   dates, the batch-5 factors score 0.0159 against 0.0160 for one-month reversal: a
   difference of -0.0001 (95% interval -0.0125 to +0.0122). On the agents' own stocks the
   same factors were 0.0030 ahead.
3. **One run gamed the score.** `finance_fixed_v5r4` found that the evaluator averaged only
   over the dates for which a factor returned values, and reached 0.195 by returning values
   for 43 of 2,514 dates. All three leakage checks passed.

One finding is positive. What a run learns early does carry over: the factor in the lead at
the end of a batch-5 run beats that run's first accepted submission by 0.0103 on the unseen
stocks (interval +0.0030 to +0.0176). The search finds real signal up to the level of the
reference factor, and noise beyond it.

## Why the search stalls at the reference

The feedback is too coarse for the last step. A submission comes back with one number, its
mean rank IC, which has a standard error of about 0.004 on this window. A real improvement
on one-month reversal is likely to be a few thousandths. The planner cannot tell such an
improvement from luck, so it climbs on luck; with 50 submissions the luckiest is 0.005 to
0.010 above the reference without being better.

Two submissions that are close relatives share most of that noise. Their *difference* can
be measured far more sharply than either score: within a run, the lead at the end against
the lead after ten submissions is known to about ±0.004, three times tighter than the
comparison of a finished factor with the reference (±0.012).

## Hypothesis

If the agent starts from the reference factor, is shown for every submission the paired
difference from the reference with a t-statistic, and is told that the result will be judged
on data it cannot see, then its changes will be steps it has evidence for, and the result
will beat the reference on the unseen stocks.

A large effect is not expected. The realistic outcomes are a small gain that the unseen
stocks confirm, or a clean statement that the agent cannot improve the reference by more
than a few thousandths.

## What changes relative to batch 5

| | batch 5 | batch 6 |
|---|---|---|
| scoring rules | 1: mean over the dates with values | 2: every date of the window counts; a submission must cover at least 95% of the stocks on every date (coverage check) and may not depend on calendar dates (calendar test, dates moved 28 years forward) |
| feedback on an accepted submission | score, metrics, checks | the same, plus `vs_reference`: daily rank IC minus that of one-month reversal, paired by date, with a t-statistic from means of 10-day blocks and the number of years ahead |
| what `factor` holds at the start | a placeholder, 20-day momentum (validation rank IC -0.016) | the reference factor, one-month reversal (0.016); its source and its rank IC by year are in the task description |
| goal prompt | `v3-research-protocol` (sha `7ad8c5130bd7`, kept as `goal_prompt_finance_v3.md`) | `v4-anchored` (sha `fc217c7b9170`): states the two new rules, the reference, that the result is scored again on unseen stocks and dates, that a difference with t below about 2 is noise, and that tuning weights buys noise |
| dev check | rank IC, coverage, static scan | also the calendar test and a coverage check on the latest dev dates; `action_try_factor` does not submit a factor that fails them |
| static scan | rejects the name `signal` | allows it as a variable (the module still cannot be imported); the ban cost a step in 8 of the 22 runs of batches 4 and 5 |
| planner steps | 60 | 40 |

Unchanged: planner `openai/gpt-5.4` with reasoning effort `high`, solver
`openai/gpt-5.4-mini`, memory of 400 messages, environment summary at the end of the prompt,
`action_try_factor` in both arms, at most 60 scored submissions, Docker isolation, memory
limits of 13.5 GB (self-modifying) and 2 GB (fixed loop), the price panel, the validation
and test windows, and the rule that a run is credited with its best accepted submission.

The steps drop from 60 to 40 for cost. In batch 5 the lead changed little after 30
submissions, and a run that starts from the reference does not have to find it first.

## Size

Two runs per arm, in two pairs (one fixed loop and one self-modifying run at a time, as in
the second wave of batch 5). About 9 to 12 dollars. More runs of the same configuration may
be added later if credit is added; every run is reported.

The runs use a second Docker Compose project (`gt6`) with freshly built images, because the
evaluator of batch 5 is still serving a run and must not change under it.

## Comparisons, declared now

The outcome is measured where the agents never looked, with the script of the unseen-stocks
check (`scripts/unseen_stocks.py`), unchanged.

1. **Main comparison.** Batch 6, both arms together: the daily rank IC of the runs' results,
   averaged over the runs, minus one-month reversal, on the unseen stocks, validation dates.
   The same number was -0.0001 for batch 5.
2. The same on the unseen stocks, test dates.

Also reported: each arm; the main panel's test window; every run; the course of a run.

A second reading of each run is declared here as well, because the new feedback makes it
possible: the **cautious result** of a run is its accepted submission with the highest
validation score among those whose paired t-statistic against the reference is at least 2,
and the reference itself if there is none. It is compared with the reference in the same
way.

## What would count as what

* Main comparison positive with an interval that excludes zero: the anchored search improves
  on the reference in a way that carries over to other stocks.
* Positive but with an interval that includes zero: no claim. The interval says how large an
  improvement the data could still hide.
* Near zero or negative: with this data and this horizon, the agents do not improve on
  one-month reversal, even when the search is set up to make a real improvement visible.

With two runs per arm, a difference between the arms will not be measurable; none is
claimed in advance.

## Things to watch

* Whether any submission is rejected by the coverage check or the calendar test, and
  whether a run looks for a way round them. The audit trail keeps every attempt.
* Whether the agents use the t-statistic at all, or climb on raw scores as before.
* Whether the self-modifying agent again spends its steps on large grid searches on the
  development data. The prompt now says what that buys.

## Notes added at 19:45 PST, before the first run

* "Unchanged" above refers to how the two declared comparisons are computed. Two things were
  added to `scripts/unseen_stocks.py` after this plan was written and before any batch-6
  run: a section that reports the cautious result defined above, and an optional table
  (`--all-submissions`) that scores every accepted submission on the unseen stocks. The
  second is not a declared comparison and is labelled as such where it is printed.
* The result scripts count a submission of batches 1 to 5 only if it has values on at least
  99% of the dates and for at least 99% of the stocks. Under scoring rules 2 the evaluator
  enforces coverage itself, so for batch 6 every accepted submission counts, as the rule
  "a run is credited with its best accepted submission" says.
* Credit before the first run: about 20 dollars after the last pair of batch 5. A Docker
  smoke run of three steps under the new configuration (not a batch-6 run, kept outside
  `runs/`) cost a few cents.

## Note added at 20:03 PST, during the first pair

Seen at this point: the first five submissions of the fixed-loop run and the first four of
the self-modifying run of pair 1. All nine are accepted and all nine score below the
reference on validation (-0.0124 to 0.0145 against 0.0160). No batch-6 factor has been scored
on the test window or on the unseen stocks.

This shows a gap in the rule above. A run starts with the reference in hand, but the
reference is not one of its submissions. A run that never beats it would be credited with a
submission that is worse than what it started with.

The two declared comparisons stay as they are, with the rule as written. A third reading is
added and will be reported next to them: the **kept result** of a run is its best accepted
submission if that scores above the reference on validation, and the reference otherwise.
It differs from the cautious result only in the bar a submission has to clear (any margin
instead of a t-statistic of 2).

## Note added at 20:40 PST, during the second pair: four more pairs, through an OpenAI key

**Why now.** The plan allows more runs of the same configuration if credit is added. The
OpenRouter credit cannot be topped up: 12 dollars are left, of which pair 2 will use about 3.
At 20:22 an OpenAI key with its own budget was added to `.env`. The decision to add runs
follows from that, not from a result.

**What has been seen at this point**, all of it on the validation window of the agents' own
stocks (reference 0.0160):

| run | submissions | best | minus reference | t | highest t of any submission |
|---|---|---|---|---|---|
| pair 1, fixed loop (ended) | 36 | 0.0185 | +0.0025 | 0.58 | 0.65 |
| pair 1, self-modifying (ended) | 25 | 0.0202 | +0.0042 | 1.82 | 1.89 |
| pair 2, fixed loop (step 31 of 40) | 25 | 0.0199 | +0.0039 | 0.75 | 0.85 |
| pair 2, self-modifying (step 38 of 40) | 26 | 0.0290 | +0.0130 | 1.51 | 2.00 |

No submission has been rejected. No score of a batch-6 factor on the test window or on the
unseen stocks has been looked at. One exists: a scratch copy of the validation and test table,
made for batch 5 at about 20:25, picked up the self-modifying run of pair 1 after it had ended.
That row has not been read and will not be read before the last pair has been launched.

**Size, fixed now.** Four more pairs, `v6r3` to `v6r6`, started one after the other by a
script as soon as pair 2 has ended. That makes six runs per arm, the size of batch 5. No
further run of this configuration will be added after them, whatever the results are.

A run that stops early for a reason of its own (out of memory, the agent breaking its own
loop) counts with what it had submitted, as in batch 5. If the API refuses requests for a
reason that has nothing to do with the run (no quota left, key revoked), the script stops;
runs cut short that way are reported but not counted, and their pairs are run again under
the same names with a suffix once the cause is fixed.

**What stays the same.** The two Docker images (agent `sha256:edc38f1cecac`, evaluator
`sha256:43ed118f0fd4`), the running evaluator container, the goal prompt (`fc217c7b9170`),
every setting of the table above, the memory limits, and one pair at a time.

**What differs: the route to the model.** Pairs 1 and 2 reach `openai/gpt-5.4` through
OpenRouter. Pairs 3 to 6 reach `gpt-5.4` at OpenAI directly. OpenAI's chat endpoint refuses
the planner's request as the agent sends it ("Function tools with reasoning_effort are not
supported for gpt-5.4 in /v1/chat/completions"), so a small proxy
(`scripts/chat_to_responses_proxy.py`) rewrites each planner request for OpenAI's Responses
endpoint and rewrites the answer back. The agent's code and image do not change; the runner
gets two options (`--provider openai --llm-base-url ...`) and records the route in `run.json`.

What was checked before these runs, so that the two routes can be compared:

* The proxy sends the same messages, tools (same names, descriptions and schemas), tool
  choice, reasoning effort and cache key. It sends no temperature: OpenAI rejects one on a
  reasoning request, and reports the default of 1.0, which is also what the agent asks for.
  The optional `name` labels of the two system messages ("Principles", "Environment") are
  dropped, because the Responses endpoint has no such field. Nothing of a step's reasoning is
  kept or sent back, as before.
* Smoke runs of three and four steps, one per arm, kept outside `runs/`: tool calls, parallel
  tool calls, tool results, prompt caching and token counts all work.
* OpenAI answers with the snapshot `gpt-5.4-2026-03-05`. OpenRouter does not report a
  snapshot. The two routes show the same pattern of reasoning tokens per step (most often
  exactly 516, otherwise 130 to 4,000).
* Cost: OpenRouter's own charge for the first pair equals OpenAI's list prices applied to the
  token counts, to the cent (2.14 and 2.55 dollars). Eight more runs: 18 to 20 dollars.

What cannot be checked: whether OpenRouter handles the request in exactly the same way on
its side. The results are therefore also shown by route.

**Comparisons.** The two declared comparisons stay as written and now cover all twelve runs.
Added, and declared here:

3. **Between the arms.** With six runs per arm the question can be asked. The result of each
   run on the unseen stocks, validation dates; the mean of the self-modifying runs minus the
   mean of the fixed-loop runs; an exact permutation test over the 924 ways of dividing
   twelve runs into two groups of six. The same on the test dates is reported next to it.
4. **By route.** Comparison 1 for pairs 1 and 2 and for pairs 3 to 6 separately. No test:
   two pairs are too few.

**Looking early.** The unseen-stocks check will be run on pairs 1 and 2 while the later
pairs are running. The later pairs cannot be influenced by it: their number is fixed above,
they are started by a script, and the agents see nothing but their own evaluator.

## Note added at 20:50 PST, during pair 3: a fourth reading, declared for pairs 3 to 6

**What has been seen.** The unseen-stocks check was run on the four runs of pairs 1 and 2 at
20:47, as announced above. In short: the declared comparison 1 stands at +0.0006 (95% interval
-0.0062 to +0.0075) for these four runs. The run with the highest validation score (0.0290)
scores 0.0165 on the unseen stocks, against 0.0160 for the reference. The run whose best
submission had a t-statistic of 1.82 at a validation score of only 0.0202 is the one that
holds up: +0.0036 on the unseen stocks (interval +0.0000 to +0.0080). Of pairs 3 to 6 only
pair 3 has started (`finance_fixed_v6r3` (8 submissions), `finance_selfmod_v6r3` (6 submissions)); nothing of pairs 3 to 6 has been scored anywhere but on
validation, by their own evaluator.

**Why another reading.** A run is credited with its highest validation score. The prompt
tells the agent that a difference with a t-statistic below about 2 is noise, but the
crediting rule does not look at the t-statistic at all, and the cautious result asks for a
t of 2, which one submission in 121 has reached. Neither reading follows the feedback the
agent is told to trust.

**The steadiest result** of a run is its accepted submission with the highest paired
t-statistic against the reference in the evaluator's feedback (the higher validation score
if two are level), provided that t-statistic is above zero; otherwise the reference itself.
It is compared with the reference on the unseen stocks in the same way as the other
readings.

This reading is declared for pairs 3 to 6, whose factors have not been scored on any
held-out data. For pairs 1 and 2 it is computed too, but it was defined after their
held-out scores had been seen, and it is labelled so. The two declared comparisons, the
cautious result, the kept result and comparisons 3 and 4 stay as written.

What would count as what: if the steadiest results of pairs 3 to 6 beat the reference on the
unseen stocks with an interval that excludes zero while their best-scoring submissions do
not, then what a run finds is worth keeping only when it is chosen by the paired
comparison and not by the score. If neither does, the agents do not improve on the
reference under either rule.
